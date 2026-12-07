"""質問・要約の作成時間と、会議開始時の待ち時間（measure_report.creation）のテスト。

目標は、質問 3 分以内、要約は会議の長さの 4 分の 1 以内、会議開始時の待ち時間 2 分以内
（どれも仮置き）。
作成時間は、順番を待った時間を含めて判定し、報告では待った時間を分けて示す。時刻は、基準の日時
からの秒数。会議は 0 秒に始まり、7,200 秒に終わる。
"""

import pytest
from measure_report import creation, log_reader
from measure_report.creation import RESULT_NG, RESULT_OK, RESULT_UNMEASURED

from measure_log_fakes import MEETING, OTHER_MEETING, LogBuilder

END = 7200.0


def rows_of(builder: LogBuilder) -> list[creation.CreationRow]:
    """合成ログを読み、会議 MEETING の作成ジョブの行を作る。"""
    result = log_reader.read_logs(builder.lines())
    return creation.creation_rows(result.meetings[MEETING], result.jobs.values())


def meeting_log() -> LogBuilder:
    """0 秒に始まり、7,200 秒に終わる会議。"""
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.subtitle(MEETING, sent=20, delay=4.0, first_subtitle_ms=20000)
    builder.meeting_ended(MEETING, END)
    return builder


class TestQuestionTime:
    """質問の作成時間。"""

    @pytest.mark.parametrize(
        ("total", "expected"),
        [(100.0, RESULT_OK), (180.0, RESULT_OK), (180.001, RESULT_NG), (348.0, RESULT_NG)],
    )
    def test_should_compare_the_question_time_with_three_minutes(self, total, expected):
        """
        【テスト対象】creation_rows（質問の作成時間の判定）
        【テスト内容】受け付けから終了まで 100・180・180.001・348 秒の質問を、別々に判定する
        【期待結果】3 分（180 秒）ちょうどまでは届いた。それを超えたら届かない
        """
        builder = meeting_log()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1000 + total)

        (row,) = rows_of(builder)

        assert row.result == expected
        assert (row.kind, row.limit_s) == ("questions", 180.0)
        assert row.total_s == pytest.approx(total)

    def test_should_separate_the_wait_the_startup_and_the_work(self):
        """
        【テスト対象】creation_rows（順番を待った時間の分離）
        【テスト内容】受け付けから終了まで 200 秒、そのうち順番を待った時間が 40 秒、生成ワーカーの
                    起動が 60 秒（モデルの読み込みが 50 秒）の質問
        【期待結果】作成時間 200 秒・待ち 40 秒・待ちを除いた作成 160 秒・起動 60 秒・
                    読み込み 50 秒が
                    別々に取れること。目標は、待った時間を含む 200 秒で判定する（届かない）
        """
        builder = meeting_log()
        builder.job(
            "questions",
            MEETING,
            "q1",
            accepted=1000,
            started=1040,
            finished=1200,
            wait=40,
            startup=60,
            load=50,
        )

        (row,) = rows_of(builder)

        assert (row.total_s, row.wait_s, row.work_s) == (200.0, 40.0, 160.0)
        assert (row.startup_s, row.load_s) == (60.0, 50.0)
        assert row.result == RESULT_NG

    def test_should_split_the_scenes_by_when_the_button_was_pressed(self):
        """
        【テスト対象】creation_rows（質問の場面）
        【テスト内容】会議中の質問、会議のあとで要約の作成中の質問、要約ができたあとの質問を作る。
                    要約は、会議の終了（7,200 秒）に受け付け、7,500 秒に終わる
        【期待結果】場面が、会議中に押した質問・要約の作成中に押した質問・要約ができたあとの質問に
                    なること
        """
        builder = meeting_log()
        builder.job("summary", MEETING, "s1", accepted=7200, started=7201, finished=7500)
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1100)
        builder.job("questions", MEETING, "q2", accepted=7300, started=7510, finished=7600)
        builder.job("questions", MEETING, "q3", accepted=7700, started=7710, finished=7800)

        rows = {row.trace_id: row for row in rows_of(builder)}

        assert rows["q1"].scene == creation.SCENE_QUESTION_IN_MEETING
        assert rows["q2"].scene == creation.SCENE_QUESTION_DURING_SUMMARY
        assert rows["q3"].scene == creation.SCENE_QUESTION_AFTER_SUMMARY

    def test_should_call_a_question_after_the_meeting_without_a_summary_by_its_own_scene(self):
        """
        【テスト対象】creation_rows（要約の無い会議の、会議のあとの質問）
        【テスト内容】会議の終了のあとに、要約の作成の記録が無い質問
        【期待結果】場面が、会議のあとの質問になること
        """
        builder = meeting_log()
        builder.job("questions", MEETING, "q1", accepted=7300, started=7310, finished=7400)

        (row,) = rows_of(builder)

        assert row.scene == creation.SCENE_QUESTION_AFTER_MEETING

    def test_should_not_count_jobs_of_other_meetings(self):
        """
        【テスト対象】creation_rows（ほかの会議のジョブ）
        【テスト内容】別の会議の質問と要約を含むログから、会議 MEETING の行を作る
        【期待結果】会議 MEETING のジョブだけが並ぶこと
        """
        builder = meeting_log()
        builder.job("questions", OTHER_MEETING, "other", accepted=1000, started=1010, finished=1100)
        builder.job("questions", MEETING, "mine", accepted=2000, started=2010, finished=2100)

        assert [row.trace_id for row in rows_of(builder)] == ["mine"]


