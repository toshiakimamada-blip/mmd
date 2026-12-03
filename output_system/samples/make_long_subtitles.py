#!/usr/bin/env python3
"""見本の字幕をくり返して、2 時間分（約 1,500 件）などの長い字幕のファイルを作る。

生成エンジン（要約と質問）の測定には、2 時間の会議の字幕が要る。実際の 2 時間の会議の字幕は
無いため、見本の音声から通訳エンジンが作った字幕（見本の字幕）を、くり返して作る。
内容はくり返しのため、要約の質の判断には使わない。作成時間とメモリを測るための入力。
標準ライブラリだけで動く（`python3 -I` で実行できる）。

使い方:

    python3 -I output_system/samples/make_long_subtitles.py \\
        output_system/samples/nasa-podcast-ep180-excerpt.subtitles.jsonl /tmp/long-1500.jsonl \\
        --lines 1500

- 入力: 字幕の JSON 行（1 行 1 件。`english` が要る）。通訳エンジンの測定
  （measure_interpreter.py）の出力をそのまま渡せる。JSON でない行（集計の表など）は読み飛ばす
- 出力: 入力の字幕を、指定の行数になるまで、順にくり返した JSON 行。1 行ごとに、`english`・
  `japanese`・`repeat`（何周目か。1 から数える）を持つ。入力に `start_seconds` と
  `audio_seconds` があるときは、1 周ごとに位置をずらして持つ（最後の字幕の終わりが、
  会議の長さになる）
- 1 周の長さは、最後の字幕の終わり + 見本の音声をつなぐときの無音（既定 1 秒。
  `make_long_audio.py` と同じ）
- 書き出し先に、ファイルがすでにあるときは、上書きしない（--force で上書きする）
"""

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

# 位置の情報の項目名。入力にあれば、出力で 1 周ごとにずらす。
_START = "start_seconds"
_LENGTH = "audio_seconds"


def read_sample(lines: Iterable[str]) -> list[dict[str, Any]]:
    """字幕の JSON 行から、字幕を読む。`english` が文字列でない行・JSON でない行は読み飛ばす。

    返す字幕は、`english`・`japanese`（無ければ None）と、あれば位置の情報
    （start_seconds・audio_seconds）。
    """
    records: list[dict[str, Any]] = []
    for line in lines:
        try:
            body = json.loads(line)
        except ValueError:
            continue
        if not isinstance(body, dict) or not isinstance(body.get("english"), str):
            continue
        english = body["english"].strip()
        if not english:
            continue
        record: dict[str, Any] = {"english": english, "japanese": body.get("japanese")}
        if isinstance(body.get(_START), int | float) and isinstance(body.get(_LENGTH), int | float):
            record[_START] = float(body[_START])
            record[_LENGTH] = float(body[_LENGTH])
        records.append(record)
    return records


def build_long(
    sample: list[dict[str, Any]], line_count: int, *, gap_seconds: float
) -> list[dict[str, Any]]:
    """見本の字幕を、line_count 行になるまで、順にくり返す。最後の周は、途中で終わってよい。"""
    if not sample:
        raise ValueError("見本の字幕がありません")
    ends = [item[_START] + item[_LENGTH] for item in sample if _START in item]
    cycle_seconds = (max(ends) + gap_seconds) if ends else 0.0
    result: list[dict[str, Any]] = []
    for number in range(line_count):
        cycle, position = divmod(number, len(sample))
        item = dict(sample[position])
        item["repeat"] = cycle + 1
        if _START in item:
            item[_START] = item[_START] + cycle * cycle_seconds
        result.append(item)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("sample", type=Path, help="見本の字幕（JSON 行）")
    parser.add_argument("output", type=Path, help="書き出す字幕（JSON 行）")
    parser.add_argument("--lines", type=int, default=1500, help="字幕の行数（既定 1500）")
    parser.add_argument("--gap", type=float, default=1.0, help="1 周ごとの無音（秒。既定 1）")
    parser.add_argument("--force", action="store_true", help="書き出し先を上書きする")
    arguments = parser.parse_args(argv)

    if arguments.lines < 1:
        sys.stderr.write("--lines は 1 以上にしてください。\n")
        return 1
    if arguments.output.exists() and not arguments.force:
        sys.stderr.write(f"{arguments.output} がすでにあります。上書きは --force を付けます。\n")
        return 1
    sample = read_sample(arguments.sample.read_text(encoding="utf-8").splitlines())
    if not sample:
        sys.stderr.write(f"{arguments.sample} に、字幕（english を持つ JSON 行）がありません。\n")
        return 1
    result = build_long(sample, arguments.lines, gap_seconds=arguments.gap)
    arguments.output.write_text(
        "".join(
            json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n" for item in result
        ),
        encoding="utf-8",
    )
    sys.stdout.write(
        f"{arguments.output}: 見本 {len(sample)} 件を、{arguments.lines} 件になるまでくり返した\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
