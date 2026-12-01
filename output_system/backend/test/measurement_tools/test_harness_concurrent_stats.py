"""測定ハーネスの、通訳と生成を同時に動かした結果の集計と報告（test/measure/harness_stats.py）のテスト。

会議中に質問を作る場面と、ほかの会議の要約が区切りまで動いている間に会議を始める場面を、
字幕の遅れの推移・質問の作成時間・合計メモリの 3 つで確かめる。
時刻は、音声を送り始めた時点（会議の開始）からの秒数。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measure"))

import harness_stats as stats  # noqa: E402


def record(index: int, sent: float, delay: float) -> stats.SubtitleRecord:
    """字幕 1 件の見本。送った時刻と遅れを指定する（受け取った時刻 = 送った時刻 + 遅れ）。"""
    return stats.SubtitleRecord(
        index=index,
        start_seconds=sent,
        audio_seconds=3.0,
        english="Hello.",
        japanese="こんにちは。",
        wait_seconds=0.0,
        transcribe_seconds=2.0,
        translate_seconds=0.2,
        sent_seconds=sent,
        arrived_seconds=sent + delay,
    )


def memory(*, interpreter: float = 800.0, generation: float = 3700.0) -> stats.MemoryPeaks:
    return stats.MemoryPeaks(
        interpreter_mb=interpreter,
        generation_mb=generation,
        harness_mb=150.0,
        workers_simultaneous_mb=interpreter + generation,
        workers_peak_sum_mb=interpreter + generation,
        min_available_mb=1800.0,
    )


def question_records() -> list[stats.SubtitleRecord]:
    """質問を 60 秒に依頼し、生成ワーカーの準備完了が 90 秒、質問の完了が 200 秒の測定。

    受け取った時刻（送った時刻 + 遅れ）は、依頼の前に 6・16・26・36・46・56 秒（遅れ 6 秒）。
    依頼から完了までの間（60〜200 秒）は、遅れが 12・15・30・40・25・14 秒に伸び、
    完了のあと 250 秒に、遅れ 6 秒（10 秒以内）の字幕が届く。
    """
    items = [record(n, sent=n * 10.0, delay=6.0) for n in range(0, 6)]
    for sent, delay in ((60.0, 12.0), (80.0, 15.0), (100.0, 30.0), (120.0, 40.0)):
        items.append(record(len(items), sent=sent, delay=delay))
    items.append(record(len(items), sent=150.0, delay=25.0))  # 175 秒に受け取る
    items.append(record(len(items), sent=180.0, delay=14.0))  # 194 秒に受け取る
    items.append(record(len(items), sent=244.0, delay=6.0))  # 250 秒に受け取る
    return items


def question_summary(**overrides: object) -> stats.ConcurrentRunSummary:
    base: dict[str, object] = {
        "scenario": "question",
        "audio_path": "samples/sample.wav",
        "audio_seconds": 362.2,
        "records": question_records(),
        "question": stats.QuestionTimeline(
            requested_at=60.0, ready_at=90.0, finished_at=200.0, stopped_at=202.0
        ),
        "summary_interrupted_at": None,
        "summary_warmup_seconds": None,
        "memory": memory(),
        "settings_text": "interpreter_cpu_threads=6",
        "generation_threads": 4,
        "generation_nice": 10,
        "app_server_mb": 55.1,
    }
    base.update(overrides)
    return stats.ConcurrentRunSummary(**base)  # type: ignore[arg-type]


class TestQuestionTimeline:
    """質問の作成時間の内訳。"""

    def test_should_split_the_time_into_startup_and_generation(self) -> None:
        """
        【テスト対象】QuestionTimeline の startup_seconds・generation_seconds・total_seconds
        【テスト内容】依頼 60 秒、準備完了 90 秒、完了 200 秒
        【期待結果】起動（モデルの読み込み）30 秒、生成 110 秒、合計 140 秒
            （目標 180 秒に、起動を含める）
        """
        timeline = stats.QuestionTimeline(60.0, 90.0, 200.0, 202.0)
        assert timeline.startup_seconds == pytest.approx(30.0)
        assert timeline.generation_seconds == pytest.approx(110.0)
        assert timeline.total_seconds == pytest.approx(140.0)


class TestConcurrentReportForQuestion:
    """会議中に質問を作る場面の報告。"""

    def test_should_report_the_question_time_against_three_minutes(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】質問が起動 30 秒 + 生成 110 秒 = 140 秒
        【期待結果】起動・生成・合計の秒数と、目標 180 秒、「以内」が出る
        """
        text = stats.render_concurrent_report(question_summary())
        assert "30.0" in text
        assert "110.0" in text
        assert "140.0" in text
        assert "180" in text
        assert "目標以内" in text

    def test_should_say_when_the_question_took_longer_than_three_minutes(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】質問が 190 秒かかった（起動を含む）
        【期待結果】「超えた」と書く
        """
        slow = stats.QuestionTimeline(60.0, 90.0, 250.0, 252.0)
        text = stats.render_concurrent_report(question_summary(question=slow))
        assert "超えた" in text

    def test_should_split_the_delay_into_before_during_and_after_the_question(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】依頼の前（0〜60 秒）・依頼から完了まで（60〜200 秒）・完了のあと（200 秒〜）
        【期待結果】3 つの期間の行がある。依頼から完了までの最大の遅れは 40 秒
            （受け取った時刻 160 秒の字幕）
        """
        text = stats.render_concurrent_report(question_summary())
        assert "| 質問の依頼の前 |" in text
        assert "| 依頼から完了まで |" in text
        assert "| 完了のあと |" in text
        during = next(line for line in text.splitlines() if line.startswith("| 依頼から完了まで |"))
        assert "40.00" in during

    def test_should_count_the_subtitles_over_ten_seconds_during_the_question(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】依頼から完了までに、遅れが 10 秒を超えた字幕が 6 件
            （12・15・30・40・25・14 秒）
        【期待結果】「10 秒を超えた字幕: 6 件」が、期間の行に出る
        """
        text = stats.render_concurrent_report(question_summary())
        during = next(line for line in text.splitlines() if line.startswith("| 依頼から完了まで |"))
        assert during.split("|")[-2].strip() == "6"

    def test_should_report_how_long_the_delay_took_to_return_after_the_question(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】質問の完了（200 秒）のあと、遅れが 10 秒以内の字幕が 250 秒に届く
        【期待結果】完了から 50.0 秒で戻ったと書く
        """
        text = stats.render_concurrent_report(question_summary())
        assert "完了から、遅れが 10 秒以内の字幕が届くまで: 50.0 秒" in text

    def test_should_say_the_delay_did_not_return_when_no_subtitle_came_back(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】完了のあと、遅れが 10 秒以内の字幕が 1 件も無い
        【期待結果】「戻らなかった」と書く（測定の終わりまで）
        """
        slow = [r for r in question_records() if r.arrived_seconds < 250.0]
        text = stats.render_concurrent_report(question_summary(records=slow))
        assert "戻らなかった" in text

    def test_should_list_the_delay_every_ten_seconds_with_the_events(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report の、字幕の遅れの推移
        【テスト内容】10 秒ごとの区間に、最大の遅れと、出来事（質問の依頼・準備完了・完了）を並べる
        【期待結果】60 秒の区間に「質問の依頼」、90 秒の区間に「生成ワーカーの準備完了」、
            200 秒の区間に「質問の完了」が書かれる
        """
        text = stats.render_concurrent_report(question_summary())
        rows = {
            line.split("|")[1].strip(): line
            for line in text.splitlines()
            if line.startswith("| ") and "〜" in line.split("|")[1]
        }
        assert "質問の依頼" in rows["60〜70"]
        assert "生成ワーカーの準備完了" in rows["90〜100"]
        assert "質問の完了" in rows["200〜210"]

    def test_should_compare_the_total_memory_with_both_allocations(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】ワーカー 2 つが 4,500MB（通訳 800 + 生成 3,700）。アプリサーバーは 55.1MB
        【期待結果】利用時（7.0GB）と自動テスト時（7.4GB）の合計の表があり、どちらも「収まる」。
            合計は、ワーカー + アプリサーバー（+ 自動テスト時は、開発用コンテナとブラウザーの配分）
        """
        text = stats.render_concurrent_report(question_summary())
        use = next(line for line in text.splitlines() if line.startswith("| 利用時 |"))
        test = next(line for line in text.splitlines() if line.startswith("| 自動テスト時 |"))
        assert "7,168" in use
        assert "4,555.1" in use
        assert "収まる" in use
        assert "収まる" in test

    def test_should_state_plainly_when_the_memory_does_not_fit(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】生成ワーカーが 5,000MB、通訳ワーカーが 2,000MB
            （合計 7,000MB。利用時の 7,168MB は
            アプリサーバー 55.1MB を足しても収まるが、自動テスト時は収まらない）
        【期待結果】自動テスト時の行に「収まらない」と、超えた量が出る
        """
        text = stats.render_concurrent_report(
            question_summary(memory=memory(interpreter=2000.0, generation=5000.0))
        )
        test = next(line for line in text.splitlines() if line.startswith("| 自動テスト時 |"))
        assert "収まらない" in test
        assert "-" in test.split("|")[-3]  # 余裕の欄が負（超えた量）

    def test_should_note_that_the_dev_environment_values_are_reference_values(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】報告の注意
        【期待結果】開発環境の値が参考値であること、会議開始時の待ち時間は含まれないことを書く
        """
        text = stats.render_concurrent_report(question_summary())
        assert "参考値" in text
        assert "会議開始時の待ち時間" in text


class TestStartOfMeeting:
    """会議の開始から、音声を送り始めるまでと、最初の字幕まで。"""

    def test_should_report_the_startup_and_the_first_subtitle_time(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】最初の字幕の先頭の音声を、会議の開始から 40.4 秒後に送り（その音声の位置は
            1.0 秒）、93.8 秒後に字幕を受け取った
        【期待結果】通訳ワーカーの起動（音声を送り始めるまで）は 39.4 秒、最初の字幕を受け取るまでは
            93.8 秒と書く。要約が動いている間に会議を始めると、起動が長くなることを読める
        """
        first = stats.SubtitleRecord(
            index=0,
            start_seconds=1.0,
            audio_seconds=3.0,
            english="Hello.",
            japanese="こんにちは。",
            wait_seconds=0.0,
            transcribe_seconds=2.0,
            translate_seconds=0.2,
            sent_seconds=40.4,
            arrived_seconds=93.8,
        )
        text = stats.render_concurrent_report(question_summary(records=[first]))
        assert "音声を送り始めるまで: 39.4 秒" in text
        assert "最初の字幕を受け取るまで: 93.8 秒" in text

    def test_should_not_print_them_without_subtitles(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】字幕が 1 件も無い
        【期待結果】起動と最初の字幕の行を出さない（値が無い行を作らない）
        """
        text = stats.render_concurrent_report(question_summary(records=[]))
        assert "最初の字幕を受け取るまで" not in text


class TestConcurrentReportForOtherSummary:
    """ほかの会議の要約が、区切りまで動いている間に会議を始める場面の報告。"""

    def summary(self, interrupted_at: float | None = 45.0) -> stats.ConcurrentRunSummary:
        records = [
            record(n, sent=n * 10.0, delay=delay)
            for n, delay in enumerate((20.0, 35.0, 40.0, 25.0, 12.0, 8.0, 6.0))
        ]
        return question_summary(
            scenario="other_summary",
            question=None,
            records=records,
            summary_interrupted_at=interrupted_at,
            summary_warmup_seconds=20.0,
        )

    def test_should_report_the_time_until_the_summary_stops_at_a_block_boundary(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】会議の開始から 45 秒で、要約が区切りで止まった
        【期待結果】「会議の開始から、要約が区切りで止まるまで: 45.0 秒」と、要約が会議の開始の
            20 秒前から動いていたことを書く
        """
        text = stats.render_concurrent_report(self.summary())
        assert "会議の開始から、要約が区切りで止まるまで: 45.0 秒" in text
        assert "20.0 秒前" in text

    def test_should_report_the_time_for_the_delay_to_return_after_the_summary_stopped(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】要約が 45 秒に止まる。そのあと、遅れが 10 秒以内の字幕を受け取るのは、
            送った時刻 50 秒 + 遅れ 8 秒 = 58 秒
        【期待結果】要約が止まってから 13.0 秒で戻った、と書く
        """
        text = stats.render_concurrent_report(self.summary())
        assert "要約が止まってから、遅れが 10 秒以内の字幕が届くまで: 13.0 秒" in text

    def test_should_say_the_summary_did_not_stop_when_it_never_returned_the_interruption(
        self,
    ) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】測定の終わりまで、要約が止まらなかった
        【期待結果】「止まらなかった」と書く
        """
        text = stats.render_concurrent_report(self.summary(interrupted_at=None))
        assert "止まらなかった" in text

    def test_should_not_print_a_question_section_without_a_question(self) -> None:
        """
        【テスト対象】harness_stats.render_concurrent_report
        【テスト内容】質問を作らない場面
        【期待結果】質問の作成時間の節を出さない
        """
        assert "質問の作成時間" not in stats.render_concurrent_report(self.summary())


class TestAllocationComparison:
    """割り当て（スレッド数・nice 値）を変えた結果の比べ方。"""

    def test_should_line_up_one_row_per_allocation(self) -> None:
        """
        【テスト対象】harness_stats.render_allocation_comparison
        【テスト内容】生成ワーカーが 2 スレッドと 4 スレッドの 2 回の結果
        【期待結果】スレッド数ごとに 1 行。質問の作成時間（合計）・依頼から完了までの最大の遅れ・
            10 秒を超えた件数・戻るまでの時間・ワーカーのメモリの合計が並ぶ
        """
        lines = stats.render_allocation_comparison(
            [question_summary(generation_threads=2), question_summary(generation_threads=4)]
        )
        rows = [line for line in lines if line.startswith("| ") and "スレッド" in line]
        assert len(rows) == 2
        assert rows[0].startswith("| 2 スレッド")
        assert "140.0" in rows[0]
        assert "40.00" in rows[0]
        assert "50.0" in rows[0]
