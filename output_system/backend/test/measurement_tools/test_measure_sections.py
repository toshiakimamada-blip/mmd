"""字幕の遅れの判定から除く区間の切り出し（measure_report.sections）のテスト。

規則の正本は、基本設計書の非機能要件設計書「字幕の遅れの判定から除く区間」。表の 3 行（質問の作成・
ほかの会議の要約・AI モデルの読み込み）と、区間の終わりが無いときの扱い、重なる区間のまとめ方を、
合成ログで確かめる。時刻は、基準の日時からの秒数。会議は 0 秒に始まり、7,200 秒に終わる
（打ち切りの基準時刻は 6,600 秒）。
"""

from measure_report import log_reader, sections

from measure_log_fakes import MEETING, OTHER_MEETING, LogBuilder, epoch

END = 7200.0
CUTOFF = epoch(END - 600)


def extract(builder: LogBuilder, *, cutoff: float | None = CUTOFF):
    """合成ログを読み、会議 MEETING の区間を切り出す。"""
    result = log_reader.read_logs(builder.lines())
    meeting = result.meetings[MEETING]
    return sections.extract_sections(
        meeting,
        result.jobs.values(),
        limit_s=10.0,
        cutoff_s=cutoff,
        server_starts=result.server_start_times,
    ), meeting


def base_meeting() -> LogBuilder:
    """0 秒に始まり、7,200 秒に終わる会議。最初の字幕は 20 秒に、遅れ 4 秒で出る。"""
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.subtitle(MEETING, sent=20, delay=4.0)
    builder.meeting_ended(MEETING, END)
    return builder


def only(found, kind: str) -> sections.Section:
    """切り出した区間から、種類が kind のものを 1 つ取り出す。"""
    matched = [section for section in found if section.kind == kind]
    assert len(matched) == 1, f"{kind} の区間が {len(matched)} 個あります"
    return matched[0]


