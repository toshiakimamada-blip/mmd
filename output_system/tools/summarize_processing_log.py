#!/usr/bin/env python3
"""アプリの処理ログから、会議ごとの測定値を集計して、Markdown で出す。

読むのは、コンテナの標準出力に出たログ（JSON 1 行）。`docker logs` の出力をそのまま渡せる。
JSON でない行（起動の知らせ、部品の警告など）と、使わない種類の JSON の行（接続ログなど）は
読み飛ばす。`docker logs -t` が付ける行頭の日時も読み飛ばす。

使い方（標準ライブラリだけで動く。`output_system/` で実行する）:

    docker logs toshiakimamada-blip-mmd-output-system 2>&1 \\
        | python3 -I tools/summarize_processing_log.py
    python3 -I tools/summarize_processing_log.py app.log
    python3 -I tools/summarize_processing_log.py app.log --meeting 0123456789abcdef0123456789abcdef

集計する値（会議ごと）
- 字幕の件数と、字幕の遅れ（`subtitle_sent` の `duration_ms`）の中央値・95 パーセンタイル・最大・
  10 秒を超えた件数
- 最初の字幕を画面へ送るまでの時間（`first_subtitle_ms`）
- 段ごとの所要時間（待ち・文字起こし・翻訳・保存と通知。中央値と最大）
- 会議の終了・中断の時点の、プロセスごとのメモリの使用量（`process_memory`）。作成ジョブの終了の
  時点の値も同じ表に並べる
- 字幕の遅れの判定から除く区間（質問の作成・ほかの会議の要約・AI モデルの読み込み）の一覧

数え方
- 中央値: 小さい順に並べて、真ん中の値（件数が偶数のときは、真ん中の 2 つの平均）。
- 95 パーセンタイル: 最近順位法。小さい順に並べた ceil(0.95 × 件数) 番目の値（実際に出た値）。
- 10 秒を超えた件数: 遅れが 10 秒より長い字幕の件数（ちょうど 10 秒は含めない）。
- 字幕の遅れ・最初の字幕までの時間・段の時間は、ログの値（ミリ秒）を秒に直して表す。
- メモリの MB は 1 MB = 1,048,576 バイト。

部品は `measure_report/`（このファイルと同じ場所）にある。`python3 -I` は、このファイルの場所を
探す場所へ入れないため、下で、探す場所の末尾へ足す（標準ライブラリを、同じ名前のファイルで
隠さないよう、先頭には置かない）。
"""

import argparse
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.append(_TOOLS_DIR)

from measure_report.log_reader import (  # noqa: E402
    PROCESS_ROLES,
    STAGES,
    JobRecord,
    MeetingStats,
    MemoryRow,
    MemorySnapshot,
    ReadResult,
    parse_line,
    read_logs,
)
from measure_report.sections import (  # noqa: E402
    extract_sections,
    sections_table,
)
from measure_report.tables import (  # noqa: E402
    CAVEAT,
    DEFAULT_LIMIT_SECONDS,
    JOB_LABELS,
    PERCENTILE,
    ROLE_LABELS,
    TRIGGER_LABELS,
    render,
)
from measure_report.values import percentile  # noqa: E402

# テストと、ほかの道具が使う名前を、ここから取り出せるようにする。
__all__ = [
    "CAVEAT",
    "DEFAULT_LIMIT_SECONDS",
    "JOB_LABELS",
    "PERCENTILE",
    "PROCESS_ROLES",
    "ROLE_LABELS",
    "STAGES",
    "TRIGGER_LABELS",
    "JobRecord",
    "MeetingStats",
    "MemoryRow",
    "MemorySnapshot",
    "ReadResult",
    "main",
    "parse_line",
    "percentile",
    "read_logs",
    "render",
]


def _open_inputs(paths: list[str]) -> Iterator[TextIO]:
    """入力を開く。パスが無いときと「-」は標準入力。"""
    if not paths:
        yield sys.stdin
        return
    for path in paths:
        if path == "-":
            yield sys.stdin
            continue
        with open(path, encoding="utf-8", errors="replace") as stream:
            yield stream


def _lines(paths: list[str]) -> Iterator[str]:
    """すべての入力の行を、順に返す。"""
    for stream in _open_inputs(paths):
        yield from stream


def build_parser() -> argparse.ArgumentParser:
    """コマンドの引数の定義。"""
    parser = argparse.ArgumentParser(
        description="アプリの処理ログから、会議ごとの測定値を Markdown で集計します。",
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="処理ログのファイル（docker logs の出力）。省略するか「-」で標準入力から読みます",
    )
    parser.add_argument(
        "--meeting",
        action="append",
        default=[],
        metavar="会議番号",
        help="この会議だけ集計します。何回でも指定できます",
    )
    parser.add_argument(
        "--limit-seconds",
        type=float,
        default=DEFAULT_LIMIT_SECONDS,
        help=f"字幕の遅れの目標（秒）。既定は {DEFAULT_LIMIT_SECONDS:g}",
    )
    parser.add_argument(
        "--cutoff-minutes",
        type=float,
        default=10.0,
        help="打ち切りの基準時刻。会議の終了の何分前か（仮置き）。既定は 10",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """コマンドの入口。終了コードを返す（0: 表を出した。1: 会議の記録が無い）。"""
    arguments = build_parser().parse_args(argv)
    wanted = frozenset(arguments.meeting) if arguments.meeting else None
    result = read_logs(_lines(arguments.files), wanted)
    sys.stdout.write(render(result, arguments.limit_seconds))
    lines: list[str] = []
    for meeting in result.meetings.values():
        cutoff = (
            None if meeting.ended_s is None else meeting.ended_s - arguments.cutoff_minutes * 60
        )
        sections = extract_sections(
            meeting,
            result.jobs.values(),
            limit_s=arguments.limit_seconds,
            cutoff_s=cutoff,
        )
        lines.extend(sections_table(meeting, sections, level=2))
    sys.stdout.write("\n".join(lines))
    sys.stdout.write("\n")
    if not result.meetings:
        sys.stderr.write(
            "会議の記録が見つかりませんでした。ログのファイルと会議番号を確かめてください。\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
