"""2 時間連続の動作の判定と、中断の原因の見分け（measure_report.continuity）のテスト。

3 つの条件（字幕が途切れない・字幕の遅れが目標に届く・終了後に要約ができる）と、アプリ側の原因・
利用者の操作による中断の扱いを、合成ログで確かめる。時刻は、基準の日時からの秒数。
"""

import pytest
from measure_report import continuity, delay_judgement, log_reader
from measure_report.continuity import CAUSE_APP, CAUSE_UNKNOWN, CAUSE_USER
from measure_report.delay_judgement import RESULT_NG, RESULT_OK, RESULT_REDO

from measure_log_fakes import MEETING, OTHER_MEETING, LogBuilder

END = 7200.0


def full_meeting(*, summary: bool = True, summary_status: str = "succeeded") -> LogBuilder:
    """2 時間続いた、問題の無い会議。要約は、会議の終了で受け付けて、300 秒で終わる。"""
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.steady_subtitles(MEETING, start=20, stop=7190, every=5, delay=4.0)
    builder.meeting_ended(MEETING, END)
    if summary:
        builder.job(
            "summary",
            MEETING,
            "s1",
            accepted=END,
            started=END + 1,
            finished=END + 300,
            status=summary_status,
        )
    return builder


def judge(builder: LogBuilder, **options) -> continuity.ContinuityJudgement:
    """合成ログを読み、会議 MEETING の 2 時間連続の動作を判定する。"""
    result = log_reader.read_logs(builder.lines())
    meeting = result.meetings[MEETING]
    delay = delay_judgement.judge_delay(meeting, result.jobs.values())
    return continuity.judge_continuity(meeting, result, delay, result.jobs.values(), **options)


def classify(builder: LogBuilder) -> continuity.Interruption | None:
    """合成ログを読み、会議 MEETING の中断の原因を見分ける。"""
    result = log_reader.read_logs(builder.lines())
    return continuity.classify_interruption(result.meetings[MEETING], result)


def interrupted_meeting(end: float = 600.0) -> LogBuilder:
    """通訳ワーカーの字幕を出したあと、中断した会議。"""
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.steady_subtitles(MEETING, start=20, stop=end - 10, every=5, delay=4.0)
    builder.meeting_interrupted(MEETING, end)
    return builder


