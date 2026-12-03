"""通訳エンジン（通訳ワーカー）を本物の AI モデルで動かし、字幕の遅れ・段ごとの時間・メモリを測る。

pytest は集めない。画面・アプリサーバー・会議管理部を通さず、音声ファイルを通訳ワーカーへ直接流す。

英語の音声ファイル（16kHz・モノラルの WAV など。見本は output_system/samples/）を、0.5 秒ずつ送り、
次を出す。

- 字幕 1 件ごとの JSON（1 行 1 件）: 英語の原文・日本語訳・段ごとの時間（待ち・文字起こし・翻訳）・
  字幕の遅れ（先頭の音声を送ってから、字幕を受け取るまで）。--subtitles-out でファイルへ書く。
  省略すると、標準出力の表の前に出す。このファイルは、生成エンジンの測定（measure_generation.py）の
  入力にもなる
- 集計の表: 段ごとと合計の、中央値・95 パーセンタイル・最大、配分（基本設計書の字幕の遅れの配分）を
  超えた件数、10 秒を超えた字幕の件数、処理を待つ音声の長さの最大、ワーカーのメモリの最大

流し方は 2 つ。
- 実時間（既定）: 1 秒の音声を 1 秒かけて送る。実際の会議と同じ。字幕の遅れを目標と比べられる
- 最速（--fast）: 待たずに送る。処理の速さ（実時間の何倍か）を測る。遅れは目標と比べない

使い方（output_system/backend/ で）
    uv run python test/measure/measure_interpreter.py \\
        --models-dir /tmp/mmd-models --speech ../samples/nasa-podcast-ep180-excerpt.wav \\
        --repeat 1 --subtitles-out /tmp/subtitles.jsonl
    # 最速で流す
    uv run python test/measure/measure_interpreter.py --models-dir /tmp/mmd-models \\
        --speech ../samples/nasa-podcast-ep180-excerpt.wav --repeat 1 --fast
    # 先頭の 60 秒だけ（動作の確認）
    uv run python test/measure/measure_interpreter.py --models-dir /tmp/mmd-models \\
        --speech ../samples/nasa-podcast-ep180-excerpt.wav --repeat 1 --seconds 60

    --repeat N: 音声を N 回くり返す（既定 6。短い音声を何度も流すとき。見本は 1）
    --gap SECONDS: くり返しの間の無音（既定 1.5）
    --speed X: 実時間の X 倍で送る（既定 1。3 にすると、処理が追いつかない場面を作れる）
    --utterance-max・--end-silence・--transcription-beam・--translation-beam・--threads:
        調整値を、この実行の間だけ変える

外へ通信できない状態でも動くことを確かめるには、先頭に `unshare -n` を付ける。
測っている間は、ほかの重い処理を動かさない（CPU を使い切る測定のため）。
会議の内容（字幕）が標準出力に出る。実際の会議の音声で測るときは、出力の扱いに注意する。
"""

import argparse
import sys
import time
from pathlib import Path

import harness_run as run
import harness_stats as stats

from interpreter_audio import load_speech, silence
from meeting_interpreter.interpreter.client import InterpreterClient

BYTES_PER_SECOND = run.BYTES_PER_SECOND


def write(text: str = "") -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--models-dir", required=True, type=Path)
    parser.add_argument("--speech", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=6, help="音声を繰り返す回数")
    parser.add_argument("--gap", type=float, default=1.5, help="音声の間の無音（秒）")
    parser.add_argument("--seconds", type=float, default=None, help="先頭の何秒だけ流すか")
    parser.add_argument("--speed", type=float, default=1.0, help="送る速さ（1 は実時間）")
    parser.add_argument("--fast", action="store_true", help="待たずに送る（最速）")
    parser.add_argument(
        "--subtitles-out", type=Path, default=None, help="字幕の JSON 行の書き出し先"
    )
    parser.add_argument(
        "--report-out",
        type=Path,
        default=None,
        help="集計の報告（Markdown）の書き出し先。標準出力には、ワーカーのログも混ざるため",
    )
    parser.add_argument("--utterance-max", type=float, default=None, help="区切りの上限（秒）")
    parser.add_argument(
        "--end-silence", type=float, default=None, help="区切りを確定する無音（秒）"
    )
    parser.add_argument("--transcription-beam", type=int, default=None)
    parser.add_argument("--translation-beam", type=int, default=None)
    parser.add_argument("--threads", type=int, default=None, help="通訳ワーカーのスレッド数")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    if arguments.speed <= 0:
        raise SystemExit("--speed は 0 より大きい数にしてください")

    config = run.load_config()
    settings = run.interpreter_settings(
        config,
        utterance_max_seconds=arguments.utterance_max,
        utterance_end_silence_seconds=arguments.end_silence,
        transcription_beam_size=arguments.transcription_beam,
        translation_beam_size=arguments.translation_beam,
        interpreter_cpu_threads=arguments.threads,
    )
    run.require_audio(arguments.speech)
    speech = load_speech(str(arguments.speech))
    gap = silence(arguments.gap)
    audio = silence(1.0) + gap.join([speech] * arguments.repeat) + gap
    if arguments.seconds is not None:
        audio = audio[: int(arguments.seconds * BYTES_PER_SECOND) // 2 * 2]
    audio_seconds = len(audio) / BYTES_PER_SECOND

    client = InterpreterClient()
    sampler = run.MemorySampler()
    try:
        with sampler:
            started = time.monotonic()
            ready = client.start(
                run.build_interpreter_start(config, settings, arguments.models_dir),
                timeout_seconds=run.START_TIMEOUT_SECONDS,
            )
            startup = time.monotonic() - started
            outcome = run.stream_audio(
                client, audio, speed=None if arguments.fast else arguments.speed
            )
            client.wait_exit(timeout_seconds=10)
    except run.HarnessError as error:
        raise SystemExit(f"測定に失敗しました: {error}") from error
    finally:
        client.stop()

    lines = [stats.encode_subtitle_line(record) for record in outcome.records]
    if arguments.subtitles_out is not None:
        arguments.subtitles_out.write_text("\n".join(lines) + ("\n" if lines else ""))
    else:
        for line in lines:
            write(line)
        write()
    report = stats.render_interpreter_report(
        stats.InterpreterRunSummary(
            audio_path=str(arguments.speech)
            + (f" × {arguments.repeat} 回" if arguments.repeat != 1 else ""),
            audio_seconds=audio_seconds,
            speed=None if arguments.fast else arguments.speed,
            records=outcome.records,
            backlog_peak_seconds=outcome.backlog_peak_seconds,
            startup_seconds=startup,
            load_seconds=ready.load_seconds,
            elapsed_seconds=outcome.elapsed_seconds,
            memory=sampler.summary(),
            network_attempts=outcome.stopped.network_attempts if outcome.stopped else None,
            settings_text=run.settings_text(settings),
        )
    )
    write(report)
    if arguments.report_out is not None:
        arguments.report_out.write_text(report)
    if outcome.error_count:
        write(f"- ワーカーが返したエラー（文字起こしの失敗など）: {outcome.error_count} 件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
