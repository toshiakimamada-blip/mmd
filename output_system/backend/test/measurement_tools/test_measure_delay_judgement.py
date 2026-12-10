"""字幕の遅れの判定（measure_report.delay_judgement）のテスト。

規則の正本は、基本設計書の非機能要件設計書「字幕の遅れの判定から除く区間」。表の各行と各例外
（質問の区間が戻った・戻らなかった・基準時刻より後・区間の重なり・2 時間超過・中断）を、合成ログで
確かめる。時刻は、基準の日時からの秒数。会議は 0 秒に始まり、7,200 秒に終わる。打ち切りの基準時刻は
6,600 秒。
"""

from measure_report import delay_judgement, log_reader, sections
from measure_report.delay_judgement import RESULT_NG, RESULT_OK, RESULT_REDO

from measure_log_fakes import MEETING, OTHER_MEETING, LogBuilder, epoch

END = 7200.0


def judge(builder: LogBuilder, **options):
    """合成ログを読み、会議 MEETING の字幕の遅れを判定する。"""
    result = log_reader.read_logs(builder.lines())
    return delay_judgement.judge_delay(result.meetings[MEETING], result.jobs.values(), **options)


def steady_meeting(
    *,
    end: float = END,
    delay: float = 4.0,
    first: float = 20.0,
    every: float = 5.0,
    stop: float | None = None,
) -> LogBuilder:
    """0 秒に始まり、end 秒に終わる会議。

    first 秒から stop 秒（省くと、会議の終了の 10 秒前）まで、every 秒ごとに、
    遅れ delay 秒の字幕を送る。
    """
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.steady_subtitles(
        MEETING, start=first, stop=end - 10 if stop is None else stop, every=every, delay=delay
    )
    builder.meeting_ended(MEETING, end)
    return builder


def outcome_of(judgement, kind: str):
    """判定の結果から、種類を含む区間の結果を 1 つ取り出す。"""
    matched = [o for o in judgement.outcomes if kind in o.section.kinds]
    assert len(matched) == 1, f"{kind} を含む区間が {len(matched)} 個あります"
    return matched[0]


class TestReached:
    """目標に届いた。"""

    def test_should_reach_the_goal_when_every_subtitle_is_within_the_limit(self):
        """
        【テスト対象】judge_delay（すべての字幕が目標以内）
        【テスト内容】遅れ 4 秒の字幕が、7,200 秒の会議の間、5 秒ごとに出る
        【期待結果】結果は「目標に届いた」。理由が無く、判定の対象の字幕の最大は 4 秒であること
                    （AI モデルの読み込みによる区間の中の最初の字幕 1 件だけが、区間の内）
        """
        judgement = judge(steady_meeting())

        assert judgement.result == RESULT_OK
        assert judgement.reasons == ()
        assert judgement.judged_max_s == 4.0
        assert judgement.over_limit == ()

    def test_should_count_a_delay_of_exactly_the_limit_as_within_the_limit(self):
        """
        【テスト対象】judge_delay（ちょうど 10 秒の遅れ）
        【テスト内容】遅れ 10.0 秒の字幕と、10.001 秒の字幕を、別々の会議で判定する
        【期待結果】10.0 秒は「目標に届いた」、10.001 秒は「目標に届かない」
        """
        exact = steady_meeting(delay=10.0)
        slightly_over = steady_meeting(delay=4.0)
        slightly_over.subtitle(MEETING, sent=3000, delay=10.001)

        assert judge(exact).result == RESULT_OK
        assert judge(slightly_over).result == RESULT_NG

    def test_should_use_the_given_limit(self):
        """
        【テスト対象】judge_delay（目標の秒数の指定）
        【テスト内容】遅れ 6 秒の字幕の会議を、目標 5 秒と 8 秒で判定する
        【期待結果】目標 5 秒は「目標に届かない」、8 秒は「目標に届いた」
        """
        builder = steady_meeting(delay=6.0)

        assert judge(builder, limit_s=5.0).result == RESULT_NG
        assert judge(builder, limit_s=8.0).result == RESULT_OK


