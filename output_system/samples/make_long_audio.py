#!/usr/bin/env python3
"""見本の音声（16kHz・モノラルの WAV）をつないで、指定の長さの音声を作る。

2 時間の会議を想定した測定（字幕が途切れないこと・遅れが戻ること）で、2 時間分の音声が要る。
2 時間分のファイルは大きい（約 220MB）ため、リポジトリには入れない。この道具で、必要なときに作る。
標準ライブラリだけで動く（`python3 -I` で実行できる）。

使い方:

    python3 -I output_system/samples/make_long_audio.py \\
        output_system/samples/nasa-podcast-ep180-excerpt.wav /tmp/long-7200s.wav --seconds 7200

- 見本を繰り返してつなぎ、指定の秒数に最も近い長さで切り上げる。見本の途中で切らず、見本 1 回分の
  単位で足す（最後の見本まで入れる）。このため、指定より最大で見本 1 回分、長くなる
- 見本の間に、無音（既定 1 秒）を入れる。声が途切れて、発話の区切りができるようにするため
- 書き出した WAV も 16kHz・モノラル・16 ビット
- 書き出し先に、ファイルがすでにあるときは、上書きしない（--force で上書きする）
"""

import argparse
import math
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2
# 1 回に読み書きするバイト数（約 1 秒分）。2 時間分でも、メモリに全体を持たない。
CHUNK_BYTES = SAMPLE_RATE * BYTES_PER_SAMPLE


class SampleFormatError(ValueError):
    """見本の WAV が、16kHz・モノラル・16 ビットではない。"""


def read_sample(path: Path) -> bytes:
    """見本の WAV を読む。形式が違えば SampleFormatError。"""
    with wave.open(str(path), "rb") as reader:
        if (
            reader.getnchannels() != 1
            or reader.getsampwidth() != BYTES_PER_SAMPLE
            or reader.getframerate() != SAMPLE_RATE
        ):
            raise SampleFormatError(
                f"{path} は、16kHz・モノラル・16 ビットではありません"
                f"（{reader.getframerate()}Hz、{reader.getnchannels()} チャンネル、"
                f"{reader.getsampwidth() * 8} ビット）"
            )
        return reader.readframes(reader.getnframes())


def repeat_count(sample_seconds: float, gap_seconds: float, target_seconds: float) -> int:
    """目標の秒数に届くまでに要る、見本の回数（最低 1 回）。

    n 回つないだ長さは、n × 見本 + (n - 1) × 無音。これが目標以上になる最小の n を返す。
    """
    if sample_seconds <= 0:
        raise ValueError("見本の長さが 0 です")
    if target_seconds <= sample_seconds:
        return 1
    return math.ceil((target_seconds + gap_seconds) / (sample_seconds + gap_seconds))


def write_long(output: Path, sample: bytes, count: int, gap_seconds: float) -> float:
    """見本を count 回、無音をはさんでつないで書く。書いた長さ（秒）を返す。"""
    gap = bytes(round(gap_seconds * SAMPLE_RATE) * BYTES_PER_SAMPLE)
    with wave.open(str(output), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(BYTES_PER_SAMPLE)
        writer.setframerate(SAMPLE_RATE)
        for number in range(count):
            if number:
                writer.writeframes(gap)
            for offset in range(0, len(sample), CHUNK_BYTES):
                writer.writeframes(sample[offset : offset + CHUNK_BYTES])
    return (len(sample) * count + len(gap) * (count - 1)) / BYTES_PER_SAMPLE / SAMPLE_RATE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("sample", type=Path, help="見本の WAV（16kHz・モノラル・16 ビット）")
    parser.add_argument("output", type=Path, help="書き出す WAV")
    parser.add_argument("--seconds", type=float, default=7200.0, help="目標の長さ（秒。既定 7200）")
    parser.add_argument("--gap", type=float, default=1.0, help="見本の間の無音（秒。既定 1）")
    parser.add_argument("--force", action="store_true", help="書き出し先を上書きする")
    arguments = parser.parse_args(argv)

    if not arguments.sample.is_file():
        sys.stderr.write(
            f"{arguments.sample} がありません。見本の音声は、リポジトリに置いていません。"
            "samples/README.md の「見本の作り方」の手順で、取得と切り出しをしてください。\n"
        )
        return 1
    if arguments.output.exists() and not arguments.force:
        sys.stderr.write(f"{arguments.output} がすでにあります。上書きは --force を付けます。\n")
        return 1
    try:
        sample = read_sample(arguments.sample)
    except SampleFormatError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sample_seconds = len(sample) / BYTES_PER_SAMPLE / SAMPLE_RATE
    count = repeat_count(sample_seconds, arguments.gap, arguments.seconds)
    seconds = write_long(arguments.output, sample, count, arguments.gap)
    sys.stdout.write(
        f"{arguments.output}: 見本 {sample_seconds:.1f} 秒を {count} 回、{seconds:.1f} 秒\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