class TestQuestionSection:
    """質問の作成による区間。"""

    def test_should_end_at_the_first_subtitle_within_the_limit_after_the_job_finished(self):
        """
        【テスト対象】extract_sections（質問の作成による区間・戻った）
        【テスト内容】1,000 秒に質問の作成を受け付け、1,300 秒に終わる。字幕の遅れは、1,100 秒に
                    40 秒、1,310 秒に 25 秒、1,330 秒に 12 秒、1,340 秒に 9 秒
        【期待結果】始まりは 1,000 秒、原因が終わった時点は 1,300 秒、終わりは遅れが 10 秒以内の
                    字幕を初めて送った 1,340 秒。戻った印が付き、基準時刻より前なので、
                    戻らなければ目標に届かない区間になること
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        for sent, delay in ((1100, 40), (1310, 25), (1330, 12), (1340, 9)):
            builder.subtitle(MEETING, sent=sent, delay=delay)

        found, _ = extract(builder)

        question = only(found, sections.KIND_QUESTION)
        assert (question.start_s, question.cause_end_s, question.end_s) == (
            epoch(1000),
            epoch(1300),
            epoch(1340),
        )
        assert question.returned is True
        assert question.must_return is True
        assert question.source_meeting_id == MEETING

    def test_should_not_count_a_subtitle_sent_at_the_moment_the_job_finished(self):
        """
        【テスト対象】extract_sections（作成ジョブの終了と同じ日時の字幕）
        【テスト内容】1,300 秒に質問の作成が終わり、同じ 1,300 秒に遅れ 3 秒の字幕を送り、
                    1,320 秒にも遅れ 3 秒の字幕を送る
        【期待結果】終わりは 1,320 秒。「そのジョブが終わったあとで」初めて送った字幕を使うため、
                    同じ日時の字幕は数えないこと
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        builder.subtitle(MEETING, sent=1300, delay=3.0)
        builder.subtitle(MEETING, sent=1320, delay=3.0)

        found, _ = extract(builder)

        assert only(found, sections.KIND_QUESTION).end_s == epoch(1320)

    def test_should_count_a_delay_of_exactly_the_limit_as_returned(self):
        """
        【テスト対象】extract_sections（ちょうど 10 秒の遅れ）
        【テスト内容】質問の作成が終わったあとの最初の字幕の遅れが、ちょうど 10 秒
        【期待結果】10 秒以内なので、その字幕の日時で戻ったことになること
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        builder.subtitle(MEETING, sent=1310, delay=10.0)

        found, _ = extract(builder)

        question = only(found, sections.KIND_QUESTION)
        assert (question.end_s, question.returned) == (epoch(1310), True)

    def test_should_end_at_the_meeting_end_and_mark_not_returned_when_the_delay_never_recovers(
        self,
    ):
        """
        【テスト対象】extract_sections（会議の終了までに戻らなかった区間）
        【テスト内容】1,000 秒に受け付けた質問の作成が 1,300 秒に終わり、そのあとの字幕の遅れが
                    すべて 10 秒を超える
        【期待結果】終わりは会議の終了（7,200 秒）。戻らなかった印が付き、基準時刻より前なので、
                    目標に届かない区間になること
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        builder.steady_subtitles(MEETING, start=1310, stop=7000, every=100, delay=30.0)

        found, _ = extract(builder)

        question = only(found, sections.KIND_QUESTION)
        assert (question.end_s, question.returned, question.must_return) == (
            epoch(END),
            False,
            True,
        )
        assert sections.status_of(question.returned, question.must_return) == "戻らなかった"

    def test_should_not_require_a_return_for_a_question_accepted_after_the_cutoff(self):
        """
        【テスト対象】extract_sections（打ち切りの基準時刻より後に受け付けた質問）
        【テスト内容】基準時刻（6,600 秒）の 1 秒後に質問を受け付け、会議の終了までに戻らない。
                    ちょうど基準時刻に受け付けた質問も作る
        【期待結果】1 秒後の質問は、戻らなくても目標に届かない区間にならず「会議の終了で打ち切り」。
                    ちょうど基準時刻の質問は、基準時刻以前なので、戻らなければ目標に届かない区間
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "after", accepted=6601, started=6602, finished=6900)
        builder.job("questions", OTHER_MEETING, "edge", accepted=6600, started=6601, finished=6950)
        builder.subtitle(MEETING, sent=6950, delay=60.0)

        found, _ = extract(builder)

        by_start = {section.start_s: section for section in found if section.kind == "question"}
        assert by_start[epoch(6601)].must_return is False
        assert sections.status_of(
            by_start[epoch(6601)].returned, by_start[epoch(6601)].must_return
        ) == ("会議の終了で打ち切り")
        assert by_start[epoch(6600)].must_return is True

    def test_should_treat_a_job_that_finishes_after_the_meeting_end_as_not_returned(self):
        """
        【テスト対象】extract_sections（会議の終了のあとに終わった質問の作成）
        【テスト内容】6,000 秒に受け付けた質問の作成が、会議の終了（7,200 秒）のあとの
                    7,300 秒に終わる
        【期待結果】原因が終わった時点は 7,300 秒、区間の終わりは会議の終了。
                    戻らなかった印が付くこと
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=6000, started=6010, finished=7300)

        found, _ = extract(builder)

        question = only(found, sections.KIND_QUESTION)
        assert (question.cause_end_s, question.end_s, question.returned) == (
            epoch(7300),
            epoch(END),
            False,
        )

    def test_should_leave_the_cause_end_empty_when_the_job_has_no_finish_record(self):
        """
        【テスト対象】extract_sections（終わりの記録が無い質問の作成）
        【テスト内容】質問の作成を受け付けた記録だけがあり、終了の記録が無い
        【期待結果】原因が終わった時点が None、戻らなかった印が付くこと
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010)

        found, _ = extract(builder)

        question = only(found, sections.KIND_QUESTION)
        assert (question.cause_end_s, question.returned) == (None, False)

    def test_should_ignore_questions_accepted_outside_the_meeting(self):
        """
        【テスト対象】extract_sections（会議の外で受け付けた質問）
        【テスト内容】会議の開始前（-50 秒）と終了後（7,300 秒）に受け付けた質問と、
                    要約の作成ジョブを作る
        【期待結果】質問の区間は 1 つも出ないこと（会議中の質問の作成ジョブだけが対象）
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "before", accepted=-50, started=-40, finished=-5)
        builder.job("questions", MEETING, "after", accepted=7300, started=7310, finished=7400)
        builder.job("summary", MEETING, "own", accepted=7200, started=7210, finished=7500)

        found, _ = extract(builder)

        assert {section.kind for section in found} == {sections.KIND_MODEL_LOAD}

    def test_should_include_a_question_for_another_meeting_accepted_during_this_meeting(self):
        """
        【テスト対象】extract_sections（別の会議の質問）
        【テスト内容】この会議の最中に、別の会議の質問の作成を受け付ける（生成ワーカーが、この会議の
                    通訳ワーカーと同時に動く）
        【期待結果】質問の区間として切り出され、元の会議番号が別の会議になること
        """
        builder = base_meeting()
        builder.job("questions", OTHER_MEETING, "q1", accepted=1000, started=1010, finished=1100)
        builder.subtitle(MEETING, sent=1110, delay=5.0)

        found, _ = extract(builder)

        assert only(found, sections.KIND_QUESTION).source_meeting_id == OTHER_MEETING


