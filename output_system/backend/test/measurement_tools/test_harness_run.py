"""測定ハーネスの、ワーカーを動かす部分（test/measure/harness_run.py）のテスト。

AI モデルは使わない。通訳ワーカーも生成ワーカーも、偽のエンジンで、実際のプロセスとして動かす。
偽の文字起こし・翻訳・生成は、決めた秒数だけ待つ（FakeEngineOptions・FakeGenerationOptions）ため、
段ごとの時間と、字幕の遅れの計算を、決まった値で確かめられる。
"""

import itertools
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measure"))

import harness_run as run  # noqa: E402
import harness_stats as stats  # noqa: E402

from interpreter_audio import silence, tone  # noqa: E402
from meeting_interpreter.generation.client import GenerationClient  # noqa: E402
from meeting_interpreter.generation.inputs import QuestionInput  # noqa: E402
from meeting_interpreter.generation.protocol import (  # noqa: E402
    CpuMode,
    FakeGenerationOptions,
)
from meeting_interpreter.generation.protocol import Start as GenerationStart  # noqa: E402
from meeting_interpreter.generation.settings import GenerationSettings  # noqa: E402
from meeting_interpreter.interpreter.client import InterpreterClient  # noqa: E402
from meeting_interpreter.interpreter.protocol import FakeEngineOptions  # noqa: E402
from meeting_interpreter.interpreter.protocol import Start as InterpreterStart  # noqa: E402
from meeting_interpreter.interpreter.settings import InterpreterSettings  # noqa: E402
from meeting_interpreter.process_memory import MemoryUsage  # noqa: E402

START_TIMEOUT = 30.0

INTERPRETER_SETTINGS = InterpreterSettings(
    interpreter_cpu_threads=2,
    utterance_max_seconds=5.0,
    utterance_end_silence_seconds=0.5,
    silence_wait_seconds=10.0,
    transcription_beam_size=1,
    translation_beam_size=1,
    interpreter_backlog_warning_seconds=300.0,
)

GENERATION_SETTINGS = GenerationSettings(
    generation_input_max_chars=4000,
    generation_cpu_threads_normal=4,
    generation_cpu_threads_during_meeting=2,
    generation_nice_normal=0,
    generation_nice_during_meeting=10,
)


def interpreter_start(options: FakeEngineOptions | None = None) -> InterpreterStart:
    """偽のエンジンで動かす、通訳ワーカーの開始のメッセージ。"""
    return InterpreterStart(
        trace_id="t-harness",
        engine="fake",
        settings=INTERPRETER_SETTINGS,
        fake=options or FakeEngineOptions(),
    )


def generation_start(options: FakeGenerationOptions | None = None) -> GenerationStart:
    """偽のエンジンで動かす、生成ワーカーの開始のメッセージ。"""
    return GenerationStart(
        trace_id="t-harness",
        engine="fake",
        settings=GENERATION_SETTINGS,
        cpu_mode=CpuMode.MEETING,
        fake=options or FakeGenerationOptions(),
    )


def three_utterances() -> bytes:
    """声（音）1 秒 + 無音 1 秒を 3 回。先頭に無音 0.5 秒。偽の声の検出は、音の大きさで区切る。"""
    return silence(0.5) + (tone(1.0) + silence(1.0)) * 3


@pytest.fixture
def interpreter() -> Iterator[InterpreterClient]:
    """テストの終わりに、必ずワーカーを止めるクライアント。"""
    instance = InterpreterClient()
    yield instance
    instance.stop()


@pytest.fixture
def generation() -> Iterator[GenerationClient]:
    instance = GenerationClient()
    yield instance
    instance.stop()


