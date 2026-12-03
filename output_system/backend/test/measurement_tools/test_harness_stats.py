"""測定ハーネスの集計と表の組み立て（test/measure/harness_stats.py）のテスト。

harness_stats は、プロセスも時計も使わない、純粋な計算だけのモジュール。
偽のエンジンで動かした結果の確かめは test_harness_run.py にある。
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measure"))

import harness_stats as stats  # noqa: E402


def record(
    index: int = 0,
    *,
    sent: float = 0.0,
    delay: float = 6.0,
    wait: float = 0.0,
    transcribe: float = 2.0,
    translate: float = 0.2,
    audio: float = 3.0,
    english: str = "Hello there.",
    japanese: str | None = "こんにちは。",
) -> stats.SubtitleRecord:
    """字幕 1 件の見本。遅れ（受け取った時刻 - 送った時刻）を指定できる。"""
    return stats.SubtitleRecord(
        index=index,
        start_seconds=sent,
        audio_seconds=audio,
        english=english,
        japanese=japanese,
        wait_seconds=wait,
        transcribe_seconds=transcribe,
        translate_seconds=translate,
        sent_seconds=sent,
        arrived_seconds=sent + delay,
    )


class TestSpread:
    """中央値・95 パーセンタイル・最大の数え方。"""

    def test_should_count_median_p95_and_max_of_ten_values(self) -> None:
        """
        【テスト対象】harness_stats.spread
        【テスト内容】1〜10 の 10 件
        【期待結果】件数 10、中央値 5.5（真ん中 2 つの平均）、95 パーセンタイル 10
            （最近順位法: ceil(0.95 × 10) = 10 番目）、最大 10
        """
        result = stats.spread([float(n) for n in range(10, 0, -1)])
        assert result == stats.Spread(count=10, median=5.5, p95=10.0, maximum=10.0)

    def test_should_use_the_nearest_rank_for_twenty_values(self) -> None:
        """
        【テスト対象】harness_stats.spread
        【テスト内容】1〜20 の 20 件
        【期待結果】95 パーセンタイルは ceil(0.95 × 20) = 19 番目の 19（補間しない）
        """
        result = stats.spread([float(n) for n in range(1, 21)])
        assert result is not None
        assert result.p95 == 19.0
        assert result.median == 10.5

    def test_should_return_the_only_value_for_a_single_value(self) -> None:
        """
        【テスト対象】harness_stats.spread
        【テスト内容】1 件だけ
        【期待結果】中央値・95 パーセンタイル・最大のどれも、その値
        """
        assert stats.spread([3.5]) == stats.Spread(count=1, median=3.5, p95=3.5, maximum=3.5)

    def test_should_return_none_for_no_values(self) -> None:
        """
        【テスト対象】harness_stats.spread
        【テスト内容】値が 1 件も無い
        【期待結果】None（0 件の表を、0 秒の行にしない）
        """
        assert stats.spread([]) is None

    def test_should_not_count_exactly_the_limit_as_over(self) -> None:
        """
        【テスト対象】harness_stats.count_over
        【テスト内容】10.0・10.01・9.99・11 を、上限 10 秒で数える
        【期待結果】10 秒より長い 2 件（ちょうど 10 秒は数えない。集計コマンドと同じ規則）
        """
        assert stats.count_over([10.0, 10.01, 9.99, 11.0], 10.0) == 2


class TestSameNumbersAsTheProcessingLogSummary:
    """処理ログの集計コマンド（tools/summarize_processing_log.py）と、同じ数え方をすること。"""

    def test_should_share_the_target_and_the_percentile_with_the_log_summary(self) -> None:
        """
        【テスト対象】harness_stats の DELAY_TARGET_SECONDS と PERCENTILE
        【テスト内容】処理ログの集計コマンドの目標の秒数（DEFAULT_LIMIT_SECONDS）と百分位（PERCENTILE）
        【期待結果】同じ値を使う（2 つの道具で、目標と 95 パーセンタイルの意味が食い違わない）
        """
        import summarize_processing_log as tool

        assert stats.DELAY_TARGET_SECONDS == tool.DEFAULT_LIMIT_SECONDS
        assert stats.PERCENTILE == tool.PERCENTILE

    def test_should_count_the_same_spread_as_the_log_summary_for_the_same_delays(self) -> None:
        """
        【テスト対象】harness_stats.spread と count_over
        【テスト内容】同じ遅れの並び（20 件。ちょうど 10 秒・10 秒超・偶数件の中央値を含む）を、
            処理ログの集計コマンドの表（字幕を画面へ送った記録の duration_ms）と、
            測定ハーネスの集計の両方に通す
        【期待結果】中央値・95 パーセンタイル・最大・10 秒を超えた件数が、表の文字のとおり一致する
        """
        import summarize_processing_log as tool

        delays = [
            3.25, 4.5, 5.75, 6.0, 6.5, 7.25, 8.0, 8.5, 9.0, 9.75,
            10.0, 10.0, 10.25, 11.5, 12.0, 13.75, 15.5, 18.25, 21.0, 26.75,
        ]  # fmt: skip
        meeting = "c" * 32
        lines = [
            json.dumps(
                {
                    "timestamp": "2026-12-01T05:30:00.000Z",
                    "log_type": "processing",
                    "level": "info",
                    "process_type": "subtitle_sent",
                    "meeting_id": meeting,
                    "duration_ms": seconds * 1000,
                }
            )
            for seconds in delays
        ]
        text = tool.render(tool.read_logs(lines))
        row = next(line for line in text.splitlines() if line.startswith(f"| `{meeting}` |"))
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        result = stats.spread(delays)
        assert result is not None
        assert cells[5:9] == [
            f"{result.median:.2f}",
            f"{result.p95:.2f}",
            f"{result.maximum:.2f}",
            str(stats.count_over(delays, stats.DELAY_TARGET_SECONDS)),
        ]


class TestSubtitleRecord:
    """字幕 1 件の値と、JSON の 1 行への出し入れ。"""

    def test_should_derive_delay_worker_time_and_segment_time(self) -> None:
        """
        【テスト対象】SubtitleRecord の delay_seconds・worker_seconds・segment_seconds
        【テスト内容】遅れ 8 秒、待ち 0.5・文字起こし 2.5・翻訳 0.5 の字幕
        【期待結果】遅れ 8.0、段の合計 3.5、区切りができるまで（遅れ - 段の合計）4.5
        """
        item = record(delay=8.0, wait=0.5, transcribe=2.5, translate=0.5)
        assert item.delay_seconds == pytest.approx(8.0)
        assert item.worker_seconds == pytest.approx(3.5)
        assert item.segment_seconds == pytest.approx(4.5)

    def test_should_not_let_the_segment_time_go_below_zero(self) -> None:
        """
        【テスト対象】SubtitleRecord.segment_seconds
        【テスト内容】段の合計が、遅れより長い（最速で流したときなど、時計の違いで起こる）
        【期待結果】0（負の時間を表に出さない）
        """
        assert record(delay=1.0, transcribe=2.0).segment_seconds == 0.0

    def test_should_round_trip_through_one_json_line(self) -> None:
        """
        【テスト対象】harness_stats.encode_subtitle_line と decode_subtitle_line
        【テスト内容】日本語を含む字幕を、JSON 1 行にして、読み戻す
        【期待結果】1 行（改行を含まない）。日本語は \\u エスケープにしない。読み戻した値が同じ
        """
        original = record(3, sent=12.5, delay=7.25, english="It's a plan.", japanese="計画です。")
        line = stats.encode_subtitle_line(original)
        assert "\n" not in line
        assert "計画です。" in line
        assert stats.decode_subtitle_line(line) == original

    def test_should_keep_a_missing_translation_as_null(self) -> None:
        """
        【テスト対象】harness_stats.encode_subtitle_line と decode_subtitle_line
        【テスト内容】翻訳に失敗した字幕（日本語訳が None）
        【期待結果】JSON の null で書き、読み戻しても None
        """
        line = stats.encode_subtitle_line(record(japanese=None))
        assert json.loads(line)["japanese"] is None
        decoded = stats.decode_subtitle_line(line)
        assert decoded is not None
        assert decoded.japanese is None

    @pytest.mark.parametrize(
        "line",
        ["", "# 集計", "| 段 | 件数 |", "[1, 2]", '{"unrelated": 1}', '{"english": 3}', "{broken"],
    )
    def test_should_skip_lines_that_are_not_subtitles(self, line: str) -> None:
        """
        【テスト対象】harness_stats.decode_subtitle_line
        【テスト内容】空行・表の行・字幕ではない JSON・壊れた JSON
        【期待結果】None（出力に表が混ざっていても、字幕だけを読める）
        """
        assert stats.decode_subtitle_line(line) is None

    def test_should_read_only_the_english_text_from_any_subtitle_file(self) -> None:
        """
        【テスト対象】harness_stats.english_lines
        【テスト内容】測定の出力（字幕の JSON 行・表・空の原文）と、時間を持たない最小の字幕の行
        【期待結果】空でない英語の原文だけを、並んだ順に返す（前後の空白は除く）
        """
        lines = [
            "# 通訳エンジンの測定",
            json.dumps({"english": "  First line. ", "japanese": "一"}),
            json.dumps({"english": "   "}),
            json.dumps({"english": "Second line."}),
            "| 段 | 件数 |",
        ]
        assert stats.english_lines(lines) == ["First line.", "Second line."]


class TestStageRows:
    """段ごとの集計と、配分との比較。"""

    def make_records(self) -> list[stats.SubtitleRecord]:
        return [
            record(0, delay=6.0, wait=0.0, transcribe=2.0, translate=0.2),
            record(1, delay=8.0, wait=0.5, transcribe=3.5, translate=0.4),
            record(2, delay=11.0, wait=1.5, transcribe=3.2, translate=1.2),
        ]

    def test_should_list_each_stage_with_its_allocation(self) -> None:
        """
        【テスト対象】harness_stats.stage_rows
        【テスト内容】3 件の字幕から、段ごとの行を作る
        【期待結果】区切り・待ち・文字起こし・翻訳・保存と通知・遅れの順。
            配分は 5・なし・3・1・0.5・10 秒
        """
        rows = {row.name: row for row in stats.stage_rows(self.make_records())}
        assert list(rows) == [
            "区切りができるまで（算出）",
            "待ち",
            "文字起こし",
            "翻訳",
            "保存と通知",
            "字幕の遅れ",
        ]
        assert [rows[name].allocation for name in rows] == [5.0, None, 3.0, 1.0, 0.5, 10.0]

    def test_should_count_how_many_exceeded_the_allocation(self) -> None:
        """
        【テスト対象】harness_stats.stage_rows
        【テスト内容】文字起こし 2.0・3.5・3.2 秒（配分 3 秒）、翻訳 0.2・0.4・1.2 秒（配分 1 秒）、
            遅れ 6・8・11 秒（目標 10 秒）
        【期待結果】配分を超えた件数は、文字起こし 2、翻訳 1、遅れ 1。待ちは配分が無いので None
        """
        rows = {row.name: row for row in stats.stage_rows(self.make_records())}
        assert rows["文字起こし"].over_count == 2
        assert rows["翻訳"].over_count == 1
        assert rows["字幕の遅れ"].over_count == 1
        assert rows["待ち"].over_count is None

    def test_should_report_median_p95_and_max_per_stage(self) -> None:
        """
        【テスト対象】harness_stats.stage_rows
        【テスト内容】遅れ 6・8・11 秒
        【期待結果】中央値 8、95 パーセンタイル 11（3 件なら ceil(2.85) = 3 番目）、最大 11
        """
        rows = {row.name: row for row in stats.stage_rows(self.make_records())}
        spread = rows["字幕の遅れ"].spread
        assert spread == stats.Spread(count=3, median=8.0, p95=11.0, maximum=11.0)

    def test_should_say_the_save_and_notify_stage_is_not_measured(self) -> None:
        """
        【テスト対象】harness_stats.stage_rows
        【テスト内容】保存と通知の行
        【期待結果】集計の値は無く（アプリサーバーを通さないため）、注記に「含まれない」と書く
        """
        rows = {row.name: row for row in stats.stage_rows(self.make_records())}
        assert rows["保存と通知"].spread is None
        assert "含まれない" in rows["保存と通知"].note

    def test_should_give_an_empty_table_for_no_subtitles(self) -> None:
        """
        【テスト対象】harness_stats.stage_rows
        【テスト内容】字幕が 0 件
        【期待結果】行は並ぶが、どの行も集計の値が無い（0 秒の行を作らない）
        """
        rows = stats.stage_rows([])
        assert all(row.spread is None for row in rows)


class TestMemory:
    """メモリの集計と、配分への収まり。"""

    def samples(self) -> list[stats.MemorySample]:
        return [
            stats.MemorySample(0.0, {"interpreter": 600.0}, {"interpreter": 650.0}, 5000.0),
            stats.MemorySample(
                10.0,
                {"interpreter": 800.0, "generation": 3000.0},
                {"interpreter": 820.0, "generation": 3100.0},
                3100.0,
            ),
            stats.MemorySample(
                20.0,
                {"interpreter": 700.0, "generation": 3500.0},
                {"interpreter": 830.0, "generation": 3600.0},
                2800.0,
            ),
            stats.MemorySample(30.0, {"interpreter": 700.0}, {"interpreter": 830.0}, 3900.0),
        ]

    def test_should_take_the_peak_of_each_process(self) -> None:
        """
        【テスト対象】harness_stats.summarize_memory
        【テスト内容】通訳ワーカーと生成ワーカーの、いまの値と最大値を並べた 4 回分の控え
        【期待結果】各プロセスの最大は、いまの値と最大値の大きいほう（通訳 830、生成 3600）
        """
        peaks = stats.summarize_memory(self.samples())
        assert peaks.interpreter_mb == 830.0
        assert peaks.generation_mb == 3600.0

    def test_should_sum_the_workers_at_the_same_moment(self) -> None:
        """
        【テスト対象】harness_stats.summarize_memory
        【テスト内容】同じ時点の、2 つのワーカーのいまの値の合計
        【期待結果】同時に使った量の最大は、20 秒の時点の 700 + 3500 = 4200。
            各プロセスの最大の合計（830 + 3600 = 4430）は、別に持つ（同時に起きたとは限らない上限）
        """
        peaks = stats.summarize_memory(self.samples())
        assert peaks.workers_simultaneous_mb == 4200.0
        assert peaks.workers_peak_sum_mb == 4430.0

    def test_should_report_the_lowest_available_memory(self) -> None:
        """
        【テスト対象】harness_stats.summarize_memory
        【テスト内容】PC 全体の使えるメモリ（MemAvailable）の控え
        【期待結果】最小値 2800（取れなかった控えは数えない）
        """
        assert stats.summarize_memory(self.samples()).min_available_mb == 2800.0

    def test_should_leave_missing_processes_as_none(self) -> None:
        """
        【テスト対象】harness_stats.summarize_memory
        【テスト内容】生成ワーカーが一度も動かなかった控え
        【期待結果】生成の最大は None。同時の合計は通訳だけの値
        """
        peaks = stats.summarize_memory(self.samples()[:1])
        assert peaks.generation_mb is None
        assert peaks.workers_simultaneous_mb == 600.0

    def test_should_say_the_memory_fits_in_both_allocations(self) -> None:
        """
        【テスト対象】harness_stats.memory_verdicts
        【テスト内容】ワーカー 2 つが 4,600MB、アプリサーバー 55.1MB
        【期待結果】利用時（7.0GB = 7,168MB）に収まる。自動テスト時（7.4GB）にも収まる。
            自動テスト時は、開発用のコンテナ（1.6GB）とテスト用のブラウザー（0.5GB）の配分を足して比べる
        """
        verdicts = {v.scenario: v for v in stats.memory_verdicts(4600.0, 55.1)}
        assert verdicts["利用時"].fits is True
        assert verdicts["利用時"].measured_mb == pytest.approx(4655.1)
        assert verdicts["利用時"].allocation_mb == pytest.approx(7168.0)
        assert verdicts["自動テスト時"].measured_mb == pytest.approx(4600 + 55.1 + 1638.4 + 512)
        assert verdicts["自動テスト時"].fits is True

    def test_should_say_which_allocation_does_not_fit(self) -> None:
        """
        【テスト対象】harness_stats.memory_verdicts
        【テスト内容】ワーカー 2 つが 5,400MB（自動テスト時の合計 7,605.5MB が、
            7.4GB = 7,577.6MB を超える）
        【期待結果】利用時は収まる。自動テスト時は収まらず、超えた量（27.9MB）が負の余裕で出る
        """
        verdicts = {v.scenario: v for v in stats.memory_verdicts(5400.0, 55.1)}
        assert verdicts["利用時"].fits is True
        assert verdicts["自動テスト時"].fits is False
        assert verdicts["自動テスト時"].margin_mb == pytest.approx(-27.9, abs=0.01)

    def test_should_compare_each_worker_with_its_own_allocation(self) -> None:
        """
        【テスト対象】harness_stats.worker_verdicts
        【テスト内容】通訳 830MB、生成 3,800MB
        【期待結果】通訳は利用時 2.0GB・自動テスト時 1.5GB のどちらにも収まる。
            生成は利用時 4.5GB に収まり、自動テスト時 3.5GB（3,584MB）に収まらない
        """
        rows = {(v.worker, v.scenario): v for v in stats.worker_verdicts(830.0, 3800.0)}
        assert rows[("通訳ワーカー", "利用時")].fits is True
        assert rows[("通訳ワーカー", "自動テスト時")].fits is True
        assert rows[("生成ワーカー", "利用時")].fits is True
        assert rows[("生成ワーカー", "自動テスト時")].fits is False


class TestGenerationTargets:
    """要約と質問の作成時間の目標との比較。"""

    def test_should_take_a_quarter_of_the_meeting_length_as_the_summary_target(self) -> None:
        """
        【テスト対象】harness_stats.summary_target_seconds
        【テスト内容】2 時間（7,200 秒）の会議
        【期待結果】1,800 秒（30 分）
        """
        assert stats.summary_target_seconds(7200.0) == 1800.0

    def test_should_judge_the_question_time_including_the_model_load(self) -> None:
        """
        【テスト対象】harness_stats.question_within_target
        【テスト内容】作成 120 秒に、起動（モデルの読み込み）40 秒を足した 160 秒と、190 秒
        【期待結果】160 秒は 3 分（180 秒）以内、190 秒は超える。ちょうど 180 秒は以内
        """
        assert stats.question_within_target(160.0) is True
        assert stats.question_within_target(190.0) is False
        assert stats.question_within_target(180.0) is True

    def test_should_estimate_the_meeting_length_from_the_subtitle_count_when_unknown(self) -> None:
        """
        【テスト対象】harness_stats.meeting_seconds
        【テスト内容】位置の情報が無い字幕 1,500 行と、位置の情報がある字幕
        【期待結果】無いときは 1 行 4.8 秒（既存の測定と同じ見立て）で 7,200 秒。
            あるときは、最後の字幕の終わりの位置
        """
        assert stats.meeting_seconds(line_count=1500, last_end_seconds=None) == 7200.0
        assert stats.meeting_seconds(line_count=1500, last_end_seconds=362.2) == 362.2


class TestDelayTimeline:
    """字幕の遅れの推移と、戻るまでの時間。"""

    def records(self) -> list[stats.SubtitleRecord]:
        # 受け取った時刻（送った時刻 + 遅れ）が 6・14・26・34・46 秒の 5 件。
        return [
            record(0, sent=0.0, delay=6.0),
            record(1, sent=4.0, delay=10.0),
            record(2, sent=10.0, delay=16.0),
            record(3, sent=20.0, delay=14.0),
            record(4, sent=40.0, delay=6.0),
        ]

    def test_should_summarize_the_delays_that_arrived_in_a_period(self) -> None:
        """
        【テスト対象】harness_stats.delay_in_period
        【テスト内容】受け取った時刻が 10〜30 秒の字幕
        【期待結果】14 秒と 26 秒に受け取った 2 件（遅れ 10 秒と 16 秒）。終わりは含まない
        """
        result = stats.delay_in_period(self.records(), 10.0, 30.0)
        assert result == stats.Spread(count=2, median=13.0, p95=16.0, maximum=16.0)
        assert stats.delay_in_period(self.records(), 6.0, 14.0) == stats.Spread(1, 6.0, 6.0, 6.0)

    def test_should_return_none_when_no_subtitle_arrived_in_the_period(self) -> None:
        """
        【テスト対象】harness_stats.delay_in_period
        【テスト内容】字幕が来ていない期間
        【期待結果】None
        """
        assert stats.delay_in_period(self.records(), 100.0, 200.0) is None

    def test_should_find_the_time_until_the_delay_returns_within_the_limit(self) -> None:
        """
        【テスト対象】harness_stats.recovery_seconds
        【テスト内容】24 秒（質問の完了）のあとで、遅れが 10 秒以内の字幕が初めて来るまで
        【期待結果】受け取った時刻が 46 秒（遅れ 6 秒）の字幕まで、22 秒。
            26 秒（遅れ 16）と 34 秒（遅れ 14）は 10 秒を超えているので数えない
        """
        assert stats.recovery_seconds(self.records(), after=24.0) == pytest.approx(22.0)

    def test_should_count_a_delay_of_exactly_the_limit_as_recovered(self) -> None:
        """
        【テスト対象】harness_stats.recovery_seconds
        【テスト内容】遅れがちょうど 10 秒の字幕
        【期待結果】戻ったとみなす（10 秒以内。10 秒を超えた件数の規則と対になる）
        """
        assert stats.recovery_seconds(self.records(), after=0.0) == pytest.approx(6.0)
        assert stats.recovery_seconds([record(0, sent=0.0, delay=10.0)], after=0.0) == 10.0

    def test_should_return_none_when_the_delay_never_returns(self) -> None:
        """
        【テスト対象】harness_stats.recovery_seconds
        【テスト内容】測定の終わりまで、遅れが 10 秒以内の字幕が来ない
        【期待結果】None（戻らなかった）
        """
        slow = [record(0, sent=0.0, delay=30.0), record(1, sent=10.0, delay=40.0)]
        assert stats.recovery_seconds(slow, after=5.0) is None

    def test_should_list_the_maximum_delay_in_each_window(self) -> None:
        """
        【テスト対象】harness_stats.delay_timeline
        【テスト内容】受け取った時刻が 6・14・26・34・46 秒の 5 件を、20 秒ごとに区切る
        【期待結果】0〜20 秒は 2 件で最大 10、20〜40 秒は 2 件で最大 16、40〜60 秒は 1 件で最大 6
        """
        rows = stats.delay_timeline(self.records(), window_seconds=20.0)
        assert [(r.start_seconds, r.count, r.max_delay_seconds) for r in rows] == [
            (0.0, 2, 10.0),
            (20.0, 2, 16.0),
            (40.0, 1, 6.0),
        ]

    def test_should_skip_windows_without_subtitles(self) -> None:
        """
        【テスト対象】harness_stats.delay_timeline
        【テスト内容】受け取った時刻が 6 秒と 46 秒の 2 件だけを、10 秒ごとに区切る
        【期待結果】字幕の無い区間の行は作らない（0 秒の行を作らない）
        """
        rows = stats.delay_timeline(
            [record(0, sent=0.0, delay=6.0), record(1, sent=40.0, delay=6.0)], window_seconds=10.0
        )
        assert [r.start_seconds for r in rows] == [0.0, 40.0]


class TestInterpreterReport:
    """通訳エンジンの測定の結果を、Markdown にする。"""

    def summary(self, *, fast: bool = False) -> stats.InterpreterRunSummary:
        return stats.InterpreterRunSummary(
            audio_path="samples/sample.wav",
            audio_seconds=30.0,
            speed=None if fast else 1.0,
            records=[
                record(0, sent=0.0, delay=6.0),
                record(1, sent=10.0, delay=12.5, transcribe=3.4),
            ],
            backlog_peak_seconds=4.5,
            startup_seconds=3.1,
            load_seconds=2.7,
            elapsed_seconds=35.0,
            memory=stats.MemoryPeaks(
                interpreter_mb=830.0,
                generation_mb=None,
                harness_mb=120.0,
                workers_simultaneous_mb=830.0,
                workers_peak_sum_mb=830.0,
                min_available_mb=4000.0,
            ),
            network_attempts=0,
            settings_text="interpreter_cpu_threads=6",
        )

    def test_should_show_the_counts_the_task_asks_for(self) -> None:
        """
        【テスト対象】harness_stats.render_interpreter_report
        【テスト内容】遅れ 6 秒と 12.5 秒の 2 件（実時間で流した）
        【期待結果】10 秒を超えた件数（1 / 2）、待つ音声の最大（4.5 秒）、ワーカーのメモリの最大
            （830MB）、段の配分の表、保存と通知が含まれない旨、開発環境の値が参考値である旨
        """
        text = stats.render_interpreter_report(self.summary())
        assert "10 秒を超えた字幕: 1 件 / 2 件" in text
        assert "待つ音声の長さの最大: 4.5 秒" in text
        assert "830" in text
        assert "| 文字起こし |" in text
        assert "保存と通知" in text
        assert "含まれない" in text
        assert "参考値" in text
        assert "実時間" in text

    def test_should_not_compare_a_fast_run_with_the_delay_target(self) -> None:
        """
        【テスト対象】harness_stats.render_interpreter_report
        【テスト内容】音声を最速で流した（実時間より速く送った）結果
        【期待結果】モードが「最速」と書かれ、遅れは目標と比べない旨と、処理の速さ（実時間の何倍か）が出る。
            音声 30 秒を 35 秒で処理したので、実時間の約 0.86 倍
        """
        text = stats.render_interpreter_report(self.summary(fast=True))
        assert "最速" in text
        assert "目標と比べません" in text
        assert "0.86" in text
        assert "10 秒を超えた字幕" not in text