class TestClassifyInterruption:
    """中断の原因の見分け。"""

    def test_should_return_nothing_for_a_meeting_that_ended(self):
        """
        【テスト対象】classify_interruption（終了で終わった会議）
        【テスト内容】終了の記録がある会議
        【期待結果】None
        """
        assert classify(full_meeting()) is None

    def test_should_blame_the_app_when_the_interpreter_could_not_be_restarted(self):
        """
        【テスト対象】classify_interruption（通訳ワーカーを起動し直せなかった）
        【テスト内容】中断の記録と、エラー SYSTEM_INTERPRETER_UNAVAILABLE がある会議
        【期待結果】原因はアプリ側。説明に、通訳ワーカーを起動し直せなかったことが書かれること
        """
        builder = interrupted_meeting()
        builder.error("SYSTEM_INTERPRETER_UNAVAILABLE", 601, MEETING)

        found = classify(builder)

        assert found is not None and found.cause == CAUSE_APP
        assert "通訳ワーカーを起動し直せなかった" in found.description

    def test_should_blame_the_app_when_the_app_was_shut_down_before_the_interruption(self):
        """
        【テスト対象】classify_interruption（アプリの停止の知らせのあとの中断）
        【テスト内容】会議の中断の直前に、uvicorn の「Shutting down」がある
        【期待結果】原因はアプリ側。説明に、アプリが止まったことが書かれること
        """
        builder = interrupted_meeting()
        builder.runtime("Shutting down", 599)

        found = classify(builder)

        assert found is not None and found.cause == CAUSE_APP
        assert "アプリが止まった" in found.description

    def test_should_ignore_a_shutdown_outside_the_meeting(self):
        """
        【テスト対象】classify_interruption（会議の外の停止の知らせ）
        【テスト内容】会議の開始の前と、中断のあとに「Shutting down」がある
        【期待結果】会議の間の停止ではないので、原因は利用者の操作（画面との接続が切れた）
        """
        builder = interrupted_meeting()
        builder.runtime("Shutting down", -100)
        builder.runtime("Shutting down", 700)

        found = classify(builder)

        assert found is not None and found.cause == CAUSE_USER

    def test_should_blame_the_user_when_the_connection_was_lost(self):
        """
        【テスト対象】classify_interruption（画面との接続が切れた）
        【テスト内容】中断の記録だけがあり、エラーも停止の知らせも無い会議
        【期待結果】原因は利用者の操作。説明に、ブラウザーを閉じたことなどが書かれること
        """
        found = classify(interrupted_meeting())

        assert found is not None and found.cause == CAUSE_USER
        assert "画面との接続が切れて" in found.description

    def test_should_blame_the_user_when_the_audio_never_connected(self):
        """
        【テスト対象】classify_interruption（音声の接続の待ち時間切れ）
        【テスト内容】中断の記録と audio_connect_timeout がある会議
        【期待結果】原因は利用者の操作。説明に、取り込みが始まらないまま待ち時間が過ぎたことが
                    書かれること
        """
        builder = interrupted_meeting()
        builder.processing("audio_connect_timeout", 590, MEETING)

        found = classify(builder)

        assert found is not None and found.cause == CAUSE_USER
        assert "取り込みが始まらないまま" in found.description

    def test_should_blame_the_app_when_the_next_startup_recovered_an_interpreting_meeting(self):
        """
        【テスト対象】classify_interruption（終了も中断の記録も無く、復旧の記録がある）
        【テスト内容】終了の記録が無く、会議の開始のあとの起動時の復旧が、中断にした会議を
                    1 件数えた
        【期待結果】原因はアプリ側（アプリが突然止まった）
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.recovery(900, interrupted=1)

        found = classify(builder)

        assert found is not None and found.cause == CAUSE_APP
        assert "アプリが突然止まりました" in found.description

    @pytest.mark.parametrize(
        ("recovery_at", "interrupted"),
        [(-50, 1), (900, 0)],
        ids=["recovery-before-the-meeting", "recovery-without-an-interrupted-meeting"],
    )
    def test_should_not_decide_by_a_recovery_that_does_not_apply(self, recovery_at, interrupted):
        """
        【テスト対象】classify_interruption（当てはまらない復旧の記録）
        【テスト内容】会議の開始の前の復旧の記録と、中断にした会議が 0 件の復旧の記録を、別々に渡す
        【期待結果】どちらも、原因は判定できない
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.recovery(recovery_at, interrupted=interrupted)

        found = classify(builder)

        assert found is not None and found.cause == CAUSE_UNKNOWN