class TestStreamAudio:
    """音声を通訳ワーカーへ流して、字幕と時間を集める。"""

    def test_should_collect_one_record_per_utterance_when_streamed_at_full_speed(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.stream_audio（最速）
        【テスト内容】声 1 秒 + 無音 1 秒を 3 回、待たずに送る
        【期待結果】字幕が 3 件。英語は偽の文字起こしの文字、日本語は偽の翻訳の文字。
            順に位置が増え、送った時刻より受け取った時刻のほうが後。停止完了が届き、
            通信の試みは 0。送り終えた時刻は、音声の長さ（6.5 秒）より短い（待たずに送ったため）
        """
        interpreter.start(interpreter_start(), timeout_seconds=START_TIMEOUT)
        outcome = run.stream_audio(interpreter, three_utterances(), speed=None)
        assert len(outcome.records) == 3
        assert [r.index for r in outcome.records] == [0, 1, 2]
        assert all(r.english.startswith("utterance ") for r in outcome.records)
        assert all((r.japanese or "").startswith("訳 ") for r in outcome.records)
        starts = [r.start_seconds for r in outcome.records]
        assert starts == sorted(starts)
        assert all(r.arrived_seconds > r.sent_seconds for r in outcome.records)
        assert outcome.stopped is not None
        assert outcome.stopped.network_attempts == 0
        assert outcome.sent_until_seconds < 6.5

    def test_should_pace_the_audio_at_the_requested_speed(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.stream_audio（実時間の速さ）
        【テスト内容】6.5 秒の音声を、10 倍の速さ（0.65 秒かけて）で送る
        【期待結果】送り終えるまでが、0.6 秒以上 3 秒未満（待たずに送らない。10 倍より遅くもない）
        """
        interpreter.start(interpreter_start(), timeout_seconds=START_TIMEOUT)
        outcome = run.stream_audio(interpreter, three_utterances(), speed=10.0)
        assert 0.6 <= outcome.sent_until_seconds < 3.0
        assert len(outcome.records) == 3

    def test_should_measure_the_delay_from_the_first_audio_sent(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.stream_audio と SubtitleRecord.delay_seconds
        【テスト内容】文字起こしに 0.4 秒、翻訳に 0.2 秒かかる偽のエンジン
        【期待結果】どの字幕も、文字起こしの時間が 0.4 秒以上、翻訳の時間が 0.2 秒以上。
            遅れは、ワーカーが測った段の合計以上（区切りの時間と受け渡しが加わる）
        """
        options = FakeEngineOptions(transcribe_delay_seconds=0.4, translate_delay_seconds=0.2)
        interpreter.start(interpreter_start(options), timeout_seconds=START_TIMEOUT)
        outcome = run.stream_audio(interpreter, three_utterances(), speed=None)
        for item in outcome.records:
            assert item.transcribe_seconds >= 0.4
            assert item.translate_seconds >= 0.2
            assert item.delay_seconds >= item.worker_seconds - 0.05

    def test_should_call_on_tick_once_per_chunk_with_increasing_offsets(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.stream_audio の on_tick
        【テスト内容】6.5 秒（13 個の 0.5 秒分）の音声を送り、そのたびに呼ぶ関数を渡す
        【期待結果】13 回呼ばれ、渡された経過秒数は増えていく（別の測定を、決めた時刻に始められる）
        """
        ticks: list[float] = []
        interpreter.start(interpreter_start(), timeout_seconds=START_TIMEOUT)
        run.stream_audio(interpreter, three_utterances(), speed=None, on_tick=ticks.append)
        assert len(ticks) == 13
        assert ticks == sorted(ticks)

    def test_should_report_a_backlog_when_the_engine_is_slower_than_the_audio(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.stream_audio の待つ音声の長さ
        【テスト内容】文字起こしに 1.5 秒かかる偽のエンジンへ、3 回分の声を待たずに送る
        【期待結果】字幕は 3 件とも出る（音声を捨てない）。処理の待ちがたまり、
            3 件目の字幕の待ち時間は 0 より長い
        """
        options = FakeEngineOptions(transcribe_delay_seconds=1.5)
        interpreter.start(interpreter_start(options), timeout_seconds=START_TIMEOUT)
        outcome = run.stream_audio(interpreter, three_utterances(), speed=None)
        assert len(outcome.records) == 3
        assert outcome.records[-1].wait_seconds > 0.0


class TestRequireAudio:
    """音声のファイルが無いときの止まり方。見本の音声は、リポジトリに置いていない。"""

    def test_should_stop_with_the_procedure_when_the_audio_is_missing(self, tmp_path: Path) -> None:
        """
        【テスト対象】harness_run.require_audio
        【テスト内容】まだ作っていない見本の音声のパスを渡す
        【期待結果】SystemExit で止まる。文面に、取得と変換の手順の場所
            （output_system/samples/README.md）と、渡したパスが入る
        """
        missing = tmp_path / "nasa-podcast-ep180-excerpt.wav"
        with pytest.raises(SystemExit) as stopped:
            run.require_audio(missing)
        assert "output_system/samples/README.md" in str(stopped.value)
        assert str(missing) in str(stopped.value)

    def test_should_accept_an_existing_file(self, tmp_path: Path) -> None:
        """
        【テスト対象】harness_run.require_audio
        【テスト内容】ある音声のファイルを渡す
        【期待結果】止まらない
        """
        audio = tmp_path / "speech.wav"
        audio.write_bytes(b"RIFF")
        run.require_audio(audio)


class TestMemorySampler:
    """メモリの控え。"""

    class FakeProbe:
        """決まった値を順に返す、メモリを読む部品の代わり。"""

        def __init__(self, rounds: list[list[MemoryUsage]]) -> None:
            self._rounds = rounds
            self._index = 0

        def snapshot(self) -> list[MemoryUsage]:
            usage = self._rounds[min(self._index, len(self._rounds) - 1)]
            self._index += 1
            return usage

    def test_should_map_process_roles_and_keep_the_peaks(self) -> None:
        """
        【テスト対象】harness_run.MemorySampler
        【テスト内容】ハーネス・通訳・生成・変換プロセス・コンテナ全体の役割を含む 2 回分の値
        【期待結果】ハーネス・通訳・生成の 3 つだけを控え、変換プロセスとコンテナ全体は数えない。
            最大は、いまの値と最大値の大きいほう。同時の合計は、いまの値の合計の最大
        """
        first = [
            MemoryUsage("app_server", 100.0, 110.0),
            MemoryUsage("interpreter_worker", 600.0, 650.0),
            MemoryUsage("generation_worker", 3000.0, 3100.0),
            MemoryUsage("conversion_process", 500.0, 500.0),
            MemoryUsage("container", 9000.0, 9000.0),
        ]
        second = [
            MemoryUsage("app_server", 105.0, 110.0),
            MemoryUsage("interpreter_worker", 700.0, 700.0),
            MemoryUsage("generation_worker", 3300.0, 3400.0),
        ]
        sampler = run.MemorySampler(probe=self.FakeProbe([first, second]), available=lambda: 1234.0)
        sampler.sample_once()
        sampler.sample_once()
        peaks = sampler.summary()
        assert peaks.harness_mb == 110.0
        assert peaks.interpreter_mb == 700.0
        assert peaks.generation_mb == 3400.0
        assert peaks.workers_simultaneous_mb == 4000.0
        assert peaks.min_available_mb == 1234.0

    def test_should_sample_the_real_processes_in_the_background(self) -> None:
        """
        【テスト対象】harness_run.MemorySampler（本物の /proc を読む）
        【テスト内容】0.05 秒ごとの控えを 0.3 秒動かす
        【期待結果】3 回以上控え、ハーネス自身（このプロセス）の常駐メモリが 1MB 以上で入っている
        """
        with run.MemorySampler(interval_seconds=0.05) as sampler:
            time.sleep(0.3)
        assert len(sampler.samples) >= 3
        assert sampler.summary().harness_mb is not None
        assert sampler.summary().harness_mb > 1.0


class TestGenerationRequests:
    """生成ワーカーへ依頼して、時間を集める。"""

    def test_should_time_each_block_and_the_merge_of_a_summary(
        self, generation: GenerationClient
    ) -> None:
        """
        【テスト対象】harness_run.request_summary
        【テスト内容】生成に 0.2 秒かかる偽のエンジンへ、3 ブロックの要約を依頼する
        【期待結果】ブロックごとの時間が 3 つあり、依頼から n 個目のブロックの終わりまでが
            0.2 × n 秒以上。統合の時間があり、依頼から統合の終わりまでが 0.2 × 4 秒以上。
            合計は、ブロックの時間と統合の時間の合計に等しい
        """
        client = generation
        client.start(
            generation_start(FakeGenerationOptions(delay_seconds=0.2)),
            timeout_seconds=START_TIMEOUT,
        )
        log = run.EventLog(client)
        log.start()
        try:
            result = run.request_summary(
                client, log, ["block a", "block b", "block c"], timeout_seconds=30.0
            )
        finally:
            log.stop()
        assert len(result.block_seconds) == 3
        # 時間は、ハーネスがメッセージを受け取った時刻の差。受け取りの遅れはメッセージごとに
        # 違うので、隣り合うメッセージの差は 0.2 秒を下回ることがある。依頼からの経過時間で
        # 確かめる（n 個目の中間メモは、依頼のあとに 0.2 秒の生成を n 回終えてから届く）。
        elapsed = list(itertools.accumulate(result.block_seconds))
        assert all(seconds >= 0.2 * n for n, seconds in enumerate(elapsed, start=1))
        assert result.merge_seconds is not None
        assert result.merge_seconds >= 0
        assert result.seconds >= 0.2 * 4
        assert result.seconds == pytest.approx(sum(result.block_seconds) + result.merge_seconds)
        assert result.summary.text.overview.startswith("概要")

    def test_should_summarize_one_block_directly_without_notes(
        self, generation: GenerationClient
    ) -> None:
        """
        【テスト対象】harness_run.request_summary
        【テスト内容】1 ブロックの要約（中間メモを作らず、直接要約する）
        【期待結果】ブロックごとの時間は空、統合の時間は None、合計は 0 より大きい
        """
        generation.start(generation_start(), timeout_seconds=START_TIMEOUT)
        log = run.EventLog(generation)
        log.start()
        try:
            result = run.request_summary(generation, log, ["only block"], timeout_seconds=30.0)
        finally:
            log.stop()
        assert result.block_seconds == ()
        assert result.merge_seconds is None
        assert result.seconds > 0

    def test_should_time_a_question_request_and_return_five_pairs(
        self, generation: GenerationClient
    ) -> None:
        """
        【テスト対象】harness_run.request_questions
        【テスト内容】生成に 0.3 秒かかる偽のエンジンへ、質問を依頼する
        【期待結果】作成時間は 0.3 秒以上。質問は 5 組
        """
        generation.start(
            generation_start(FakeGenerationOptions(delay_seconds=0.3)),
            timeout_seconds=START_TIMEOUT,
        )
        log = run.EventLog(generation)
        log.start()
        try:
            result = run.request_questions(
                generation,
                log,
                QuestionInput(transcript="Dana will confirm the fix.", summary=None),
                timeout_seconds=30.0,
            )
        finally:
            log.stop()
        assert result.seconds >= 0.3
        assert len(result.questions.pairs) == 5

    def test_should_raise_a_harness_error_when_the_worker_returns_an_error(
        self, generation: GenerationClient
    ) -> None:
        """
        【テスト対象】harness_run.request_questions
        【テスト内容】決めた形に合わない出力しか返さない偽のエンジン（作り直しても失敗する）
        【期待結果】HarnessError（失敗した測定の値を、成功した値として出さない）
        """
        generation.start(
            generation_start(FakeGenerationOptions(invalid_outputs=True)),
            timeout_seconds=START_TIMEOUT,
        )
        log = run.EventLog(generation)
        log.start()
        try:
            with pytest.raises(run.HarnessError):
                run.request_questions(
                    generation,
                    log,
                    QuestionInput(transcript="Dana will confirm the fix.", summary=None),
                    timeout_seconds=30.0,
                )
        finally:
            log.stop()

    def test_should_raise_a_harness_error_when_the_result_does_not_come(
        self, generation: GenerationClient
    ) -> None:
        """
        【テスト対象】harness_run.EventLog.wait_for
        【テスト内容】生成に 5 秒かかる偽のエンジンへ質問を依頼し、0.5 秒だけ待つ
        【期待結果】HarnessError（時間切れ）
        """
        generation.start(
            generation_start(FakeGenerationOptions(delay_seconds=5.0)),
            timeout_seconds=START_TIMEOUT,
        )
        log = run.EventLog(generation)
        log.start()
        try:
            with pytest.raises(run.HarnessError, match="来ません"):
                run.request_questions(
                    generation,
                    log,
                    QuestionInput(transcript="Dana will confirm the fix.", summary=None),
                    timeout_seconds=0.5,
                )
        finally:
            log.stop()


class TestTwoHourSummary:
    """2 時間分（2,320 件）の字幕を、最後まで要約の依頼として通せること。"""

    def test_should_time_every_block_of_a_two_hour_summary(
        self, generation: GenerationClient
    ) -> None:
        """
        【テスト対象】harness_run.request_summary と、2 時間分の字幕のファイルの読み取り
        【テスト内容】見本の字幕（116 件）を 2,320 件にくり返し（samples/make_long_subtitles.py と
            同じ作り方）、4,000 文字のブロックに分けて、偽の生成ワーカーへ要約を依頼する
        【期待結果】ブロックの数だけ、ブロックごとの時間が出る（20 ブロック以上）。統合の時間が
            出る。会議の長さは、字幕の位置から 7,200 秒以上になる（実モデルでの測定は時間が
            かかるため、ここでは偽のエンジンで、2 時間分でも最後まで動くことを確かめる）
        """
        import importlib.util

        from meeting_interpreter.generation.inputs import split_into_blocks

        samples = Path(__file__).resolve().parents[3] / "samples"
        spec = importlib.util.spec_from_file_location(
            "make_long_subtitles", samples / "make_long_subtitles.py"
        )
        assert spec is not None and spec.loader is not None
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        sample = tool.read_sample(
            (samples / "nasa-podcast-ep180-excerpt.subtitles.jsonl").read_text().splitlines()
        )
        built = tool.build_long(sample, 2320, gap_seconds=1.0)
        import json

        loaded = stats.read_subtitle_file(json.dumps(item, ensure_ascii=False) for item in built)
        blocks = split_into_blocks(loaded.english, 4000)
        assert len(loaded.english) == 2320
        assert loaded.last_end_seconds is not None and loaded.last_end_seconds >= 7200
        assert len(blocks) >= 20

        generation.start(generation_start(), timeout_seconds=START_TIMEOUT)
        log = run.EventLog(generation)
        log.start()
        try:
            result = run.request_summary(generation, log, blocks, timeout_seconds=120.0)
        finally:
            log.stop()
        assert len(result.block_seconds) == len(blocks)
        assert result.merge_seconds is not None
        assert result.seconds == pytest.approx(sum(result.block_seconds) + result.merge_seconds)


class TestStreamedRecordsFeedTheStats:
    """流した結果を、集計と報告へ渡せること（2 つのモジュールの継ぎ目）。"""

    def test_should_render_a_report_from_a_fake_run(self, interpreter: InterpreterClient) -> None:
        """
        【テスト対象】stream_audio の結果 → harness_stats.render_interpreter_report
        【テスト内容】偽のエンジンで流した結果から、報告を作る
        【期待結果】字幕 3 件の表と、10 秒を超えた字幕が 0 件であることが、文字になる
        """
        interpreter.start(interpreter_start(), timeout_seconds=START_TIMEOUT)
        outcome = run.stream_audio(interpreter, three_utterances(), speed=None)
        text = stats.render_interpreter_report(
            stats.InterpreterRunSummary(
                audio_path="fake.wav",
                audio_seconds=6.5,
                speed=None,
                records=outcome.records,
                backlog_peak_seconds=outcome.backlog_peak_seconds,
                startup_seconds=0.1,
                load_seconds=0.0,
                elapsed_seconds=outcome.elapsed_seconds,
                memory=stats.summarize_memory([]),
                network_attempts=outcome.stopped.network_attempts if outcome.stopped else None,
                settings_text=run.settings_text(INTERPRETER_SETTINGS),
            )
        )
        assert "字幕: 3 件" in text
        assert "interpreter_cpu_threads=2" in text