class TestOtherMeetingSummarySection:
    """ほかの会議の要約による区間。"""

    def test_should_start_at_the_meeting_start_when_another_summary_was_running(self):
        """
        【テスト対象】extract_sections（ほかの会議の要約による区間）
        【テスト内容】会議の開始（0 秒）の前の -300 秒に、ほかの会議の要約が作り始まり、60 秒に
                    ブロックの区切りで後回しになる。そのあとの字幕は、90 秒に遅れ 50 秒、
                    100 秒に 9 秒
        【期待結果】始まりは会議の開始、原因が終わった時点は 60 秒、終わりは遅れが 10 秒以内の
                    字幕を初めて送った 100 秒。戻らなければ目標に届かない区間になること
        """
        builder = base_meeting()
        builder.job(
            "summary",
            OTHER_MEETING,
            "s1",
            accepted=-400,
            started=-300,
            stops=[("job_postponed", 60, None)],
        )
        builder.subtitle(MEETING, sent=90, delay=50.0)
        builder.subtitle(MEETING, sent=100, delay=9.0)

        found, _ = extract(builder)

        summary = only(found, sections.KIND_OTHER_SUMMARY)
        assert (summary.start_s, summary.cause_end_s, summary.end_s) == (
            epoch(0),
            epoch(60),
            epoch(100),
        )
        assert summary.returned is True
        assert summary.must_return is True
        assert summary.source_meeting_id == OTHER_MEETING

    def test_should_not_cut_a_section_when_the_other_summary_was_not_running_at_the_start(self):
        """
        【テスト対象】extract_sections（会議の開始の時点で作成中でない要約）
        【テスト内容】会議の開始の前に終わった要約と、後回しになっていた要約（開始の前にやめ、
                    開始の後に再開した）と、会議の開始のあとに作り始まった要約を作る
        【期待結果】ほかの会議の要約による区間は 1 つも出ないこと
        """
        builder = base_meeting()
        builder.job("summary", OTHER_MEETING, "done", accepted=-400, started=-300, finished=-50)
        builder.job(
            "summary",
            OTHER_MEETING,
            "paused",
            accepted=-400,
            started=-300,
            stops=[("job_postponed", -100, 500)],
            finished=800,
        )
        builder.job("summary", OTHER_MEETING, "later", accepted=10, started=20, finished=900)

        found, _ = extract(builder)

        assert sections.KIND_OTHER_SUMMARY not in {section.kind for section in found}

    def test_should_treat_the_finish_of_the_other_summary_as_the_end_of_the_cause(self):
        """
        【テスト対象】extract_sections（ブロックの途中で終わった要約）
        【テスト内容】会議の開始の時点で作成中だった、ほかの会議の要約が、30 秒に終了する
        【期待結果】原因が終わった時点は 30 秒になること
        """
        builder = base_meeting()
        builder.job("summary", OTHER_MEETING, "s1", accepted=-400, started=-300, finished=30)

        found, _ = extract(builder)

        assert only(found, sections.KIND_OTHER_SUMMARY).cause_end_s == epoch(30)

    def test_should_mark_not_returned_when_the_other_summary_has_no_stop_record(self):
        """
        【テスト対象】extract_sections（やめた記録の無い要約）
        【テスト内容】会議の開始の時点で作成中の要約に、後回し・終了の記録が無い
        【期待結果】原因が終わった時点が None、戻らなかった印が付き、戻らなければ目標に届かない
                    区間であること
        """
        builder = base_meeting()
        builder.job("summary", OTHER_MEETING, "s1", accepted=-400, started=-300)

        found, _ = extract(builder)

        summary = only(found, sections.KIND_OTHER_SUMMARY)
        assert (summary.cause_end_s, summary.returned, summary.must_return) == (None, False, True)

    def test_should_not_count_a_summary_stopped_by_an_app_restart_before_the_meeting(self):
        """
        【テスト対象】extract_sections（アプリの起動し直しより前に、作成中だった要約）
        【テスト内容】ほかの会議の要約が、作り始めた記録だけを残し（やめた記録が無い）、そのあとに
                    アプリが起動し直され（Started server process）、そのあとで会議が始まる。
                    docker logs は、起動し直す前のログも残す
        【期待結果】会議の開始の時点で、その要約は動いていないので、区間にならないこと
                    （起動し直しを見ないと、古い要約を作成中と取り違える。実機のログで見つかった誤り）
        """
        builder = base_meeting()
        builder.job("summary", OTHER_MEETING, "s1", accepted=-4000, started=-3900)
        builder.runtime("Started server process [1]", -1000)

        found, _ = extract(builder)

        assert sections.KIND_OTHER_SUMMARY not in {section.kind for section in found}

    def test_should_end_the_cause_at_an_app_restart_after_the_meeting_started(self):
        """
        【テスト対象】extract_sections（会議の途中でアプリが起動し直された要約）
        【テスト内容】会議の開始の時点で作成中だった要約に、やめた記録が無く、
                    会議の開始の 100 秒後にアプリが起動し直された
        【期待結果】原因が終わった時点は、起動し直した 100 秒後になること
        """
        builder = base_meeting()
        builder.job("summary", OTHER_MEETING, "s1", accepted=-400, started=-300)
        builder.runtime("Started server process [1]", 100)

        found, _ = extract(builder)

        assert only(found, sections.KIND_OTHER_SUMMARY).cause_end_s == epoch(100)

    def test_should_prefer_the_recorded_stop_when_it_is_earlier_than_a_restart(self):
        """
        【テスト対象】extract_sections（やめた記録と、起動し直しの両方がある要約）
        【テスト内容】要約が 60 秒に後回しになり、その後 500 秒にアプリが起動し直された
        【期待結果】原因が終わった時点は、記録のある 60 秒になること
        """
        builder = base_meeting()
        builder.job(
            "summary",
            OTHER_MEETING,
            "s1",
            accepted=-400,
            started=-300,
            stops=[("job_postponed", 60, None)],
        )
        builder.runtime("Started server process [1]", 500)

        found, _ = extract(builder)

        assert only(found, sections.KIND_OTHER_SUMMARY).cause_end_s == epoch(60)

    def test_should_ignore_a_summary_of_the_same_meeting(self):
        """
        【テスト対象】extract_sections（同じ会議の要約）
        【テスト内容】同じ会議の要約のジョブが、会議の開始の時点で作成中という記録を作る
        【期待結果】ほかの会議の要約ではないので、区間にならないこと
        """
        builder = base_meeting()
        builder.job("summary", MEETING, "own", accepted=-400, started=-300, finished=50)

        found, _ = extract(builder)

        assert sections.KIND_OTHER_SUMMARY not in {section.kind for section in found}