class TestOutsideSections:
    """区間の外の字幕の判定。"""

    def test_should_fail_when_a_subtitle_outside_the_sections_is_late(self):
        """
        【テスト対象】judge_delay（区間の外の遅れた字幕）
        【テスト内容】質問の作成の区間と関係ない 3,000 秒に、遅れ 12 秒の字幕を 1 件足す
        【期待結果】「目標に届かない」。理由に、10 秒を超えた字幕が 1 件、
                    最大 12.00 秒と書かれること
        """
        builder = steady_meeting()
        builder.subtitle(MEETING, sent=3001, delay=12.0)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert len(judgement.over_limit) == 1
        assert "遅れが 10 秒を超えた字幕が 1 件" in judgement.reasons[0]
        assert "最大 12.00 秒" in judgement.reasons[0]

    def test_should_decide_inside_or_outside_by_the_moment_the_subtitle_was_sent(self):
        """
        【テスト対象】judge_delay（区間の内外を、画面へ送った日時で決める）
        【テスト内容】質問の作成の区間は、1,000 秒から、遅れが目標以内の字幕を初めて送った
                    1,310 秒まで。1,310 秒に、遅れ 30 秒の字幕を送る（先頭の音声は、区間の前の
                    1,280 秒に届いた）。その 1 ミリ秒後にも、遅れ 30 秒の字幕を送る
        【期待結果】1,310 秒の字幕は、区間の終わりと同じ日時なので区間の内（除く）。
                    1 ミリ秒後の字幕は区間の外（判定の対象）で、10 秒を超えた字幕として
                    数えられること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=995, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        builder.subtitle(MEETING, sent=1100, delay=50.0)
        builder.subtitle(MEETING, sent=1310, delay=6.0)
        builder.subtitle(MEETING, sent=1310, delay=30.0, received=1280)
        builder.subtitle(MEETING, sent=1310.001, delay=30.0)
        builder.steady_subtitles(MEETING, start=1400, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        assert [item.sent_s for item in judgement.over_limit] == [epoch(1310.001)]
        assert judgement.result == RESULT_NG

    def test_should_exclude_late_subtitles_inside_a_returned_question_section(self):
        """
        【テスト対象】judge_delay（質問の作成による区間の内の遅れ・戻った）
        【テスト内容】1,000 秒に質問の作成を受け付け、1,300 秒に終わる。区間の中の字幕の遅れは
                    最大 126 秒。1,340 秒の字幕から、遅れが 4 秒に戻る
        【期待結果】「目標に届いた」。質問の区間は「戻った」で、最大の遅れ 126 秒、戻るまでの時間は
                    原因が終わった 1,300 秒から区間の終わりまでの時間、区間の内の字幕が除かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=20, delay=4.0)
        builder.steady_subtitles(MEETING, start=25, stop=995, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        for sent, delay in ((1100, 126), (1250, 80), (1310, 30), (1330, 12), (1340, 4)):
            builder.subtitle(MEETING, sent=sent, delay=delay)
        builder.steady_subtitles(MEETING, start=1345, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        question = outcome_of(judgement, sections.KIND_QUESTION)
        assert judgement.result == RESULT_OK
        assert question.status == "戻った"
        assert question.max_delay_s == 126.0
        assert question.return_seconds == 40.0  # 1,340 秒 - 1,300 秒
        assert judgement.in_section_count >= 5


class TestNotReturned:
    """会議の終了までに戻らなかった区間。"""

    def test_should_fail_when_a_question_section_does_not_return_before_the_cutoff(self):
        """
        【テスト対象】judge_delay（基準時刻より前に受け付けた質問の区間が戻らない）
        【テスト内容】1,000 秒に質問の作成を受け付け、1,300 秒に終わる。そのあと会議の終了まで、
                    すべての字幕の遅れが 30 秒
        【期待結果】「目標に届かない」。区間は「戻らなかった」。区間の中の字幕は除かれるので、
                    10 秒を超えた字幕の理由ではなく、戻らなかったことが理由になること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=995, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        builder.steady_subtitles(MEETING, start=1000, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        question = outcome_of(judgement, sections.KIND_QUESTION)
        assert judgement.result == RESULT_NG
        assert question.status == "戻らなかった"
        assert question.return_seconds is None
        assert question.max_delay_s == 30.0
        assert len(judgement.reasons) == 1
        assert "質問の作成の区間" in judgement.reasons[0]
        assert "戻りませんでした" in judgement.reasons[0]

    def test_should_keep_a_question_accepted_after_the_cutoff_excluded_until_the_end(self):
        """
        【テスト対象】judge_delay（基準時刻より後に受け付けた質問の区間が戻らない）
        【テスト内容】基準時刻（6,600 秒）の後の 6,700 秒に質問の作成を受け付け、6,900 秒に終わる。
                    会議の終了までの字幕の遅れは、すべて 30 秒
        【期待結果】「目標に届いた」。区間は「会議の終了で打ち切り」で、作成ジョブの終了
                    （6,900 秒）から会議の終了（7,200 秒）までの 300 秒が示されること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=6695, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=6700, started=6710, finished=6900)
        builder.steady_subtitles(MEETING, start=6700, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        question = outcome_of(judgement, sections.KIND_QUESTION)
        assert judgement.result == RESULT_OK
        assert question.status == "会議の終了で打ち切り"
        assert question.cut_seconds == 300.0
        assert question.max_delay_s == 30.0

    def test_should_require_the_return_when_the_cutoff_question_overlaps_another_section(self):
        """
        【テスト対象】judge_delay（区間の重なりと、打ち切りの基準時刻）
        【テスト内容】基準時刻の前の 6,500 秒に受け付けた質問（6,800 秒に終了）と、基準時刻の後の
                    6,700 秒に受け付けた質問（6,900 秒に終了）が重なり、会議の終了までに戻らない
        【期待結果】2 つが 1 つの区間にまとまり、戻らなければ目標に届かない区間が含まれるため、
                    「目標に届かない」。ほかの区間と重なったことで、戻らなかった遅れを
                    判定から外さない
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=6495, every=5, delay=4.0)
        builder.job("questions", MEETING, "early", accepted=6500, started=6510, finished=6800)
        builder.job("questions", OTHER_MEETING, "late", accepted=6700, started=6710, finished=6900)
        builder.steady_subtitles(MEETING, start=6500, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        merged = outcome_of(judgement, sections.KIND_QUESTION)
        assert len(judgement.outcomes) == 2  # 質問の 2 つが 1 つにまとまる + モデルの読み込み
        assert merged.section.must_return is True
        assert merged.status == "戻らなかった"
        assert judgement.result == RESULT_NG

    def test_should_fail_when_the_other_meeting_summary_section_does_not_return(self):
        """
        【テスト対象】judge_delay（ほかの会議の要約による区間が戻らない）
        【テスト内容】会議の開始の時点で作成中だった、ほかの会議の要約が、60 秒に後回しになる。
                    そのあとの字幕の遅れが、会議の終了まで 30 秒
        【期待結果】「目標に届かない」。区間は「戻らなかった」で、判定から除かれないこと
                    （AI モデルの読み込みによる区間と重なってまとまる）
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.job(
            "summary",
            OTHER_MEETING,
            "s1",
            accepted=-400,
            started=-300,
            stops=[("job_postponed", 60, None)],
        )
        builder.steady_subtitles(MEETING, start=20, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert any("会議の終了までに戻りませんでした" in reason for reason in judgement.reasons)
        assert any(
            sections.KIND_OTHER_SUMMARY in outcome.section.kinds
            and outcome.status == "戻らなかった"
            for outcome in judgement.outcomes
        )

    def test_should_fail_when_the_model_load_section_does_not_return(self):
        """
        【テスト対象】judge_delay（AI モデルの読み込みによる区間が戻らない）
        【テスト内容】最初の字幕から会議の終了まで、すべての字幕の遅れが 30 秒
        【期待結果】「目標に届かない」。区間は「戻らなかった」で、最大の遅れが 30 秒
        """
        judgement = judge(steady_meeting(delay=30.0))

        load = outcome_of(judgement, sections.KIND_MODEL_LOAD)
        assert judgement.result == RESULT_NG
        assert (load.status, load.max_delay_s) == ("戻らなかった", 30.0)

    def test_should_report_the_time_to_return_for_a_model_load_section_that_returned(self):
        """
        【テスト対象】judge_delay（AI モデルの読み込みによる区間の、戻るまでの時間）
        【テスト内容】最初の字幕が 20 秒に遅れ 90 秒で出て、30 秒に 60 秒、50 秒に 6 秒
        【期待結果】「目標に届いた」。区間は「戻った」で、最大の遅れ 90 秒、戻るまでの時間は
                    最初の字幕（20 秒）から 50 秒までの 30 秒
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        for sent, delay in ((20, 90), (30, 60), (50, 6)):
            builder.subtitle(MEETING, sent=sent, delay=delay)
        builder.steady_subtitles(MEETING, start=55, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)

        judgement = judge(builder)

        load = outcome_of(judgement, sections.KIND_MODEL_LOAD)
        assert judgement.result == RESULT_OK
        assert (load.status, load.max_delay_s, load.return_seconds) == ("戻った", 90.0, 30.0)


class TestTwoHourWindow:
    """判定の対象にする、会議の開始から 2 時間以内。"""

    def test_should_not_judge_an_utterance_that_arrived_after_two_hours(self):
        """
        【テスト対象】judge_delay（2 時間を超えて届いた発話）
        【テスト内容】7,320 秒の会議（会議の開始から 2 時間 2 分）。7,201 秒に届いた発話の字幕が、
                    遅れ 30 秒で出る
        【期待結果】「目標に届いた」。その字幕は判定の対象に入らず、
                    2 時間を超えた件数に数えられること
        """
        builder = steady_meeting(end=7320.0, stop=7190.0)
        builder.subtitle(MEETING, sent=7231, delay=30.0, received=7201)

        judgement = judge(builder)

        assert judgement.result == RESULT_OK
        assert judgement.after_window_count == 1
        assert judgement.over_limit == ()

    def test_should_judge_an_utterance_that_arrived_exactly_at_two_hours(self):
        """
        【テスト対象】judge_delay（ちょうど 2 時間に届いた発話）
        【テスト内容】7,200 秒に届き、遅れ 30 秒の字幕を足した、7,320 秒の会議
        【期待結果】2 時間以内なので判定の対象になり、「目標に届かない」
        """
        builder = steady_meeting(end=7320.0, stop=7190.0)
        builder.subtitle(MEETING, sent=7230, delay=30.0, received=7200)

        judgement = judge(builder)

        assert judgement.result == RESULT_NG
        assert judgement.after_window_count == 0

    def test_should_judge_by_the_arrival_moment_and_not_the_sent_moment(self):
        """
        【テスト対象】judge_delay（2 時間の前に届き、2 時間の後に画面へ送った字幕）
        【テスト内容】7,190 秒に届き、7,230 秒に送った（遅れ 40 秒）字幕を足した、7,320 秒の会議
        【期待結果】先頭の音声が 2 時間以内に届いたので、判定の対象になり、「目標に届かない」
        """
        builder = steady_meeting(end=7320.0, stop=7190.0)
        builder.subtitle(MEETING, sent=7230, delay=40.0, received=7190)

        assert judge(builder).result == RESULT_NG

    def test_should_count_the_return_of_a_section_by_the_meeting_end_even_after_two_hours(self):
        """
        【テスト対象】judge_delay（2 時間を超えたあとの、区間の戻りと打ち切りの基準時刻）
        【テスト内容】7,500 秒の会議。基準時刻は 6,900 秒。6,800 秒に受け付けた質問の作成が
                    7,000 秒に終わり、7,100 秒の字幕の遅れは 30 秒、
                    7,400 秒の字幕の遅れは 4 秒に戻る
        【期待結果】質問の区間は 7,400 秒に戻り、「目標に届いた」。区間の戻りは、2 時間を超えても
                    会議の終了までを見る
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=6795, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=6800, started=6810, finished=7000)
        builder.subtitle(MEETING, sent=7100, delay=30.0)
        builder.subtitle(MEETING, sent=7400, delay=4.0)
        builder.meeting_ended(MEETING, 7500.0)

        judgement = judge(builder)

        question = outcome_of(judgement, sections.KIND_QUESTION)
        assert judgement.result == RESULT_OK
        assert (question.status, question.return_seconds) == ("戻った", 400.0)


class TestRedo:
    """測り直し。"""

    def test_should_not_use_a_meeting_that_ended_by_interruption(self):
        """
        【テスト対象】judge_delay（中断で終わった会議）
        【テスト内容】遅れが目標以内の字幕だけがあり、会議が中断で終わる
        【期待結果】「測り直し」。理由に、中断で終わった会議は判定に使わないことが書かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.meeting_interrupted(MEETING, 510)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert "中断で終わった会議は、字幕の遅れの判定に使いません" in judgement.reasons[0]

    def test_should_ask_for_a_redo_when_the_end_record_is_missing(self):
        """
        【テスト対象】judge_delay（終了の記録が無い会議）
        【テスト内容】会議の開始と字幕だけがあり、終了も中断の記録も無い
        【期待結果】「測り直し」。理由に、終了の記録が無いことが書かれ、区間は切り出されないこと
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert "会議の終了の記録がありません" in judgement.reasons[0]
        assert judgement.outcomes == ()

    def test_should_ask_for_a_redo_when_the_start_record_is_missing(self):
        """
        【テスト対象】judge_delay（開始の記録が無い会議。ログが途中から始まっている）
        【テスト内容】字幕と終了の記録だけがある
        【期待結果】「測り直し」。理由に、開始の記録が無いことが書かれること
        """
        builder = LogBuilder()
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.meeting_ended(MEETING, 510)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert any("会議の開始の記録がありません" in reason for reason in judgement.reasons)

    def test_should_ask_for_a_redo_when_there_is_no_subtitle(self):
        """
        【テスト対象】judge_delay（字幕が 1 件も無い会議）
        【テスト内容】開始と終了の記録だけがある会議
        【期待結果】「測り直し」。理由に、判定に使える字幕が無いことが書かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.meeting_ended(MEETING, 100)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert "判定に使える字幕が 1 件もありません" in judgement.reasons

    def test_should_ask_for_a_redo_when_the_log_misses_subtitles(self):
        """
        【テスト対象】judge_delay（ログの字幕の件数が、会議の記録の件数と合わない）
        【テスト内容】会議の終了の記録は字幕 100 件だが、ログには字幕が 90 件しかない
        【期待結果】「測り直し」。理由に、2 つの件数と、ログが欠けている可能性が書かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=475, every=5, delay=4.0)
        builder.meeting_ended(MEETING, 500, item_count=100)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert (
            "ログの字幕の件数（92 件）が、会議の記録の件数（100 件）と合いません"
            in (judgement.reasons[0])
        )

    def test_should_accept_a_log_whose_subtitle_count_matches_the_record(self):
        """
        【テスト対象】judge_delay（件数が合うログ）
        【テスト内容】会議の終了の記録の字幕の件数と、ログの字幕の件数が同じ
        【期待結果】測り直しにならないこと
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=475, every=5, delay=4.0)
        builder.meeting_ended(MEETING, 500, item_count=92)

        assert judge(builder).result == RESULT_OK


class TestUnreadableSubtitleLines:
    """日時や遅れが読めない字幕の行を、黙って外さないこと。"""

    def test_should_ask_for_a_redo_when_a_late_subtitle_has_a_broken_moment(self):
        """
        【テスト対象】judge_delay（遅れが大きいのに、画面へ送った日時が壊れた字幕の行）
        【テスト内容】ほかの字幕は目標以内。遅れ 30 秒の字幕の行が 1 件あり、
                    その sent_at が壊れている
        【期待結果】その行は、区間の内外が決まらず、判定に使えない。黙って外すと「目標に届いた」に
                    なるため、「測り直し」。理由に、読めない行が 1 件あると書かれること
        """
        builder = steady_meeting()
        builder.processing(
            "subtitle_sent",
            3000,
            MEETING,
            duration_ms=30000,
            received_at="2026-12-01T01:49:30.000Z",
            sent_at="壊れた日時",
        )

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert any("日時が読めない字幕の行が 1 件" in reason for reason in judgement.reasons)

    def test_should_ask_for_a_redo_when_the_delay_value_is_broken(self):
        """
        【テスト対象】judge_delay（遅れの値が壊れた字幕の行）
        【テスト内容】遅れ（duration_ms）が数ではなく、日時は読める字幕の行が 2 件ある
        【期待結果】遅れが分からないため、判定に使えず、「測り直し」。理由に 2 件と書かれること
        """
        builder = steady_meeting()
        for sent in (3000, 3010):
            builder.processing(
                "subtitle_sent", sent, MEETING, duration_ms="遅い", sent_at=_moment(sent)
            )

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert any("日時が読めない字幕の行が 2 件" in reason for reason in judgement.reasons)

    def test_should_count_the_unreadable_lines_per_meeting(self):
        """
        【テスト対象】judge_delay（読めない行の数を、会議ごとに持つこと）
        【テスト内容】会議 A は読めない行が 1 件、会議 B（別の会議）は読めない行が無い。
                    ログ全体では、読めない行は 1 件
        【期待結果】会議 A だけが「測り直し」。会議 B は影響を受けず、「目標に届いた」
        """
        builder = steady_meeting()
        builder.processing("subtitle_sent", 3000, MEETING, duration_ms=30000, sent_at="壊れた日時")
        builder.meeting_started(OTHER_MEETING, 20000)
        builder.steady_subtitles(OTHER_MEETING, start=20020, stop=27190, every=5, delay=4.0)
        builder.meeting_ended(OTHER_MEETING, 27200)
        result = log_reader.read_logs(builder.lines())

        first = delay_judgement.judge_delay(result.meetings[MEETING], result.jobs.values())
        second = delay_judgement.judge_delay(result.meetings[OTHER_MEETING], result.jobs.values())

        assert first.result == RESULT_REDO
        assert second.result == RESULT_OK

    def test_should_not_ask_for_a_redo_when_every_line_is_readable(self):
        """
        【テスト対象】judge_delay（読めない行が無い会議）
        【テスト内容】すべての字幕の行が読める、問題の無い会議
        【期待結果】読めない行を理由にした「測り直し」にならない
        """
        assert judge(steady_meeting()).result == RESULT_OK


class TestProcedureNotes:
    """手順の抜けの注記。判定は変えない。"""

    def test_should_note_when_there_is_no_question_during_the_meeting(self):
        """
        【テスト対象】judge_delay（会議中の質問が無い会議）
        【テスト内容】遅れが目標以内で、会議中に質問を 1 件も作らない 2 時間の会議
        【期待結果】判定は「目標に届いた」のまま。「手順の抜け（会議中の質問が無い）」の注記が付く
                    （会議中に質問を作るかは、利用者の判断待ちのため、判定は変えない）
        """
        judgement = judge(steady_meeting())

        assert judgement.result == RESULT_OK
        assert any("手順の抜け（会議中の質問が無い）" in note for note in judgement.notes)

    def test_should_note_when_the_only_question_was_after_the_cutoff(self):
        """
        【テスト対象】judge_delay（打ち切りの基準時刻より後の質問だけ）
        【テスト内容】質問が、基準時刻（6,600 秒）より後の 6,700 秒に受け付けた 1 件だけ
        【期待結果】基準時刻以前の質問が無いので、注記が付き、判定は変わらない
        """
        builder = steady_meeting()
        builder.job("questions", MEETING, "q1", accepted=6700, started=6710, finished=6800)

        judgement = judge(builder)

        assert judgement.result == RESULT_OK
        assert judgement.notes != ()

    def test_should_not_note_when_a_question_was_made_before_the_cutoff(self):
        """
        【テスト対象】judge_delay（基準時刻以前に質問がある会議）
        【テスト内容】1,000 秒に質問を受け付け、1,300 秒に終わる。遅れは、そのあと戻る
        【期待結果】注記が付かない
        """
        builder = steady_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)

        assert judge(builder).notes == ()

    def test_should_not_add_a_note_to_a_meeting_whose_sections_cannot_be_cut(self):
        """
        【テスト対象】judge_delay（開始の記録が無い会議）
        【テスト内容】開始の記録が無く、区間を切り出せない会議
        【期待結果】質問の有無を言えないため、注記は付かない（測り直しの理由が出る）
        """
        builder = LogBuilder()
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.meeting_ended(MEETING, 510)

        judgement = judge(builder)

        assert judgement.result == RESULT_REDO
        assert judgement.notes == ()


def _moment(seconds: float) -> str:
    """基準の日時から seconds 秒後の日時（ログと同じ形）。"""
    from measure_log_fakes import moment

    return moment(seconds)


class TestSubtitleGaps:
    """取り込みを止めていた間の数え方（区間の中の間隔の確認は、2 時間連続の判定が行う）。"""

    def test_should_not_count_the_time_while_the_capture_was_stopped(self):
        """
        【テスト対象】gap_seconds（取り込みを止めていた間）
        【テスト内容】100 秒と 400 秒の字幕の間に、取り込みを 150〜350 秒の間止めていた
        【期待結果】間隔は 300 秒から止めていた 200 秒を引いた 100 秒。止めていた期間が重ならない
                    字幕の間隔は、そのままであること
        """
        stopped = [(epoch(150), epoch(350))]

        assert delay_judgement.gap_seconds(epoch(100), epoch(400), stopped) == 100.0
        assert delay_judgement.gap_seconds(epoch(500), epoch(520), stopped) == 20.0

    def test_should_treat_a_capture_that_was_never_resumed_as_stopped_until_the_end(self):
        """
        【テスト対象】stopped_spans（再開の記録が無い停止）
        【テスト内容】取り込みの停止の記録だけがあり、再開の記録が無い会議
        【期待結果】停止から会議の終了までが、止めていた期間になること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.processing("capture_stopped", 300, MEETING)
        builder.meeting_ended(MEETING, 900)
        meeting = log_reader.read_logs(builder.lines()).meetings[MEETING]

        assert delay_judgement.stopped_spans(meeting) == [(epoch(300), epoch(900))]
