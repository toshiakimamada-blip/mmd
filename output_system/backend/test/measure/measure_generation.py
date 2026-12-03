"""生成エンジン（生成ワーカー）を本物の AI モデル（Qwen3-4B）で動かし、要約と質問を測る。

作成時間とメモリを出す。pytest は集めない。画面・アプリサーバー・作成ジョブ管理部を通さず、
字幕のファイルから、生成ワーカーへ直接、要約と質問を依頼する。

字幕は、JSON 行のファイル（1 行 1 件。`english` が要る）。通訳エンジンの測定
（measure_interpreter.py）の出力を、そのまま渡せる。2 時間分の字幕は、見本の字幕をくり返す道具
（output_system/samples/make_long_subtitles.py）で作る。

次の順に作り、それぞれの所要時間を求める。基本設計書の目標は、非機能要件設計書の「目標ごとの手立てと
測り方」と「メモリの配分」にある。

1. 起動: ワーカーを起動してから準備完了まで（モデルの読み込み）。質問の作成時間に含める
2. 質問（会議中の場面）: その時点までの字幕から、質問を作る。目標は 3 分以内（起動を含む）
3. 要約: 字幕をブロックに分けて、4 項目の要約を作る。目標は、会議の長さの 4 分の 1 以内
   （2 時間の会議で 30 分以内）。ブロックごとの時間と、統合の時間を出す
4. 質問（会議後で要約ありの場面）: 要約と直近の字幕から、質問を作る

メモリは、ワーカーの常駐メモリの最大（0.5 秒ごとに /proc を読む）。目標は、生成ワーカーが 4.5GB 以内
（利用時）、3.5GB 以内（自動テスト時）。

使い方（output_system/backend/ で）
    uv run python test/measure/measure_generation.py --models-dir /tmp/mmd-models \\
        --subtitles ../samples/nasa-podcast-ep180-excerpt.subtitles.jsonl
    # 2 時間分の字幕でも測る（見本をくり返して作った字幕。要約だけが長くなる）
    python3 -I ../samples/make_long_subtitles.py \\
        ../samples/nasa-podcast-ep180-excerpt.subtitles.jsonl /tmp/long-1500.jsonl --lines 1500
    uv run python test/measure/measure_generation.py --models-dir /tmp/mmd-models \\
        --subtitles ../samples/nasa-podcast-ep180-excerpt.subtitles.jsonl \\
        --long-subtitles /tmp/long-1500.jsonl
    # ブロックの大きさ（調整値 generation_input_max_chars）を変えて比べる
    uv run python test/measure/measure_generation.py --models-dir /tmp/mmd-models \\
        --subtitles ../samples/nasa-podcast-ep180-excerpt.subtitles.jsonl \\
        --block-chars 2000,4000,8000

    --subtitles FILE: 字幕のファイル。省略すると、測定用の英語の会議（test/meeting_subtitles.py。
        実際の会議の記録ではない）の約 100 行
    --long-subtitles FILE: 長い会議の字幕。要約だけを、これでも測る
    --long-lines N: --subtitles の字幕を N 行になるまでくり返して、長い会議の字幕にする
        （--subtitles が無いときは、test/meeting_subtitles.py の long_meeting(N)）
    --meeting: 会議中の割り当て（スレッド数と優先度を減らす）で動かす
    --threads N: スレッド数を、調整値の代わりに指定する
    --nice N: nice 値（大きいほど CPU を譲る）を、調整値の代わりに指定する
    --block-chars A,B,C: ブロックの大きさ（文字数）を変えて、大きさごとに測る。大きさごとに、
        ワーカーを起動し直す
    --questions-only: 質問（会議中の場面）だけを測る。要約と、要約ありの質問は飛ばす
    --report-out FILE: 報告（Markdown）の書き出し先。--json-out FILE: 結果（JSON）の書き出し先

測っている間は、ほかの重い処理（pytest 全体など）を動かさない。文章生成の速さは、CPU の空きに強く
左右される。会議の内容（要約と質問の文面）が標準出力に出る。
"""

import argparse
import dataclasses
import json
import sys
import time
from pathlib import Path

import harness_run as run
import harness_stats as stats

from meeting_interpreter.generation.client import GenerationClient
from meeting_interpreter.generation.inputs import (
    QuestionScene,
    build_question_input,
    split_into_blocks,
)
from meeting_interpreter.generation.protocol import CpuMode, Stopped
from meeting_subtitles import long_meeting, sample_meeting

# 質問の作成と、要約の作成を待つ上限（秒）。2 時間分の要約は約 30〜40 分かかる。
QUESTION_TIMEOUT_SECONDS = 1800.0
SUMMARY_TIMEOUT_SECONDS = 7200.0
# 停止を待つ上限（秒）。
STOP_TIMEOUT_SECONDS = 30.0

# 実際に使う、字幕を作る道具の置き場（samples/）。--long-lines が使う。
_SAMPLES_DIR = Path(__file__).resolve().parents[3] / "samples"


