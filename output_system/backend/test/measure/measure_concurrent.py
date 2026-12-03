"""通訳エンジンと生成エンジンを同時に動かし、字幕の遅れの推移・質問の作成時間・合計メモリを測る。

pytest は集めない。画面・アプリサーバー・会議管理部を通さず、通訳ワーカーへ音声を実時間で
流しながら、同じ時間に、生成ワーカーを動かす。この測定が、最大のリスク（字幕の遅れ・メモリ）に
最も直結する。

場面は 2 つ。
- question（既定）: 会議中に質問を作る。音声を送り始めて --question-at 秒後に、生成ワーカーを
  「会議中」の割り当て（スレッド数と nice 値）で起動し、いまの字幕から質問を作らせる。質問が
  できたらワーカーを止める。質問の作成時間は、起動（モデルの読み込み）を含めて、3 分と比べる
- other-summary: ほかの会議の要約が、ブロックの途中まで動いているところへ、会議を始める。
  要約を先に動かし、--summary-warmup 秒後に会議を始め、要約に区切りで止まるよう求める。
  要約が区切りで止まるまでの時間と、そのあと字幕の遅れが 10 秒以内へ戻るまでの時間を測る

出力は、質問の作成時間（起動・生成・合計）、字幕の遅れ（質問の前・中・あと）、遅れの推移
（10 秒ごと）、プロセスごとのメモリと合計。合計は、利用時 7.0GB・自動テスト時 7.4GB の配分に
収まるかを比べる。収まらないときは、そのことと超えた量を書く。

使い方（output_system/backend/ で）
    uv run python test/measure/measure_concurrent.py --models-dir /tmp/mmd-models \\
        --speech ../samples/nasa-podcast-ep180-excerpt.wav --repeat 1 --question-at 60
    # 長い会議の途中で作る質問（2 時間分の字幕を、質問の入力の元にする）
    uv run python test/measure/measure_concurrent.py --models-dir /tmp/mmd-models \\
        --speech ../samples/nasa-podcast-ep180-excerpt.wav --repeat 1 --question-at 60 \\
        --seed-subtitles /tmp/long-1500.jsonl
    # 会議中の生成ワーカーの割り当て（スレッド数）を変えて比べる。値ごとに、最初から測り直す
    uv run python test/measure/measure_concurrent.py --models-dir /tmp/mmd-models \\
        --speech ../samples/nasa-podcast-ep180-excerpt.wav --repeat 1 --threads 1,2,4 --nice 10
    # ほかの会議の要約が動いている間に、会議を始める
    uv run python test/measure/measure_concurrent.py --models-dir /tmp/mmd-models \\
        --speech ../samples/nasa-podcast-ep180-excerpt.wav --repeat 1 --scenario other-summary \\
        --seed-subtitles /tmp/long-1500.jsonl --summary-lines 300

    --scenario {question,other-summary}: 場面
    --question-at N: 質問を依頼する時刻（音声を送り始めてから N 秒後。既定 60）
    --seed-subtitles FILE: 字幕のファイル（JSON 行）。question では、質問の入力の先頭に足す、
        会議のそれまでの字幕。other-summary では、要約する字幕
    --summary-lines N: other-summary で、要約する字幕の行数（既定: ファイルの全部）
    --summary-warmup N: other-summary で、会議の開始の何秒前から要約を動かすか（既定 20）
    --threads A,B: 会議中の生成ワーカーのスレッド数（既定: 調整値）。複数なら、値ごとに測り、
        最後に比べる
    --nice N: 会議中の生成ワーカーの nice 値（既定: 調整値）
    --interpreter-threads N: 通訳ワーカーのスレッド数（既定: 調整値）
    --block-chars N: 質問の入力の上限と、要約のブロックの大きさ（既定: 調整値）
    --speed X・--fast: 音声を流す速さ（既定は実時間）
    --seconds N: 音声の先頭の N 秒だけ流す
    --repeat N・--gap S: 音声をくり返す回数と、間の無音（既定 1 回・1 秒）
    --app-server-mb X: 合計に足す、アプリサーバーの常駐メモリ（既定 55.1。既存の測定の値）
    --report-out FILE・--json-out FILE: 報告（Markdown）と結果（JSON）の書き出し先

測っている間は、ほかの重い処理を動かさない。会議の内容（質問の文面）は、標準出力に出さない。
"""

import argparse
import dataclasses
import json
import sys
from pathlib import Path

import harness_run as run
import harness_stats as stats

from interpreter_audio import load_speech, silence
from meeting_interpreter.generation.client import GenerationClient
from meeting_interpreter.generation.inputs import split_into_blocks
from meeting_interpreter.generation.protocol import CpuMode
from meeting_interpreter.interpreter.client import InterpreterClient

BYTES_PER_SECOND = run.BYTES_PER_SECOND


