"""通訳と生成を同時に動かす部分（test/measure/harness_run.py の run_concurrent）のテスト。

AI モデルは使わない。通訳ワーカーも生成ワーカーも、偽のエンジンで、実際のプロセスとして
同時に動かす。
偽の生成は、決めた秒数だけ待つ（FakeGenerationOptions）ため、要約が区切りで止まる時刻と、
質問の作成の時刻を、決まった範囲で確かめられる。
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measure"))

import harness_run as run  # noqa: E402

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

# 声（音）1 秒 + 無音 1 秒を 7 回。先頭に無音 0.5 秒。14.5 秒。
AUDIO = silence(0.5) + (tone(1.0) + silence(1.0)) * 7


class SpyGenerationClient(GenerationClient):
    """質問の入力を控える生成ワーカーのクライアント。入力に、いまの字幕が入ったかを確かめる。"""

    inputs: list[QuestionInput] = []

    def create_questions(self, question_input: QuestionInput) -> None:
        type(self).inputs.append(question_input)
        super().create_questions(question_input)


@pytest.fixture(autouse=True)
def reset_spy() -> Iterator[None]:
    SpyGenerationClient.inputs = []
    yield


@pytest.fixture
def interpreter() -> Iterator[InterpreterClient]:
    instance = InterpreterClient()
    yield instance
    instance.stop()


def interpreter_start() -> InterpreterStart:
    return InterpreterStart(
        trace_id="t-concurrent",
        engine="fake",
        settings=INTERPRETER_SETTINGS,
        fake=FakeEngineOptions(),
    )


def generation_start(delay: float) -> GenerationStart:
    return GenerationStart(
        trace_id="t-concurrent",
        engine="fake",
        settings=GENERATION_SETTINGS,
        cpu_mode=CpuMode.MEETING,
        fake=FakeGenerationOptions(delay_seconds=delay),
    )


class TestQuestionScenario:
    """会議中に質問を作る場面。"""

    def test_should_ask_during_the_meeting_and_finish_both_engines(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.run_concurrent（質問の場面）
        【テスト内容】7 回の発話の音声を 4 倍の速さで流し、0.5 秒後に質問を依頼する。
            生成は 0.3 秒かかる
        【期待結果】質問ができる（5 組）。時刻は、依頼 < 準備完了 < 完了の順で、すべて 0 以上。
            通訳の字幕は 7 件とも出る。失敗は無い。字幕の時刻は、会議の開始（通訳ワーカーの起動を
            始めた時点）からになり、最初の字幕を送った時刻は、起動にかかった時間以上
        """
        outcome = run.run_concurrent(
            run.ConcurrentPlan(
                scenario=run.SCENARIO_QUESTION,
                audio=AUDIO,
                speed=4.0,
                question_at_seconds=0.5,
                generation_timeout_seconds=60.0,
            ),
            interpreter=interpreter,
            interpreter_start=interpreter_start(),
            make_generation_client=SpyGenerationClient,
            generation_start=generation_start(0.3),
        )
        assert outcome.errors == []
        assert outcome.question is not None
        question = outcome.question
        assert 0 <= question.requested_at < question.ready_at < question.finished_at
        assert question.finished_at - question.ready_at >= 0.3
        assert len(outcome.question_pairs) == 5
        assert len(outcome.records) == 7
        assert outcome.records[0].sent_seconds >= outcome.interpreter_startup_seconds - 0.05
        assert outcome.stream.stopped is not None

    def test_should_build_the_question_from_the_seed_and_the_subtitles_so_far(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.run_concurrent の質問の入力
        【テスト内容】会議のそれまでの字幕として 2 行（seed_lines）を渡し、音声の 2.5 秒後に
            質問を依頼する
        【期待結果】質問の入力の先頭に、渡した 2 行が入り、そのあとに、通訳エンジンが出した字幕
            （偽のエンジンの「utterance …」）が続く。会議の途中の質問が、会議の字幕を使うことの確認
        """
        run.run_concurrent(
            run.ConcurrentPlan(
                scenario=run.SCENARIO_QUESTION,
                audio=AUDIO,
                speed=4.0,
                question_at_seconds=2.5,
                seed_lines=("Earlier line one.", "Earlier line two."),
                generation_timeout_seconds=60.0,
            ),
            interpreter=interpreter,
            interpreter_start=interpreter_start(),
            make_generation_client=SpyGenerationClient,
            generation_start=generation_start(0.0),
        )
        assert len(SpyGenerationClient.inputs) == 1
        lines = SpyGenerationClient.inputs[0].transcript.splitlines()
        assert lines[:2] == ["Earlier line one.", "Earlier line two."]
        assert any(line.startswith("utterance ") for line in lines[2:])

    def test_should_report_the_failure_when_the_question_fails(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.run_concurrent
        【テスト内容】決めた形に合わない出力しか返さない偽の生成（質問の作成が失敗する）
        【期待結果】測定は最後まで終わり、通訳の字幕は 7 件出る。質問の時刻は無く、
            失敗が errors に残る（失敗した測定を、成功として出さない）
        """
        failing = GenerationStart(
            trace_id="t-concurrent",
            engine="fake",
            settings=GENERATION_SETTINGS,
            cpu_mode=CpuMode.MEETING,
            fake=FakeGenerationOptions(invalid_outputs=True),
        )
        outcome = run.run_concurrent(
            run.ConcurrentPlan(
                scenario=run.SCENARIO_QUESTION,
                audio=AUDIO,
                speed=4.0,
                question_at_seconds=0.5,
                generation_timeout_seconds=60.0,
            ),
            interpreter=interpreter,
            interpreter_start=interpreter_start(),
            make_generation_client=GenerationClient,
            generation_start=failing,
        )
        assert outcome.question is None
        assert outcome.errors
        assert len(outcome.records) == 7


class TestOtherSummaryScenario:
    """ほかの会議の要約が動いている間に、会議を始める場面。"""

    def test_should_stop_the_summary_at_a_block_boundary_when_the_meeting_starts(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.run_concurrent（ほかの会議の要約の場面）
        【テスト内容】1 回 0.6 秒かかる偽の生成で、6 ブロックの要約を始めて 0.3 秒たってから
            会議を始める
        【期待結果】要約が区切りで止まった時刻が、0 より大きく、会議の開始から 5 秒未満。
            要約が動いていた時間（0.3 秒）を控える。通訳の字幕は 7 件出る。失敗は無い
        """
        outcome = run.run_concurrent(
            run.ConcurrentPlan(
                scenario=run.SCENARIO_OTHER_SUMMARY,
                audio=AUDIO,
                speed=4.0,
                summary_blocks=tuple(f"block {n}" for n in range(6)),
                summary_warmup_seconds=0.3,
                generation_timeout_seconds=60.0,
            ),
            interpreter=interpreter,
            interpreter_start=interpreter_start(),
            make_generation_client=GenerationClient,
            generation_start=generation_start(0.6),
        )
        assert outcome.errors == []
        assert outcome.summary_interrupted_at is not None
        assert 0 < outcome.summary_interrupted_at < 5.0
        assert outcome.summary_warmup_seconds == 0.3
        assert len(outcome.records) == 7
        assert outcome.question is None

    def test_should_report_an_error_when_the_summary_finishes_before_it_can_be_stopped(
        self, interpreter: InterpreterClient
    ) -> None:
        """
        【テスト対象】harness_run.run_concurrent
        【テスト内容】1 ブロックだけの要約（直接要約するため、区切りが無く、会議の開始の前に終わる）
        【期待結果】止まった時刻は無く、「区切りで止まる前に終わりました」が errors に残る
            （場面を作れなかった測定を、成功として出さない）
        """
        outcome = run.run_concurrent(
            run.ConcurrentPlan(
                scenario=run.SCENARIO_OTHER_SUMMARY,
                audio=AUDIO,
                speed=4.0,
                summary_blocks=("only block",),
                summary_warmup_seconds=0.5,
                generation_timeout_seconds=60.0,
            ),
            interpreter=interpreter,
            interpreter_start=interpreter_start(),
            make_generation_client=GenerationClient,
            generation_start=generation_start(0.0),
        )
        assert outcome.summary_interrupted_at is None
        assert any("止まる前に終わりました" in message for message in outcome.errors)

    def test_should_refuse_a_plan_that_cannot_run(self, interpreter: InterpreterClient) -> None:
        """
        【テスト対象】harness_run.run_concurrent
        【テスト内容】知らない場面の名前と、要約のブロックが無い要約の場面
        【期待結果】どちらも ValueError（ワーカーを起動する前に断る）
        """
        for plan in (
            run.ConcurrentPlan(scenario="unknown", audio=AUDIO),
            run.ConcurrentPlan(scenario=run.SCENARIO_OTHER_SUMMARY, audio=AUDIO),
        ):
            with pytest.raises(ValueError):
                run.run_concurrent(
                    plan,
                    interpreter=interpreter,
                    interpreter_start=interpreter_start(),
                    make_generation_client=GenerationClient,
                    generation_start=generation_start(0.0),
                )