class TestModelLoadSection:
    """AI モデルの読み込みによる区間。"""

    def test_should_end_at_the_first_subtitle_when_it_is_within_the_limit(self):
        """
        【テスト対象】extract_sections（AI モデルの読み込みによる区間）
        【テスト内容】最初の字幕が 20 秒に、遅れ 4 秒で出る
        【期待結果】始まりは会議の開始（0 秒）、原因が終わった時点と終わりは、最初の字幕を送った
                    20 秒。戻った印が付き、戻らなければ目標に届かない区間になること
        """
        found, _ = extract(base_meeting())

        load = only(found, sections.KIND_MODEL_LOAD)
        assert (load.start_s, load.cause_end_s, load.end_s) == (epoch(0), epoch(20), epoch(20))
        assert (load.returned, load.must_return, load.source_meeting_id) == (True, True, None)

    def test_should_end_after_the_delay_comes_back_when_the_first_subtitle_is_late(self):
        """
        【テスト対象】extract_sections（最初の字幕の遅れが大きいとき）
        【テスト内容】最初の字幕が 20 秒に遅れ 30 秒で出て、次が 30 秒に 20 秒、
                    その次が 40 秒に 8 秒
        【期待結果】原因が終わった時点は最初の字幕の 20 秒、
                    終わりは遅れが 10 秒以内になった 40 秒
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        for sent, delay in ((20, 30), (30, 20), (40, 8)):
            builder.subtitle(MEETING, sent=sent, delay=delay)
        builder.meeting_ended(MEETING, END)

        found, _ = extract(builder)

        load = only(found, sections.KIND_MODEL_LOAD)
        assert (load.cause_end_s, load.end_s) == (epoch(20), epoch(40))

    def test_should_mark_not_returned_when_there_is_no_subtitle(self):
        """
        【テスト対象】extract_sections（字幕が 1 件も無い会議）
        【テスト内容】字幕が 1 件も無い会議
        【期待結果】原因が終わった時点が None、区間の終わりは会議の終了、戻らなかった印が付くこと
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.meeting_ended(MEETING, END)

        found, _ = extract(builder)

        load = only(found, sections.KIND_MODEL_LOAD)
        assert (load.cause_end_s, load.end_s, load.returned) == (None, epoch(END), False)


