#!/usr/bin/env python3
"""元の音声（MP3 など）の一部を切り出し、16kHz・モノラル・16 ビットの WAV にする。

見本の音声を作るときの変換の手順そのもの。`README.md` に、使った元の音声と引数を書いている。
同じ元の音声と引数から、同じ WAV ができる（SHA-256 が一致する）。

使い方（`output_system/backend/` で実行する。PyAV は、依存グループ `interpreter` に入っている）:

    uv run python ../samples/convert_sample.py SOURCE OUTPUT.wav --start 93.8 --duration 362.2

- SOURCE: 元の音声。PyAV が読める形式（mp3・flac・ogg・wav など）
- OUTPUT.wav: 書き出す WAV。16kHz・モノラル・16 ビットの PCM
- --start: 切り出しの開始位置（元の音声の先頭からの秒数。既定 0）
- --duration: 切り出す長さ（秒）。省略すると、開始位置から最後まで

音量の調整・雑音の除去・圧縮はしない。リサンプルの設定は、アプリの測定の道具
（`backend/test/interpreter_audio.py` の `load_speech`）と同じにしている。
"""

import argparse
import sys
import wave
from pathlib import Path

# アプリの音声の形式（16kHz・モノラル・16 ビット）。通訳ワーカーの入力と同じ。
SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2


def decode(source: Path) -> bytes:
    """元の音声を最後まで読み、16kHz・モノラル・16 ビットの PCM（リトルエンディアン）にする。"""
    import av  # アプリの依存グループ `interpreter` にある。この関数を呼ぶときだけ読み込む。

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    chunks: list[bytes] = []
    with av.open(str(source)) as container:
        for frame in container.decode(audio=0):
            chunks.extend(out.to_ndarray().tobytes() for out in resampler.resample(frame))
        chunks.extend(out.to_ndarray().tobytes() for out in resampler.resample(None))
    return b"".join(chunks)


def cut(pcm: bytes, start: float, duration: float | None) -> bytes:
    """PCM から、開始位置と長さ（秒）で切り出す。長さを省略すると、最後まで。"""
    if start < 0 or (duration is not None and duration <= 0):
        raise ValueError("開始位置は 0 以上、長さは正の数にしてください")
    first = round(start * SAMPLE_RATE) * BYTES_PER_SAMPLE
    if duration is None:
        return pcm[first:]
    return pcm[first : first + round(duration * SAMPLE_RATE) * BYTES_PER_SAMPLE]


def write_wav(path: Path, pcm: bytes) -> None:
    """16kHz・モノラル・16 ビットの WAV として書く。"""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(BYTES_PER_SAMPLE)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(pcm)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--duration", type=float, default=None)
    arguments = parser.parse_args(argv)

    pcm = cut(decode(arguments.source), arguments.start, arguments.duration)
    if not pcm:
        sys.stderr.write("切り出した音声が空です。開始位置が、元の音声より後ろです。\n")
        return 1
    write_wav(arguments.output, pcm)
    seconds = len(pcm) / BYTES_PER_SAMPLE / SAMPLE_RATE
    sys.stdout.write(f"{arguments.output}: {seconds:.1f} 秒、{len(pcm) + 44} バイト\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
