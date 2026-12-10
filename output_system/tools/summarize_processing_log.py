#!/usr/bin/env python3
"""アプリの処理ログから、実際に使う状態の性能測定の報告書（Markdown）を作る。

読むのは、コンテナの標準出力に出たログ（JSON 1 行）。`docker logs` の出力をそのまま渡せる。
JSON でない行（起動の知らせ、部品の警告など）と、使わない種類の JSON の行（接続ログなど）は
読み飛ばす。`docker logs -t` が付ける行頭の日時も読み飛ばす。

使い方（標準ライブラリだけで動く。`output_system/` で実行する）:

    docker logs toshiakimamada-blip-mmd-output-system 2>&1 \\
        | python3 -I tools/summarize_processing_log.py
    python3 -I tools/summarize_processing_log.py app.log
    python3 -I tools/summarize_processing_log.py app.log --meeting 0123456789abcdef0123456789abcdef
    python3 -I tools/summarize_processing_log.py app.log -o report.md

報告書の中身（会議ごと）。結論（要対応か）を先に書き、根拠を後に置く。
- 目標と、実際に使う状態で測った値の対応表と、判定（目標に届いた・届かない・測り直し・未測定）
- 字幕の遅れ: 字幕の遅れの判定から除く区間（質問の作成・ほかの会議の要約・AI モデルの読み込み）の
  規則で判定する。除く区間ごとに、最大の遅れと、10 秒以内へ戻るまでの時間を分けて示す
- 質問・要約の作成時間（順番を待った時間を分けて）、会議開始時の待ち時間、メモリの使用量
- 2 時間連続の動作の判定（3 条件）と、中断の原因（アプリ側か、利用者の操作か）
- 付録: 区間を切らない集計（会議ごとの字幕の遅れの統計・段の所要時間・メモリ）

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
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.append(_TOOLS_DIR)

from measure_report.continuity import DEFAULT_GAP_SECONDS  # noqa: E402
from measure_report.delay_judgement import DEFAULT_CUTOFF_MINUTES  # noqa: E402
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
from measure_report.report import render_report  # noqa: E402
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
        description=(
            "アプリの処理ログから、実際に使う状態の性能測定の報告書（Markdown）を作ります。"
            "字幕の遅れは、除く区間の規則で判定します。"
        ),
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
        help="この会議だけ報告します。何回でも指定できます",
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
        default=DEFAULT_CUTOFF_MINUTES,
        help=(
            f"打ち切りの基準時刻。会議の終了の何分前か（仮置き）。既定は {DEFAULT_CUTOFF_MINUTES:g}"
        ),
    )
    parser.add_argument(
        "--gap-seconds",
        type=float,
        default=DEFAULT_GAP_SECONDS,
        help=(
            "字幕が途切れた疑いの基準（秒。仮置き）。"
            "字幕が 1 件も出ない時間がこれを超えた箇所を数えます。"
            f"既定は {DEFAULT_GAP_SECONDS:g}"
        ),
    )
    parser.add_argument(
        "--output",
        "-o",
        metavar="ファイル",
        help="報告書を、このファイルへ書きます（UTF-8）。省略すると、標準出力へ出します",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """コマンドの入口。終了コードを返す（0: 報告書を出した。1: 会議の記録が無い）。"""
    arguments = build_parser().parse_args(argv)
    wanted = frozenset(arguments.meeting) if arguments.meeting else None
    result = read_logs(_lines(arguments.files), wanted)
    report = render_report(
        result,
        limit_s=arguments.limit_seconds,
        cutoff_minutes=arguments.cutoff_minutes,
        gap_limit_s=arguments.gap_seconds,
        generated_at=time.time(),
    )
    if arguments.output:
        Path(arguments.output).write_text(report, encoding="utf-8")
    else:
        sys.stdout.write(report)
    if not result.meetings:
        sys.stderr.write(
            "会議の記録が見つかりませんでした。ログのファイルと会議番号を確かめてください。\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