class TestWithoutMeetingTimes:
    """会議の開始または終了の記録が無いとき。"""

    def test_should_return_no_section_without_a_start_or_an_end(self):
        """
        【テスト対象】extract_sections（開始の記録が無い会議・終了の記録が無い会議）
        【テスト内容】終了の記録だけがある会議と、開始の記録だけがある会議を渡す
        【期待結果】どちらも空の一覧が返ること
        """
        only_end = LogBuilder()
        only_end.meeting_ended(MEETING, END)
        only_start = LogBuilder()
        only_start.meeting_started(MEETING, 0)

        assert extract(only_end)[0] == []
        assert extract(only_start)[0] == []


class TestMergeSections:
    """重なる区間のまとめ方。"""

    @staticmethod
    def make(kind, start, end, *, returned=True, must_return=True, cause_end=None):
        return sections.Section(
            kind=kind,
            start_s=start,
            cause_end_s=cause_end,
            end_s=end,
            returned=returned,
            must_return=must_return,
        )

    def test_should_merge_overlapping_sections_into_one(self):
        """
        【テスト対象】merge_sections
        【テスト内容】0〜100 秒と 50〜200 秒の 2 つ、離れた 500〜600 秒の 1 つを渡す
        【期待結果】0〜200 秒（2 つをまとめた）と 500〜600 秒の 2 つになり、
                    まとめた区間の種類が始まりの早い順に並ぶこと
        """
        merged = sections.merge_sections(
            [
                self.make("question", 50, 200, cause_end=120),
                self.make("model_load", 0, 100, cause_end=30),
                self.make("question", 500, 600, cause_end=550),
            ]
        )

        assert [(m.start_s, m.end_s) for m in merged] == [(0, 200), (500, 600)]
        assert merged[0].kinds == ("model_load", "question")
        assert merged[0].cause_end_s == 120

    def test_should_merge_sections_that_touch_at_the_end(self):
        """
        【テスト対象】merge_sections（両端が同じ日時の区間）
        【テスト内容】0〜100 秒の区間と、100〜150 秒の区間を渡す
        【期待結果】両端を含む区間なので、1 つにまとまること
        """
        merged = sections.merge_sections([self.make("a", 0, 100), self.make("b", 100, 150)])

        assert [(m.start_s, m.end_s) for m in merged] == [(0, 150)]

    def test_should_merge_a_section_inside_another_without_shrinking_the_end(self):
        """
        【テスト対象】merge_sections（別の区間の中に入る区間）
        【テスト内容】0〜500 秒の区間の中に、100〜200 秒の区間が入る。その後ろに 450〜480 秒の区間
        【期待結果】3 つが 1 つにまとまり、終わりは 500 秒のままであること
        """
        merged = sections.merge_sections(
            [self.make("a", 0, 500), self.make("b", 100, 200), self.make("c", 450, 480)]
        )

        assert [(m.start_s, m.end_s) for m in merged] == [(0, 500)]

    def test_should_require_the_return_when_any_member_requires_it(self):
        """
        【テスト対象】MergedSection.must_return
        【テスト内容】戻らなければ目標に届かない区間と、会議の終了で打ち切る区間を、重ねてまとめる
        【期待結果】まとめた区間は、戻らなければ目標に届かない区間になること
                    （重なったことで、戻らなかった遅れを判定から外さない）
        """
        merged = sections.merge_sections(
            [
                self.make("model_load", 0, 100, must_return=True),
                self.make("question", 50, 7200, returned=False, must_return=False),
            ]
        )

        assert len(merged) == 1
        assert merged[0].must_return is True
        assert merged[0].returned is False

    def test_should_keep_a_group_of_cut_sections_cut(self):
        """
        【テスト対象】MergedSection.must_return（打ち切る区間だけの組）
        【テスト内容】会議の終了で打ち切る区間 2 つを重ねてまとめる
        【期待結果】まとめた区間も、戻らなければ目標に届かない区間にならないこと
        """
        merged = sections.merge_sections(
            [
                self.make("question", 6700, 7200, returned=False, must_return=False),
                self.make("question", 6800, 7200, returned=False, must_return=False),
            ]
        )

        assert merged[0].must_return is False

    def test_should_leave_the_cause_end_empty_when_a_member_has_none(self):
        """
        【テスト対象】MergedSection.cause_end_s
        【テスト内容】原因が終わった時点の無い区間を含めてまとめる
        【期待結果】まとめた区間の、原因が終わった時点が None になること
        """
        merged = sections.merge_sections(
            [self.make("a", 0, 100, cause_end=50), self.make("b", 10, 100, cause_end=None)]
        )

        assert merged[0].cause_end_s is None

    def test_should_decide_whether_a_subtitle_is_inside_by_the_sent_moment_with_both_ends(self):
        """
        【テスト対象】MergedSection.contains
        【テスト内容】100〜200 秒の区間で、99・100・200・201 秒に送った字幕を調べる
        【期待結果】100 秒と 200 秒は内、99 秒と 201 秒は外
        """
        merged = sections.merge_sections([self.make("a", 100, 200)])[0]

        assert [merged.contains(t) for t in (99, 100, 200, 201)] == [False, True, True, False]


