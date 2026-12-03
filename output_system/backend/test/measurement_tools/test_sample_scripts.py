"""見本の音声を作る 2 つの道具（output_system/samples/）のテスト。

- convert_sample.py: 元の音声の一部を、16kHz・モノラル・16 ビットの WAV にする
- make_long_audio.py: 見本をつないで、2 時間分などの長い音声を作る

道具はアプリのパッケージの外にある 1 つずつのファイル。
ここでは、ファイルの場所から読み込んで確かめる。
"""

import importlib.util
import math
import struct
import sys
import wave
from pathlib import Path

import pytest

SAMPLES_DIR = Path(__file__).resolve().parents[3] / "samples"
RATE = 16000


def load_tool(name: str):
    """samples/ の道具のファイルを、モジュールとして読み込む。"""
    spec = importlib.util.spec_from_file_location(name, SAMPLES_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


convert = load_tool("convert_sample")
long_audio = load_tool("make_long_audio")


def write_tone(path: Path, seconds: float, *, rate: int = RATE, channels: int = 1) -> None:
    """440Hz の音を、指定の形式の WAV に書く（声の代わり）。"""
    frames = bytearray()
    for index in range(round(seconds * rate)):
        value = round(0.3 * 32767 * math.sin(2 * math.pi * 440 * index / rate))
        frames += struct.pack("<h", value) * channels
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(bytes(frames))


def wav_format(path: Path) -> tuple[int, int, int, float]:
    """WAV の (チャンネル数, 1 サンプルのバイト数, サンプリング周波数, 長さ（秒）)。"""
    with wave.open(str(path), "rb") as reader:
        return (
            reader.getnchannels(),
            reader.getsampwidth(),
            reader.getframerate(),
            reader.getnframes() / reader.getframerate(),
        )


class TestConvertSample:
    """元の音声から、16kHz・モノラル・16 ビットの WAV を作る。"""

    def test_should_cut_the_requested_range_in_samples(self) -> None:
        """
        【テスト対象】convert_sample.cut
        【テスト内容】10 秒分の PCM から、開始 2 秒・長さ 3 秒を切り出す
        【期待結果】3 秒分（48,000 サンプル = 96,000 バイト）で、先頭が 2 秒の位置のバイトと一致する
        """
        pcm = bytes(range(256)) * (RATE * 2 * 10 // 256 + 1)
        pcm = pcm[: RATE * 2 * 10]
        cut = convert.cut(pcm, 2.0, 3.0)
        assert len(cut) == RATE * 2 * 3
        assert cut[:8] == pcm[RATE * 2 * 2 : RATE * 2 * 2 + 8]

    def test_should_cut_to_the_end_when_no_duration_is_given(self) -> None:
        """
        【テスト対象】convert_sample.cut
        【テスト内容】長さを省略して、開始 4 秒から切り出す
        【期待結果】10 秒の PCM の残り 6 秒分が返る
        """
        pcm = bytes(RATE * 2 * 10)
        assert len(convert.cut(pcm, 4.0, None)) == RATE * 2 * 6

    @pytest.mark.parametrize(("start", "duration"), [(-1.0, 1.0), (0.0, 0.0), (0.0, -2.0)])
    def test_should_reject_a_negative_start_or_a_non_positive_duration(
        self, start: float, duration: float
    ) -> None:
        """
        【テスト対象】convert_sample.cut
        【テスト内容】開始位置が負、または長さが 0 以下
        【期待結果】ValueError
        """
        with pytest.raises(ValueError):
            convert.cut(bytes(RATE * 2), start, duration)

    def test_should_convert_a_48khz_stereo_file_to_16khz_mono_16bit(self, tmp_path: Path) -> None:
        """
        【テスト対象】convert_sample.main（decode → cut → write_wav の全体）
        【テスト内容】48kHz・ステレオの 6 秒の WAV から、開始 1 秒・長さ 2 秒を切り出す
        【期待結果】16kHz・モノラル・16 ビットの WAV で、長さが約 2 秒（前後 0.05 秒以内）。
            終了コード 0
        """
        source = tmp_path / "source.wav"
        output = tmp_path / "out.wav"
        write_tone(source, 6.0, rate=48000, channels=2)
        status = convert.main([str(source), str(output), "--start", "1", "--duration", "2"])
        assert status == 0
        channels, width, rate, seconds = wav_format(output)
        assert (channels, width, rate) == (1, 2, RATE)
        assert seconds == pytest.approx(2.0, abs=0.05)

    def test_should_fail_when_the_start_is_after_the_end_of_the_source(
        self, tmp_path: Path
    ) -> None:
        """
        【テスト対象】convert_sample.main
        【テスト内容】2 秒の音声に、開始 10 秒を指定する
        【期待結果】終了コード 1。出力のファイルを作らない
        """
        source = tmp_path / "source.wav"
        output = tmp_path / "out.wav"
        write_tone(source, 2.0)
        assert convert.main([str(source), str(output), "--start", "10"]) == 1
        assert not output.exists()


class TestMakeLongAudio:
    """見本をつないで、長い音声を作る。"""

    @pytest.mark.parametrize(
        ("sample", "gap", "target", "expected"),
        [
            (362.0, 1.0, 7200.0, 20),  # 20 回で 7,239 秒。19 回では 6,877 秒で届かない
            (10.0, 1.0, 10.0, 1),  # 見本 1 回で足りる
            (10.0, 1.0, 5.0, 1),  # 目標が見本より短くても、最低 1 回
            (10.0, 0.0, 30.0, 3),  # 無音なしで、ちょうど 3 回
            (10.0, 2.0, 32.0, 3),  # 3 回で 34 秒（10 × 3 + 2 × 2）
        ],
    )
    def test_should_count_the_smallest_number_of_repeats_that_reaches_the_target(
        self, sample: float, gap: float, target: float, expected: int
    ) -> None:
        """
        【テスト対象】make_long_audio.repeat_count
        【テスト内容】見本の長さ・無音・目標の秒数から、見本を繰り返す回数を求める
        【期待結果】n 回つないだ長さ（n × 見本 + (n - 1) × 無音）が目標以上になる、最小の n
        """
        count = long_audio.repeat_count(sample, gap, target)
        assert count == expected
        # 1 回で足りない目標では、n 回で目標に届き、n - 1 回では届かない。
        if count > 1:
            assert count * sample + (count - 1) * gap >= target
            assert (count - 1) * sample + (count - 2) * gap < target

    def test_should_reject_a_sample_with_no_length(self) -> None:
        """
        【テスト対象】make_long_audio.repeat_count
        【テスト内容】見本の長さが 0
        【期待結果】ValueError（0 で割らない）
        """
        with pytest.raises(ValueError):
            long_audio.repeat_count(0.0, 1.0, 100.0)

    def test_should_write_the_sample_repeated_with_the_gap_between(self, tmp_path: Path) -> None:
        """
        【テスト対象】make_long_audio.main
        【テスト内容】3 秒の見本を、目標 20 秒・無音 1 秒でつなぐ
        【期待結果】見本 6 回と無音 5 回の 23 秒の WAV（16kHz・モノラル・16 ビット）。
            最初の見本と 2 つ目の見本の間（3〜4 秒）は無音
        """
        sample = tmp_path / "sample.wav"
        output = tmp_path / "long.wav"
        write_tone(sample, 3.0)
        assert long_audio.main([str(sample), str(output), "--seconds", "20", "--gap", "1"]) == 0
        channels, width, rate, seconds = wav_format(output)
        assert (channels, width, rate) == (1, 2, RATE)
        assert seconds == pytest.approx(23.0, abs=0.001)
        with wave.open(str(output), "rb") as reader:
            reader.setpos(3 * RATE)
            gap = reader.readframes(RATE)
            next_sample = reader.readframes(RATE)
        assert gap == bytes(RATE * 2)
        assert next_sample != bytes(RATE * 2)

    def test_should_refuse_to_overwrite_without_force(self, tmp_path: Path) -> None:
        """
        【テスト対象】make_long_audio.main
        【テスト内容】書き出し先がすでにある。--force なし、あり
        【期待結果】なしは終了コード 1 で中身を変えない。ありは上書きする
        """
        sample = tmp_path / "sample.wav"
        output = tmp_path / "long.wav"
        write_tone(sample, 2.0)
        output.write_bytes(b"keep")
        assert long_audio.main([str(sample), str(output), "--seconds", "4"]) == 1
        assert output.read_bytes() == b"keep"
        assert long_audio.main([str(sample), str(output), "--seconds", "4", "--force"]) == 0
        assert wav_format(output)[3] > 3.9

    def test_should_explain_how_to_get_the_sample_when_it_is_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """
        【テスト対象】make_long_audio.main
        【テスト内容】見本の音声がまだ無い（リポジトリには置いていない）
        【期待結果】終了コード 1。標準エラーに、取得と変換の手順の場所（samples/README.md）が出る。
            出力のファイルを作らない
        """
        output = tmp_path / "long.wav"
        assert long_audio.main([str(tmp_path / "missing.wav"), str(output)]) == 1
        assert "README.md" in capsys.readouterr().err
        assert not output.exists()

    @pytest.mark.parametrize(("rate", "channels"), [(48000, 1), (16000, 2)])
    def test_should_reject_a_sample_that_is_not_16khz_mono(
        self, tmp_path: Path, rate: int, channels: int
    ) -> None:
        """
        【テスト対象】make_long_audio.main
        【テスト内容】48kHz のモノラル、16kHz のステレオの見本
        【期待結果】終了コード 1。出力のファイルを作らない（形式が違う音声を、黙ってつながない）
        """
        sample = tmp_path / "sample.wav"
        output = tmp_path / "long.wav"
        write_tone(sample, 1.0, rate=rate, channels=channels)
        assert long_audio.main([str(sample), str(output)]) == 1
        assert not output.exists()