def write(text: str = "") -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--models-dir", type=Path, required=True)
    parser.add_argument("--subtitles", type=Path, default=None, help="字幕のファイル（JSON 行）")
    parser.add_argument("--long-subtitles", type=Path, default=None, help="長い会議の字幕")
    parser.add_argument("--long-lines", type=int, default=0, help="長い会議の字幕の行数")
    parser.add_argument("--meeting", action="store_true", help="会議中の割り当てで動かす")
    parser.add_argument("--threads", type=int, default=None, help="スレッド数（調整値の代わり）")
    parser.add_argument("--nice", type=int, default=None, help="nice 値（調整値の代わり）")
    parser.add_argument("--block-chars", default=None, help="ブロックの大きさ。カンマ区切りで複数")
    parser.add_argument("--questions-only", action="store_true", help="質問だけを測る")
    parser.add_argument("--meeting-minutes", type=float, default=None, help="会議の長さ（分）")
    parser.add_argument(
        "--report-out", type=Path, default=None, help="報告（Markdown）の書き出し先"
    )
    parser.add_argument("--json-out", type=Path, default=None, help="結果（JSON）の書き出し先")
    return parser


def load_subtitles(path: Path | None) -> stats.SubtitleFile:
    """字幕のファイルを読む。省略したときは、測定用の英語の会議。"""
    if path is None:
        return stats.SubtitleFile(sample_meeting(), None)
    result = stats.read_subtitle_file(path.read_text(encoding="utf-8").splitlines())
    if not result.english:
        raise SystemExit(f"{path} に、字幕（english を持つ JSON 行）がありません")
    return result


def repeat_subtitles(path: Path | None, line_count: int) -> stats.SubtitleFile:
    """字幕を、line_count 行になるまでくり返した、長い会議の字幕。"""
    if path is None:
        return stats.SubtitleFile(long_meeting(line_count), None)
    sys.path.insert(0, str(_SAMPLES_DIR))
    import make_long_subtitles  # noqa: PLC0415 (samples/ の道具。--long-lines のときだけ読む)

    sample = make_long_subtitles.read_sample(path.read_text(encoding="utf-8").splitlines())
    built = make_long_subtitles.build_long(sample, line_count, gap_seconds=1.0)
    return stats.read_subtitle_file(json.dumps(item, ensure_ascii=False) for item in built)


def measure_summary(
    client: GenerationClient,
    log: run.EventLog,
    subtitles: stats.SubtitleFile,
    block_chars: int,
    meeting_minutes: float | None,
    label: str,
) -> tuple[stats.SummaryMeasurement, run.SummaryRun]:
    """字幕をブロックに分けて、要約を作り、時間を測る。"""
    blocks = split_into_blocks(subtitles.english, block_chars)
    write(f"- {label}: 字幕 {len(subtitles.english)} 行 -> {len(blocks)} ブロックを依頼します")
    result = run.request_summary(client, log, blocks, timeout_seconds=SUMMARY_TIMEOUT_SECONDS)
    write(
        f"  -> {label}ができた: {result.seconds:.1f} 秒"
        f"（統合 {stats.seconds_cell(result.merge_seconds)} 秒）"
    )
    if meeting_minutes is not None:
        meeting, estimated = meeting_minutes * 60, False
    else:
        meeting = stats.meeting_seconds(
            line_count=len(subtitles.english), last_end_seconds=subtitles.last_end_seconds
        )
        estimated = subtitles.last_end_seconds is None
    text = result.summary.text
    return (
        stats.SummaryMeasurement(
            line_count=len(subtitles.english),
            char_count=sum(len(line) for line in subtitles.english),
            block_chars=block_chars,
            block_count=len(blocks),
            total_seconds=result.seconds,
            block_seconds=result.block_seconds,
            merge_seconds=result.merge_seconds,
            meeting_seconds=meeting,
            meeting_seconds_estimated=estimated,
            overview=text.overview,
            key_points=text.key_points,
            decisions=text.decisions,
            action_items=text.action_items,
        ),
        result,
    )