class TestJudgeContinuity:
    """3 つの条件による判定。"""

    def test_should_reach_the_goal_when_all_three_conditions_are_met(self):
        """
        【テスト対象】judge_continuity（問題の無い 2 時間）
        【テスト内容】2 時間続き、字幕が途切れず、遅れが目標以内で、要約ができた会議
        【期待結果】結果は「目標に届いた」。3 つの条件がすべて「目標に届いた」で、理由が無いこと
        """
        judgement = judge(full_meeting())

        assert judgement.result == RESULT_OK
        assert [c.result for c in judgement.conditions] == [RESULT_OK] * 3
        assert [c.name for c in judgement.conditions] == [
            "字幕が途切れない",
            "字幕の遅れが目標に届く",
            "終了後に要約ができる",
        ]
        assert judgement.reasons == ()

    def test_should_ask_for_a_redo_when_the_meeting_is_shorter_than_two_hours(self):
        """
        【テスト対象】judge_continuity（2 時間に満たない会議）
        【テスト内容】長さ 1 時間の会議（問題は無い）
        【期待結果】結果は「測り直し」。理由に、会議の長さが 2 時間に満たないことが書かれること
                    （条件の結果は、参考として出る）
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=3590, every=5, delay=4.0)
        builder.meeting_ended(MEETING, 3600)
        builder.job("summary", MEETING, "s1", accepted=3600, started=3601, finished=3800)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert "2 時間に満たない" in judgement.reasons[0]
        assert [c.result for c in judgement.conditions] == [RESULT_OK] * 3

    def test_should_accept_a_meeting_of_exactly_two_hours(self):
        """
        【テスト対象】judge_continuity（ちょうど 2 時間の会議）
        【テスト内容】会議の長さがちょうど 7,200 秒
        【期待結果】2 時間に満たないとはみなさず、「目標に届いた」
        """
        assert judge(full_meeting()).result == RESULT_OK

    def test_should_fail_with_broken_subtitles_when_the_app_stopped_the_measurement(self):
        """
        【テスト対象】judge_continuity（アプリ側の原因で中断した測定）
        【テスト内容】通訳ワーカーを起動し直せず、会議が中断した（長さは 2 時間に満たない）
        【期待結果】結果は「目標に届かない」。「字幕が途切れた」と書かれ、
                    条件 1 が「目標に届かない」。
                    会議の長さが 2 時間に満たなくても、測り直しにならない
        """
        builder = interrupted_meeting()
        builder.error("SYSTEM_INTERPRETER_UNAVAILABLE", 601, MEETING)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert "字幕が途切れました" in judgement.reasons[0]
        assert judgement.conditions[0].result == RESULT_NG
        assert judgement.interruption is not None and judgement.interruption.cause == CAUSE_APP

    def test_should_ask_for_a_redo_when_the_user_interrupted_the_measurement(self):
        """
        【テスト対象】judge_continuity（利用者の操作で中断した測定）
        【テスト内容】ブラウザーを閉じて、会議が中断した
        【期待結果】結果は「測り直し」。理由に、利用者の操作による中断のため測り直すことが
                    書かれること。条件 1 は「測り直し」
        """
        judgement = judge(interrupted_meeting())

        assert judgement.result == RESULT_REDO
        assert "利用者の操作による中断のため、測り直します" in judgement.reasons
        assert judgement.conditions[0].result == RESULT_REDO

    def test_should_ask_for_a_redo_when_the_end_of_the_measurement_is_unknown(self):
        """
        【テスト対象】judge_continuity（終了の記録も復旧の記録も無い測定）
        【テスト内容】会議の開始と字幕だけがあるログ
        【期待結果】結果は「測り直し」。原因は判定できないことが理由に書かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert judgement.interruption is not None
        assert judgement.interruption.cause == CAUSE_UNKNOWN

    def test_should_fail_when_the_interpreter_was_restarted(self):
        """
        【テスト対象】judge_continuity（通訳ワーカーの起動し直し）
        【テスト内容】2 時間の会議の途中で、通訳ワーカーを 1 回起動し直した
        【期待結果】結果は「目標に届かない」。条件 1 が「目標に届かない」で、起動し直しが 1 回と
                    書かれること
        """
        builder = full_meeting()
        builder.processing("interpreter_restarting", 3000, MEETING)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert judgement.restart_count == 1
        assert "通訳ワーカーの起動し直しが 1 回" in judgement.conditions[0].detail

    def test_should_fail_when_a_subtitle_failed_to_save(self):
        """
        【テスト対象】judge_continuity（字幕の保存の失敗）
        【テスト内容】字幕の保存の失敗（SUBTITLE_SAVE_FAILED）のエラーログが 2 件ある
        【期待結果】結果は「目標に届かない」。条件 1 に、保存の失敗が 2 件と書かれること
        """
        builder = full_meeting()
        builder.error("SUBTITLE_SAVE_FAILED", 3000, MEETING)
        builder.error("SUBTITLE_SAVE_FAILED", 3005, MEETING)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert "字幕の保存の失敗が 2 件" in judgement.conditions[0].detail

    def test_should_fail_when_no_subtitle_appears_for_longer_than_the_gap_limit(self):
        """
        【テスト対象】judge_continuity（字幕が長く出なかった箇所）
        【テスト内容】3,000 秒から 3,300 秒まで、字幕が 1 件も出ない（基準は 180 秒）
        【期待結果】結果は「目標に届かない」。条件 1 に、基準を超えた箇所と最長の秒数が書かれ、
                    音声が流れていたかを確かめると添えられること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=3000, every=5, delay=4.0)
        builder.steady_subtitles(MEETING, start=3300, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)
        builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + 300)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert len(judgement.gaps) == 1
        assert judgement.longest_gap_s == 300.0
        detail = judgement.conditions[0].detail
        assert "180 秒を超えて出ない箇所が 1 か所" in detail
        assert "最長 300 秒" in detail
        assert "音声が流れていたかを確かめます" in detail

    def test_should_use_the_given_gap_limit(self):
        """
        【テスト対象】judge_continuity（字幕の間隔の基準の指定）
        【テスト内容】300 秒の字幕の間隔がある会議を、基準 400 秒で判定する
        【期待結果】基準以内なので、「目標に届いた」
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=3000, every=5, delay=4.0)
        builder.steady_subtitles(MEETING, start=3300, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)
        builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + 300)

        assert judge(builder, gap_limit_s=400.0).result == RESULT_OK

    def test_should_not_count_the_gap_while_the_audio_capture_was_stopped(self):
        """
        【テスト対象】judge_continuity（取り込みを止めていた間）
        【テスト内容】3,000〜3,300 秒に字幕が出ないが、その間、音声の取り込みを止めていた
                    （3,000 秒に停止、3,290 秒に再開）
        【期待結果】字幕の間隔は 10 秒と数え、基準を超えないので、「目標に届いた」
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=3000, every=5, delay=4.0)
        builder.processing("capture_stopped", 3001, MEETING)
        builder.processing("capture_resumed", 3290, MEETING)
        builder.steady_subtitles(MEETING, start=3300, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)
        builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + 300)

        judgement = judge(builder)

        assert judgement.result == RESULT_OK
        assert judgement.longest_gap_s == 11.0

    def test_should_fail_when_the_delay_condition_fails(self):
        """
        【テスト対象】judge_continuity（条件 2: 字幕の遅れが目標に届かない）
        【テスト内容】区間の外に、遅れ 15 秒の字幕が 1 件ある 2 時間の会議
        【期待結果】結果は「目標に届かない」。条件 2 が「目標に届かない」で、条件 1 と 3 は届いた
        """
        builder = full_meeting()
        builder.subtitle(MEETING, sent=3001, delay=15.0)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert [c.result for c in judgement.conditions] == [RESULT_OK, RESULT_NG, RESULT_OK]

    def test_should_fail_when_the_summary_failed(self):
        """
        【テスト対象】judge_continuity（条件 3: 要約が失敗）
        【テスト内容】会議の終了で受け付けた要約が、失敗で終わった
        【期待結果】結果は「目標に届かない」。条件 3 が「目標に届かない」
        """
        judgement = judge(full_meeting(summary_status="failed"))

        assert judgement.result == RESULT_NG
        assert judgement.conditions[2].result == RESULT_NG

    @pytest.mark.parametrize("finished", [True, False])
    def test_should_ask_for_a_redo_when_the_summary_record_is_missing(self, finished):
        """
        【テスト対象】judge_continuity（要約の記録が無い・終わりの記録が無い）
        【テスト内容】要約の作成の記録が無い会議と、受け付けの記録だけがある会議
        【期待結果】条件 3 が「測り直し」、結果も「測り直し」
                    （測定が終わっていないか、ログが欠けている）
        """
        builder = full_meeting(summary=False)
        if not finished:
            builder.job("summary", MEETING, "s1", accepted=END, started=END + 1)

        judgement = judge(builder)

        assert judgement.conditions[2].result == RESULT_REDO
        assert judgement.result == RESULT_REDO

    def test_should_prefer_a_definite_failure_over_an_undecided_condition(self):
        """
        【テスト対象】judge_continuity（目標に届かない条件と、判定できない条件が同時にある）
        【テスト内容】通訳ワーカーの起動し直しがあり、要約の記録も無い 2 時間の会議
        【期待結果】結果は「目標に届かない」（届かないことは、ほかの条件が決まらなくても確かなため）
        """
        builder = full_meeting(summary=False)
        builder.processing("interpreter_restarting", 3000, MEETING)

        assert judge(builder).result == RESULT_NG

    def test_should_ignore_the_summary_of_another_meeting(self):
        """
        【テスト対象】judge_continuity（ほかの会議の要約）
        【テスト内容】この会議の要約が無く、別の会議の要約の記録だけがある
        【期待結果】条件 3 は、この会議の要約が無いので「測り直し」
        """
        builder = full_meeting(summary=False)
        builder.job("summary", OTHER_MEETING, "s9", accepted=END, started=END + 1, finished=END + 5)

        assert judge(builder).conditions[2].result == RESULT_REDO