def write(text: str = "") -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--models-dir", required=True, type=Path)
    parser.add_argument("--speech", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--gap", type=float, default=1.0)
    parser.add_argument("--seconds", type=float, default=None)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--scenario", choices=("question", "other-summary"), default="question")
    parser.add_argument("--question-at", type=float, default=60.0)
    parser.add_argument("--seed-subtitles", type=Path, default=None)
    parser.add_argument("--summary-lines", type=int, default=0)
    parser.add_argument("--summary-warmup", type=float, default=20.0)
    parser.add_argument("--threads", default=None, help="会議中のスレッド数（カンマ区切り）")
    parser.add_argument("--nice", type=int, default=None)
    parser.add_argument("--interpreter-threads", type=int, default=None)
    parser.add_argument("--block-chars", type=int, default=None)
    parser.add_argument("--app-server-mb", type=float, default=stats.APP_SERVER_REFERENCE_MB)
    parser.add_argument("--report-out", type=Path, default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    return parser


def measure_once(
    arguments: argparse.Namespace,
    config: run.Config,
    audio: bytes,
    seed: stats.SubtitleFile,
    threads: int | None,
) -> tuple[stats.ConcurrentRunSummary, list[str]]:
    """通訳と生成を同時に動かして、1 回測る。割り当て 1 通り分。"""
    generation = run.generation_settings(
        config,
        generation_cpu_threads_during_meeting=threads,
        generation_nice_during_meeting=arguments.nice,
        generation_input_max_chars=arguments.block_chars,
    )
    interpreter = run.interpreter_settings(
        config, interpreter_cpu_threads=arguments.interpreter_threads
    )
    block_chars = generation.generation_input_max_chars
    scenario = (
        run.SCENARIO_QUESTION if arguments.scenario == "question" else run.SCENARIO_OTHER_SUMMARY
    )
    lines = seed.english[: arguments.summary_lines] if arguments.summary_lines else seed.english
    plan = run.ConcurrentPlan(
        scenario=scenario,
        audio=audio,
        speed=None if arguments.fast else arguments.speed,
        question_at_seconds=arguments.question_at,
        seed_lines=tuple(seed.english) if scenario == run.SCENARIO_QUESTION else (),
        question_max_chars=block_chars,
        summary_blocks=tuple(split_into_blocks(lines, block_chars))
        if scenario == run.SCENARIO_OTHER_SUMMARY
        else (),
        summary_warmup_seconds=arguments.summary_warmup,
        stream_deadline_seconds=len(audio) / BYTES_PER_SECOND + 3600.0,
    )
    client = InterpreterClient()
    sampler = run.MemorySampler()
    try:
        with sampler:
            outcome = run.run_concurrent(
                plan,
                interpreter=client,
                interpreter_start=run.build_interpreter_start(
                    config, interpreter, arguments.models_dir
                ),
                make_generation_client=GenerationClient,
                generation_start=run.build_generation_start(
                    config, generation, arguments.models_dir, CpuMode.MEETING
                ),
            )
            client.wait_exit(timeout_seconds=10)
    except run.HarnessError as error:
        raise SystemExit(f"測定に失敗しました: {error}") from error
    finally:
        client.stop()
    summary = stats.ConcurrentRunSummary(
        scenario=scenario,
        audio_path=str(arguments.speech)
        + (f" × {arguments.repeat} 回" if arguments.repeat != 1 else ""),
        audio_seconds=len(audio) / BYTES_PER_SECOND,
        records=outcome.records,
        question=outcome.question,
        summary_interrupted_at=outcome.summary_interrupted_at,
        summary_warmup_seconds=outcome.summary_warmup_seconds,
        memory=sampler.summary(),
        settings_text=run.settings_text(interpreter) + "; " + run.settings_text(generation),
        generation_threads=generation.generation_cpu_threads_during_meeting,
        generation_nice=generation.generation_nice_during_meeting,
        app_server_mb=arguments.app_server_mb,
    )
    return summary, outcome.errors


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    if arguments.speed <= 0:
        raise SystemExit("--speed は 0 より大きい数にしてください")
    config = run.load_config()

    run.require_audio(arguments.speech)
    speech = load_speech(str(arguments.speech))
    gap = silence(arguments.gap)
    audio = silence(1.0) + gap.join([speech] * arguments.repeat) + gap
    if arguments.seconds is not None:
        audio = audio[: int(arguments.seconds * BYTES_PER_SECOND) // 2 * 2]
    seed = stats.SubtitleFile([], None)
    if arguments.seed_subtitles is not None:
        seed = stats.read_subtitle_file(
            arguments.seed_subtitles.read_text(encoding="utf-8").splitlines()
        )
    if arguments.scenario == "other-summary" and not seed.english:
        raise SystemExit("other-summary には、要約する字幕（--seed-subtitles）が要ります")

    thread_values: list[int | None] = (
        [int(item) for item in arguments.threads.split(",")] if arguments.threads else [None]
    )
    summaries: list[stats.ConcurrentRunSummary] = []
    reports: list[str] = []
    for threads in thread_values:
        write(f"# 会議中の生成ワーカー: {'調整値' if threads is None else threads} で測ります")
        summary, errors = measure_once(arguments, config, audio, seed, threads)
        summaries.append(summary)
        report = stats.render_concurrent_report(summary)
        if errors:
            report += "\n## 測定の問題\n\n" + "\n".join(f"- {message}" for message in errors) + "\n"
        reports.append(report)
        write(report)
    text = "\n".join(reports)
    if len(summaries) > 1:
        comparison = "\n".join(stats.render_allocation_comparison(summaries))
        text += "\n## 会議中の割り当てを変えた比べ\n\n" + comparison + "\n"
        write("## 会議中の割り当てを変えた比べ\n\n" + comparison)
    if arguments.report_out is not None:
        arguments.report_out.write_text(text)
    if arguments.json_out is not None:
        arguments.json_out.write_text(
            json.dumps(
                [dataclasses.asdict(item) for item in summaries], ensure_ascii=False, indent=1
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