def measure_once(arguments: argparse.Namespace, config: run.Config, block_chars: int):
    """ワーカーを 1 回起動して、質問と要約を測る。ブロックの大きさ 1 つ分。"""
    mode = CpuMode.MEETING if arguments.meeting else CpuMode.NORMAL
    overrides: dict[str, object] = {"generation_input_max_chars": block_chars}
    if arguments.threads is not None:
        overrides["generation_cpu_threads_normal"] = arguments.threads
        overrides["generation_cpu_threads_during_meeting"] = arguments.threads
    if arguments.nice is not None:
        key = "generation_nice_during_meeting" if arguments.meeting else "generation_nice_normal"
        overrides[key] = arguments.nice
    settings = run.generation_settings(config, **overrides)
    threads = (
        settings.generation_cpu_threads_during_meeting
        if arguments.meeting
        else settings.generation_cpu_threads_normal
    )
    nice = (
        settings.generation_nice_during_meeting
        if arguments.meeting
        else settings.generation_nice_normal
    )
    cpu_text = (
        f"{'会議中' if arguments.meeting else '通常'}の割り当て（{threads} スレッド、nice {nice}）"
    )

    base = load_subtitles(arguments.subtitles)
    long_source = None
    if arguments.long_subtitles is not None:
        long_source = load_subtitles(arguments.long_subtitles)
    elif arguments.long_lines:
        long_source = repeat_subtitles(arguments.subtitles, arguments.long_lines)

    client = GenerationClient()
    sampler = run.MemorySampler()
    questions: list[stats.QuestionMeasurement] = []
    summaries: list[stats.SummaryMeasurement] = []
    stopped = None
    try:
        with sampler:
            started = time.monotonic()
            ready = client.start(
                run.build_generation_start(config, settings, arguments.models_dir, mode),
                timeout_seconds=run.START_TIMEOUT_SECONDS,
            )
            startup = time.monotonic() - started
            write(f"- 起動: {startup:.1f} 秒（モデルの読み込み {ready.load_seconds:.1f} 秒）")
            log = run.EventLog(client)
            log.start()
            try:
                short_text = None
                question_input = build_question_input(
                    QuestionScene.DURING_MEETING, base.english, None, block_chars
                )
                result = run.request_questions(
                    client, log, question_input, timeout_seconds=QUESTION_TIMEOUT_SECONDS
                )
                write(
                    f"  -> 質問（会議中の場面）ができた: {result.seconds:.1f} 秒"
                    f"（起動を含めて {result.seconds + startup:.1f} 秒）"
                )
                questions.append(
                    stats.QuestionMeasurement(
                        "会議中の場面",
                        len(question_input.transcript),
                        result.seconds,
                        startup,
                        tuple((pair.english, pair.japanese) for pair in result.questions.pairs),
                    )
                )
                if not arguments.questions_only:
                    measurement, outcome = measure_summary(
                        client, log, base, block_chars, arguments.meeting_minutes, "要約"
                    )
                    summaries.append(measurement)
                    short_text = outcome.summary.text
                    question_input = build_question_input(
                        QuestionScene.AFTER_MEETING_WITH_SUMMARY,
                        base.english,
                        short_text,
                        block_chars,
                    )
                    summary_chars = sum(
                        len(part)
                        for part in (
                            short_text.overview,
                            short_text.key_points,
                            short_text.decisions,
                            short_text.action_items,
                        )
                    )
                    result = run.request_questions(
                        client, log, question_input, timeout_seconds=QUESTION_TIMEOUT_SECONDS
                    )
                    write(f"  -> 質問（会議後で要約あり）ができた: {result.seconds:.1f} 秒")
                    questions.append(
                        stats.QuestionMeasurement(
                            "会議後で要約あり",
                            len(question_input.transcript) + summary_chars,
                            result.seconds,
                            None,
                            tuple((pair.english, pair.japanese) for pair in result.questions.pairs),
                        )
                    )
                    # 最も長い測定（2 時間分の要約）は、ほかを済ませてから、最後に行う。
                    if long_source is not None:
                        measurement, _ = measure_summary(
                            client,
                            log,
                            long_source,
                            block_chars,
                            arguments.meeting_minutes,
                            "要約（長い会議）",
                        )
                        summaries.append(measurement)
            finally:
                log.stop()
            stopped = client.stop(timeout_seconds=STOP_TIMEOUT_SECONDS)
    except run.HarnessError as error:
        client.stop(timeout_seconds=5)
        raise SystemExit(f"測定に失敗しました: {error}") from error
    return stats.GenerationRunSummary(
        subtitle_source=str(arguments.subtitles)
        if arguments.subtitles
        else "test/meeting_subtitles.py",
        cpu_text=cpu_text,
        startup_seconds=startup,
        load_seconds=ready.load_seconds,
        summaries=summaries,
        questions=questions,
        memory=sampler.summary(),
        network_attempts=stopped.network_attempts if isinstance(stopped, Stopped) else None,
        settings_text=run.settings_text(settings),
    )


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    config = run.load_config()
    sizes = (
        [int(item) for item in arguments.block_chars.split(",")]
        if arguments.block_chars
        else [config.tuning.generation_input_max_chars]
    )
    results = []
    for size in sizes:
        write(f"# ブロックの大きさ {size} 文字で測ります")
        results.append(measure_once(arguments, config, size))
    if arguments.json_out is not None:
        arguments.json_out.write_text(
            json.dumps(
                [dataclasses.asdict(result) for result in results], ensure_ascii=False, indent=1
            )
        )
    reports = [stats.render_generation_report(result) for result in results]
    text = "\n".join(reports)
    if len(results) > 1:
        text += "\n## ブロックの大きさを変えた比べ\n\n" + "\n".join(
            stats.render_block_comparison(
                [item for result in results for item in result.summaries[-1:]],
                startup_seconds=results[0].startup_seconds,
            )
        )
    write(text)
    if arguments.report_out is not None:
        arguments.report_out.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
