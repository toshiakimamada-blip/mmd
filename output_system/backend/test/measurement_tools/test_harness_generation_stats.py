"""測定ハーネスの、生成エンジンの結果の集計と報告（test/measure/harness_stats.py）のテスト。

要約の作成時間を会議の長さの 4 分の 1 と、質問の作成時間を 3 分（モデルの読み込みを含む）と比べる。
ブロックの大きさ（調整値）を変えた結果を、並べて比べる。
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measure"))

import harness_stats as stats  # noqa: E402


def summary_measurement(
    *,
    total: float = 400.0,
    blocks: tuple[float, ...] = (50.0, 60.0, 70.0),
    merge: float | None = 120.0,
    block_chars: int = 4000,
    meeting: float = 7200.0,
    estimated: bool = True,
) -> stats.SummaryMeasurement:
    """要約 1 回の測定の見本。"""
    return stats.SummaryMeasurement(
        line_count=1500,
        char_count=118310,
        block_chars=block_chars,
        block_count=len(blocks) if blocks else 1,
        total_seconds=total,
        block_seconds=blocks,
        merge_seconds=merge,
        meeting_seconds=meeting,
        meeting_seconds_estimated=estimated,
        overview="全体の概要の文。",
        key_points="話題 A の要点\n話題 B の要点",
        decisions="決定 1",
        action_items="宿題 1",
    )


def question_measurement(
    *, seconds: float = 100.0, startup: float | None = 30.0, scene: str = "会議中の場面"
) -> stats.QuestionMeasurement:
    """質問 1 回の測定の見本。startup が None なら、起動を含まない（読み込み済みのワーカー）。"""
    return stats.QuestionMeasurement(
        scene=scene,
        input_chars=3900,
        seconds=seconds,
        startup_seconds=startup,
        pairs=(("What is the plan?", "計画は何ですか。"), ("Who owns it?", "担当は誰ですか。")),
    )


def run_summary(
    summaries: list[stats.SummaryMeasurement],
    questions: list[stats.QuestionMeasurement],
    *,
    generation_mb: float | None = 3700.0,
) -> stats.GenerationRunSummary:
    return stats.GenerationRunSummary(
        subtitle_source="/tmp/long-1500.jsonl",
        cpu_text="通常の割り当て（4 スレッド、nice 0）",
        startup_seconds=30.0,
        load_seconds=28.0,
        summaries=summaries,
        questions=questions,
        memory=stats.MemoryPeaks(
            interpreter_mb=None,
            generation_mb=generation_mb,
            harness_mb=120.0,
            workers_simultaneous_mb=generation_mb or 0.0,
            workers_peak_sum_mb=generation_mb or 0.0,
            min_available_mb=2500.0,
        ),
        network_attempts=0,
        settings_text="generation_input_max_chars=4000",
    )


class TestSummaryJudgement:
    """要約の作成時間と、会議の長さの 1/4 の比べ方。"""

    def test_should_count_the_startup_in_the_time_compared_with_the_target(self) -> None:
        """
        【テスト対象】harness_stats.summary_judgement
        【テスト内容】2 時間（7,200 秒）の会議の要約が 1,780 秒、起動が 30 秒
        【期待結果】起動を含む時間は 1,810 秒。目標は 1,800 秒（30 分）。10 秒超えたので、超えた。
            会議の長さに対する比は約 0.251
        """
        result = stats.summary_judgement(summary_measurement(total=1780.0, meeting=7200.0), 30.0)
        assert result.seconds_with_startup == pytest.approx(1810.0)
        assert result.target_seconds == pytest.approx(1800.0)
        assert result.within is False
        assert result.ratio_of_meeting == pytest.approx(0.2514, abs=0.0001)

    def test_should_accept_exactly_the_target(self) -> None:
        """
        【テスト対象】harness_stats.summary_judgement
        【テスト内容】起動を含めて、ちょうど 1,800 秒
        【期待結果】目標以内（質問の 3 分の判定と同じく、ちょうどは以内）
        """
        assert stats.summary_judgement(summary_measurement(total=1770.0), 30.0).within is True


class TestBlockTimes:
    """ブロックごとの時間の見せ方。"""

    def test_should_list_all_block_times_when_there_are_few(self) -> None:
        """
        【テスト対象】harness_stats.block_times_text
        【テスト内容】3 ブロック
        【期待結果】3 つとも、小数 1 桁で、並べて出す
        """
        assert stats.block_times_text((50.04, 60.0, 70.26)) == "50.0 / 60.0 / 70.3"

    def test_should_abbreviate_a_long_list_keeping_the_head_and_the_tail(self) -> None:
        """
        【テスト対象】harness_stats.block_times_text
        【テスト内容】31 ブロック（2 時間分）
        【期待結果】先頭 6 つと最後の 3 つを出し、間は「…」。ブロックの数は別の行にある
        """
        text = stats.block_times_text(tuple(float(n) for n in range(1, 32)))
        assert text.startswith("1.0 / 2.0 / 3.0 / 4.0 / 5.0 / 6.0 / … / ")
        assert text.endswith("29.0 / 30.0 / 31.0")

    def test_should_say_nothing_for_a_summary_made_directly(self) -> None:
        """
        【テスト対象】harness_stats.block_times_text
        【テスト内容】ブロックごとの時間が無い（1 ブロックは直接要約する）
        【期待結果】「—」
        """
        assert stats.block_times_text(()) == "—"


class TestGenerationReport:
    """生成エンジンの測定の報告。"""

    def test_should_compare_the_summary_with_a_quarter_of_the_meeting(self) -> None:
        """
        【テスト対象】harness_stats.render_generation_report
        【テスト内容】2 時間（推定）の会議の要約が 1,780 秒、起動 30 秒
        【期待結果】ブロック数・ブロックの大きさ・ブロックごとの中央値・統合の時間・合計・
            目標（1,800 秒）・
            「超えた」が出る。会議の長さが推定であることも書く
        """
        text = stats.render_generation_report(run_summary([summary_measurement(total=1780.0)], []))
        assert "ブロック数: 3" in text
        assert "4000 文字" in text
        assert "統合" in text
        assert "1800" in text
        assert "超えた" in text
        assert "推定" in text

    def test_should_say_within_the_target_when_the_summary_is_fast_enough(self) -> None:
        """
        【テスト対象】harness_stats.render_generation_report
        【テスト内容】要約が 400 秒（会議 7,200 秒の 1/4 = 1,800 秒より短い）
        【期待結果】「以内」と書く。「超えた」とは書かない
        """
        text = stats.render_generation_report(run_summary([summary_measurement()], []))
        assert "目標以内" in text
        assert "超えた" not in text

    def test_should_compare_the_question_with_three_minutes_including_the_startup(self) -> None:
        """
        【テスト対象】harness_stats.render_generation_report
        【テスト内容】作成 100 秒に起動 30 秒を足すと 130 秒の質問と、作成 170 秒に起動 30 秒を
            足すと
            200 秒の質問
        【期待結果】130 秒は 3 分（180 秒）以内、200 秒は超えた。表に起動を含む時間を出す
        """
        fast = stats.render_generation_report(
            run_summary([], [question_measurement(seconds=100.0, startup=30.0)])
        )
        slow = stats.render_generation_report(
            run_summary([], [question_measurement(seconds=170.0, startup=30.0)])
        )
        assert "130.0" in fast
        assert "以内" in fast
        assert "200.0" in slow
        assert "超えた" in slow

    def test_should_not_add_a_startup_to_a_question_made_by_a_running_worker(self) -> None:
        """
        【テスト対象】harness_stats.render_generation_report
        【テスト内容】起動が None の質問（読み込み済みのワーカーで作った）
        【期待結果】起動を含む時間の欄は「—」（起動を足さない）。作成時間だけで 3 分と比べる
        """
        text = stats.render_generation_report(
            run_summary([], [question_measurement(seconds=100.0, startup=None, scene="会議後")])
        )
        row = next(line for line in text.splitlines() if line.startswith("| 会議後 |"))
        assert "100.0" in row
        assert "—" in row

    def test_should_print_the_summary_text_and_the_questions_for_a_quality_check(self) -> None:
        """
        【テスト対象】harness_stats.render_generation_report
        【テスト内容】要約と質問が出た測定
        【期待結果】要約の 4 項目と、質問（英語と日本語）が、読める形で出る
        """
        text = stats.render_generation_report(
            run_summary([summary_measurement()], [question_measurement()])
        )
        for expected in ("全体の概要の文。", "話題 A の要点", "決定 1", "宿題 1"):
            assert expected in text
        assert "What is the plan?" in text
        assert "計画は何ですか。" in text

    def test_should_state_which_memory_allocation_the_generation_worker_exceeds(self) -> None:
        """
        【テスト対象】harness_stats.render_generation_report
        【テスト内容】生成ワーカーの最大が 3,803MB（自動テスト時の配分 3.5GB = 3,584MB を超える）
        【期待結果】利用時（4.5GB = 4,608MB）は「収まる」、自動テスト時は「収まらない」
        """
        text = stats.render_generation_report(run_summary([], [], generation_mb=3803.0))
        use = next(line for line in text.splitlines() if "| 生成ワーカー | 利用時 |" in line)
        test = next(line for line in text.splitlines() if "| 生成ワーカー | 自動テスト時 |" in line)
        assert "収まる" in use
        assert "収まらない" in test


class TestBlockComparison:
    """ブロックの大きさを変えた要約の比べ方。"""

    def test_should_list_each_block_size_with_its_block_count_and_time(self) -> None:
        """
        【テスト対象】harness_stats.render_block_comparison
        【テスト内容】ブロックの大きさ 2,000・4,000・8,000 文字で、要約を作った 3 回分
        【期待結果】大きさの小さい順に 3 行。行ごとに、ブロック数・ブロック 1 つあたりの中央値・
            合計時間・目標との比べ方が並ぶ
        """
        results = [
            summary_measurement(total=500.0, blocks=(40.0,) * 6, block_chars=8000),
            summary_measurement(total=420.0, blocks=(60.0, 60.0, 60.0), block_chars=4000),
            summary_measurement(total=380.0, blocks=(30.0,) * 9, block_chars=2000),
        ]
        lines = stats.render_block_comparison(results, startup_seconds=30.0)
        rows = [line for line in lines if line.startswith("| ") and "文字" in line]
        assert [row.split("|")[1].strip() for row in rows] == [
            "2000 文字",
            "4000 文字",
            "8000 文字",
        ]
        assert "| 9 |" in rows[0]
        assert "30.0" in rows[0]


class TestReadSubtitleFile:
    """字幕のファイルから、英語の原文と、会議の長さを読む。"""

    @staticmethod
    def line(english: str, start: float | None = None, length: float | None = None) -> str:
        body: dict[str, object] = {"english": english, "japanese": None}
        if start is not None:
            body["start_seconds"] = start
            body["audio_seconds"] = length
        return json.dumps(body, ensure_ascii=False)

    def test_should_take_the_end_of_the_last_subtitle_as_the_meeting_length(self) -> None:
        """
        【テスト対象】harness_stats.read_subtitle_file
        【テスト内容】位置の情報がある 3 件（0 秒から 2 秒、10 秒から 3 秒、5 秒から 1 秒）
        【期待結果】原文は並んだ順に 3 件。会議の長さは、字幕の終わりの最大（10 + 3 = 13 秒）
        """
        result = stats.read_subtitle_file(
            [self.line("A.", 0.0, 2.0), self.line("B.", 10.0, 3.0), self.line("C.", 5.0, 1.0)]
        )
        assert result.english == ["A.", "B.", "C."]
        assert result.last_end_seconds == 13.0

    def test_should_leave_the_meeting_length_unknown_when_a_line_has_no_position(self) -> None:
        """
        【テスト対象】harness_stats.read_subtitle_file
        【テスト内容】位置の情報が無い字幕が 1 件でも混ざる
        【期待結果】会議の長さは None（一部の位置だけで、長さを決めない）。原文は読める
        """
        result = stats.read_subtitle_file([self.line("A.", 0.0, 2.0), self.line("B.")])
        assert result.english == ["A.", "B."]
        assert result.last_end_seconds is None

    def test_should_skip_lines_that_are_not_subtitles(self) -> None:
        """
        【テスト対象】harness_stats.read_subtitle_file
        【テスト内容】集計の表の行・空行・字幕ではない JSON が混ざる
        【期待結果】字幕の行だけを読む。字幕が 1 件も無ければ、原文は空で、長さは None
        """
        result = stats.read_subtitle_file(["# 表", "", "| a |", '{"x": 1}'])
        assert result.english == []
        assert result.last_end_seconds is None