class TestSectionsTable:
    """切り出した区間の一覧の表。"""

    def test_should_list_kind_start_cause_end_end_and_outcome(self):
        """
        【テスト対象】sections_table
        【テスト内容】質問の作成（戻った）と、AI モデルの読み込みの区間の表を作る
        【期待結果】種類・始まり・原因が終わった時点・区間の終わり・区間の長さ・結末が、
                    会議の開始からの経過時間（時:分:秒）で並ぶこと
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=1000, started=1010, finished=1300)
        builder.subtitle(MEETING, sent=1340, delay=9.0)

        found, meeting = extract(builder)
        lines = sections.sections_table(meeting, found)

        text = "\n".join(lines)
        assert "| 質問の作成 | 0:16:40 | 0:21:40 | 0:22:20 | 5 分 40 秒 | 戻った |" in text
        assert "| AI モデルの読み込み | 0:00:00 | 0:00:20 | 0:00:20 | 20.0 秒 | 戻った |" in text

    def test_should_say_so_when_the_sections_cannot_be_cut(self):
        """
        【テスト対象】sections_table（開始の記録が無い会議）
        【テスト内容】会議の開始の記録が無い会議の表を作る
        【期待結果】区間を切り出せなかったことが書かれること
        """
        builder = LogBuilder()
        builder.meeting_ended(MEETING, END)
        found, meeting = extract(builder)

        text = "\n".join(sections.sections_table(meeting, found))

        assert "区間を切り出せませんでした" in text

    def test_should_show_a_not_returned_section_with_its_outcome(self):
        """
        【テスト対象】sections_table（戻らなかった区間と、打ち切りの区間）
        【テスト内容】基準時刻より前の、戻らなかった質問の区間と、基準時刻より後の質問の区間
        【期待結果】結末が「戻らなかった」と「会議の終了で打ち切り」になること
        """
        builder = base_meeting()
        builder.job("questions", MEETING, "early", accepted=1000, started=1010, finished=1300)
        builder.job("questions", MEETING, "late", accepted=6700, started=6710, finished=6800)
        builder.steady_subtitles(MEETING, start=1310, stop=7000, every=100, delay=30.0)

        found, meeting = extract(builder)
        text = "\n".join(sections.sections_table(meeting, found))

        assert "| 戻らなかった |" in text
        assert "| 会議の終了で打ち切り |" in text


class TestCommand:
    """コマンドの出力に、切り出した区間の一覧が出ること。"""

    def test_should_print_the_cut_sections_of_each_meeting(self, tmp_path, capsys):
        """
        【テスト対象】summarize_processing_log.main（除く区間の一覧）
        【テスト内容】質問の作成が終わって戻った会議のログのファイルを渡して、コマンドを実行する
        【期待結果】終了コード 0 で、区間の一覧（種類・始まり・原因が終わった時点・終わり・結末）が
                    出ること。--cutoff-minutes で、打ち切りの基準時刻を変えられること
        """
        import summarize_processing_log as command

        builder = base_meeting()
        builder.job("questions", MEETING, "q1", accepted=6000, started=6010, finished=6900)
        builder.subtitle(MEETING, sent=6950, delay=60.0)
        path = tmp_path / "app.log"
        path.write_text("\n".join(builder.lines()) + "\n", encoding="utf-8")

        code = command.main([str(path)])
        default_out = capsys.readouterr().out
        code_wide = command.main([str(path), "--cutoff-minutes", "30"])
        wide_out = capsys.readouterr().out

        assert (code, code_wide) == (0, 0)
        assert "字幕の遅れの判定から除く区間" in default_out
        assert "| 質問の作成 | 1:40:00 | 1:55:00 | 2:00:00 | 20 分 | 戻らなかった |" in default_out
        cut_row = "| 質問の作成 | 1:40:00 | 1:55:00 | 2:00:00 | 20 分 | 会議の終了で打ち切り |"
        assert cut_row in wide_out