class TestSummaryTime:
    """要約の作成時間。"""

    @pytest.mark.parametrize(
        ("total", "expected"),
        [(1500.0, RESULT_OK), (1800.0, RESULT_OK), (1800.5, RESULT_NG), (2155.0, RESULT_NG)],
    )
    def test_should_compare_the_summary_time_with_a_quarter_of_the_meeting_length(
        self, total, expected
    ):
        """
        【テスト対象】creation_rows（要約の作成時間の判定）
        【テスト内容】2 時間（7,200 秒）の会議の要約が、会議の終了で受け付けられ、1,500・1,800・
                    1,800.5・2,155 秒で終わる
        【期待結果】目標は 4 分の 1 の 1,800 秒（30 分）。ちょうどまでは届いた。超えたら届かない
        """
        builder = meeting_log()
        builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + total)

        (row,) = rows_of(builder)

        assert (row.kind, row.scene, row.limit_s) == (
            "summary",
            creation.SCENE_SUMMARY_AT_END,
            1800.0,
        )
        assert row.result == expected

    def test_should_use_the_length_of_the_meeting_for_the_summary_target(self):
        """
        【テスト対象】creation_rows（短い会議の要約の目標）
        【テスト内容】長さ 600 秒の会議の要約が、200 秒で終わる
        【期待結果】目標は 4 分の 1 の 150 秒で、200 秒は届かない
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=20, delay=4.0)
        builder.meeting_ended(MEETING, 600)
        builder.job("summary", MEETING, "s1", accepted=600, started=601, finished=800)

        (row,) = rows_of(builder)

        assert (row.limit_s, row.result) == (150.0, RESULT_NG)

    def test_should_tell_the_summary_pressed_by_the_button_from_the_one_at_the_end(self):
        """
        【テスト対象】creation_rows（要約の受け付けの 2 つの時点）と overall_result
        【テスト内容】会議の終了で受け付けた要約（1,000 秒で終了）と、会議のあと 8,000 秒に
                    ボタンで受け付けた要約（2,500 秒かかった）
        【期待結果】場面が別々になる。全体の判定は、会議の終了で受け付けた要約だけで決まり
                    （届いた）、ボタンの要約が目標を超えても、全体は変わらないこと
        """
        builder = meeting_log()
        builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + 1000)
        builder.job("summary", MEETING, "s2", accepted=8200, started=8201, finished=10700)

        rows = rows_of(builder)

        assert [row.scene for row in rows] == [
            creation.SCENE_SUMMARY_AT_END,
            creation.SCENE_SUMMARY_BY_BUTTON,
        ]
        assert [row.result for row in rows] == [RESULT_OK, RESULT_NG]
        assert creation.overall_result(rows, "summary") == RESULT_OK

    def test_should_use_the_button_summary_when_there_is_none_at_the_end(self):
        """
        【テスト対象】overall_result（会議の終了で受け付けた要約が無いとき）
        【テスト内容】ボタンで受け付けた要約だけがある
        【期待結果】その要約で全体の判定を決めること
        """
        builder = meeting_log()
        builder.job("summary", MEETING, "s2", accepted=8200, started=8201, finished=10700)

        assert creation.overall_result(rows_of(builder), "summary") == RESULT_NG


class TestUnfinishedAndFailed:
    """終わりの記録が無い・失敗した作成ジョブ。"""

    def test_should_mark_a_failed_job_as_not_reaching_the_goal(self):
        """
        【テスト対象】creation_rows（失敗した作成ジョブ）
        【テスト内容】失敗で終わった質問の作成（60 秒）
        【期待結果】時間は 3 分以内でも、作れなかったため「目標に届かない」
        """
        builder = meeting_log()
        builder.job(
            "questions", MEETING, "q1", accepted=1000, started=1010, finished=1060, status="failed"
        )

        (row,) = rows_of(builder)

        assert (row.status, row.result) == ("failed", RESULT_NG)

    def test_should_leave_a_job_without_a_finish_record_unmeasured(self):
        """
        【テスト対象】creation_rows（終わりの記録が無い作成ジョブ）
        【テスト内容】受け付けと作り始めの記録だけがある質問の作成
        【期待結果】作成時間が None、判定は「未測定」
        """
        builder = meeting_log()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010)

        (row,) = rows_of(builder)

        assert (row.total_s, row.result) == (None, RESULT_UNMEASURED)

    def test_should_say_unmeasured_when_there_is_no_job(self):
        """
        【テスト対象】overall_result（作成ジョブが 1 件も無い）
        【テスト内容】質問も要約も作らなかった会議
        【期待結果】質問も要約も「未測定」
        """
        rows = rows_of(meeting_log())

        assert creation.overall_result(rows, "questions") == RESULT_UNMEASURED
        assert creation.overall_result(rows, "summary") == RESULT_UNMEASURED

    def test_should_fail_the_overall_result_when_any_question_misses_the_goal(self):
        """
        【テスト対象】overall_result（質問が複数）
        【テスト内容】100 秒の質問と 300 秒の質問
        【期待結果】全体は「目標に届かない」。2 件とも届けば「目標に届いた」
        """
        builder = meeting_log()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1100)
        builder.job("questions", MEETING, "q2", accepted=2000, started=2010, finished=2300)
        both = LogBuilder()
        both.meeting_started(MEETING, 0)
        both.meeting_ended(MEETING, END)
        both.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1100)
        both.job("questions", MEETING, "q2", accepted=2000, started=2010, finished=2100)

        assert creation.overall_result(rows_of(builder), "questions") == RESULT_NG
        assert creation.overall_result(rows_of(both), "questions") == RESULT_OK


class TestStartupWait:
    """会議開始時の待ち時間。"""

    @pytest.mark.parametrize(
        ("first_subtitle_ms", "expected"),
        [(5700, RESULT_OK), (120000, RESULT_OK), (120001, RESULT_NG), (None, RESULT_UNMEASURED)],
    )
    def test_should_compare_the_first_subtitle_time_with_two_minutes(
        self, first_subtitle_ms, expected
    ):
        """
        【テスト対象】judge_startup_wait
        【テスト内容】最初の字幕までの時間が 5.7 秒・120 秒・120.001 秒・記録なしの会議
        【期待結果】2 分（120 秒）ちょうどまでは届いた。超えたら届かない。字幕が無ければ未測定
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        if first_subtitle_ms is not None:
            builder.subtitle(MEETING, sent=10, delay=4.0, first_subtitle_ms=first_subtitle_ms)
        builder.meeting_ended(MEETING, 100)
        meeting = log_reader.read_logs(builder.lines()).meetings[MEETING]

        wait = creation.judge_startup_wait(meeting)

        assert wait.result == expected
        assert wait.limit_s == 120.0
        assert wait.seconds == (None if first_subtitle_ms is None else first_subtitle_ms / 1000)
