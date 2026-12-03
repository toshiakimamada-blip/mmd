"""2 時間分の字幕を作る道具（output_system/samples/make_long_subtitles.py）のテスト。

見本の字幕（通訳エンジンの測定の出力）をくり返して、約 1,500 件の字幕を作る。
生成エンジンの測定の入力に使う。道具はアプリのパッケージの外にある 1 つのファイルで、
ここでは、ファイルの場所から読み込む。
"""

import importlib.util
import json
import sys
from pathlib import Path

SAMPLES_DIR = Path(__file__).resolve().parents[3] / "samples"


def load_tool(name: str):
    """samples/ の道具のファイルを、モジュールとして読み込む。"""
    spec = importlib.util.spec_from_file_location(name, SAMPLES_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


long_subtitles = load_tool("make_long_subtitles")


def subtitle_line(english: str, japanese: str | None = None, **extra: object) -> str:
    """字幕のファイルの 1 行（JSON）。"""
    return json.dumps({"english": english, "japanese": japanese, **extra}, ensure_ascii=False)


class TestMakeLongSubtitles:
    """見本の字幕を、くり返して、長い字幕を作る。"""

    def test_should_repeat_the_sample_in_order_up_to_the_exact_line_count(self) -> None:
        """
        【テスト対象】make_long_subtitles.build_long
        【テスト内容】3 件の見本を、8 行になるまでくり返す
        【期待結果】A B C A B C A B の順に 8 行ちょうど（見本の途中で切れてもよい）。
            くり返しの番号（repeat）は 1・1・1・2・2・2・3・3
        """
        sample = [{"english": name, "japanese": None} for name in "ABC"]
        result = long_subtitles.build_long(sample, 8, gap_seconds=1.0)
        assert [r["english"] for r in result] == list("ABCABCAB")
        assert [r["repeat"] for r in result] == [1, 1, 1, 2, 2, 2, 3, 3]

    def test_should_shift_the_positions_by_one_cycle_each_repeat(self) -> None:
        """
        【テスト対象】make_long_subtitles.build_long
        【テスト内容】位置の情報がある見本（A は 0 秒から 2 秒、B は 3 秒から 2 秒）を 2 周する
        【期待結果】1 周の長さは、最後の字幕の終わり（5 秒）+ 無音 1 秒 = 6 秒。
            2 周目の A は 6 秒、B は 9 秒から。長さは変えない
        """
        sample = [
            {"english": "A", "japanese": None, "start_seconds": 0.0, "audio_seconds": 2.0},
            {"english": "B", "japanese": None, "start_seconds": 3.0, "audio_seconds": 2.0},
        ]
        result = long_subtitles.build_long(sample, 4, gap_seconds=1.0)
        assert [r["start_seconds"] for r in result] == [0.0, 3.0, 6.0, 9.0]
        assert [r["audio_seconds"] for r in result] == [2.0, 2.0, 2.0, 2.0]

    def test_should_keep_a_missing_translation_and_omit_missing_positions(self) -> None:
        """
        【テスト対象】make_long_subtitles.build_long
        【テスト内容】位置の情報が無く、日本語訳が None の見本
        【期待結果】出力の japanese は None のまま。start_seconds・audio_seconds の項目は作らない
        """
        result = long_subtitles.build_long([{"english": "A", "japanese": None}], 2, gap_seconds=1.0)
        assert result[1]["japanese"] is None
        assert "start_seconds" not in result[1]

    def test_should_write_the_requested_number_of_lines_from_a_mixed_file(
        self, tmp_path: Path
    ) -> None:
        """
        【テスト対象】make_long_subtitles.main
        【テスト内容】測定の出力のように、表の行と空行が混ざった見本のファイルから、5 行を作る
        【期待結果】終了コード 0。出力は JSON の 5 行で、どの行にも英語の原文がある。
            表の行は読み飛ばす
        """
        sample = tmp_path / "sample.jsonl"
        output = tmp_path / "long.jsonl"
        sample.write_text(
            "\n".join(
                [subtitle_line("First."), "", "| 段 | 件数 |", subtitle_line("Second.", "二番目。")]
            )
        )
        assert long_subtitles.main([str(sample), str(output), "--lines", "5"]) == 0
        rows = [json.loads(line) for line in output.read_text().splitlines()]
        assert [r["english"] for r in rows] == ["First.", "Second.", "First.", "Second.", "First."]

    def test_should_refuse_a_sample_without_subtitles_and_a_non_positive_count(
        self, tmp_path: Path
    ) -> None:
        """
        【テスト対象】make_long_subtitles.main
        【テスト内容】字幕が 1 行も無い見本のファイル、行数に 0 を指定
        【期待結果】どちらも終了コード 1。出力のファイルを作らない
        """
        empty = tmp_path / "empty.jsonl"
        empty.write_text("# 表だけ\n")
        output = tmp_path / "long.jsonl"
        assert long_subtitles.main([str(empty), str(output), "--lines", "5"]) == 1
        good = tmp_path / "good.jsonl"
        good.write_text(subtitle_line("First."))
        assert long_subtitles.main([str(good), str(output), "--lines", "0"]) == 1
        assert not output.exists()

    def test_should_refuse_to_overwrite_without_force(self, tmp_path: Path) -> None:
        """
        【テスト対象】make_long_subtitles.main
        【テスト内容】書き出し先がすでにある。--force なし、あり
        【期待結果】なしは終了コード 1 で中身を変えない。ありは上書きする
        """
        sample = tmp_path / "sample.jsonl"
        output = tmp_path / "long.jsonl"
        sample.write_text(subtitle_line("First."))
        output.write_text("keep")
        assert long_subtitles.main([str(sample), str(output), "--lines", "2"]) == 1
        assert output.read_text() == "keep"
        assert long_subtitles.main([str(sample), str(output), "--lines", "2", "--force"]) == 0
        assert len(output.read_text().splitlines()) == 2
