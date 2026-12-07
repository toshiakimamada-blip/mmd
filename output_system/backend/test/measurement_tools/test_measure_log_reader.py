"""測定報告の部品 measure_report.log_reader のテスト。

処理ログに加えて、エラーログと runtime の行を読み、会議・作成ジョブ・復旧・停止の値が集まることを
確かめる。合成ログは measure_log_fakes の LogBuilder で作る。
"""

import json

from measure_report import log_reader
from measure_report.values import moment

from measure_log_fakes import MEETING, OTHER_MEETING, LogBuilder, epoch


class TestParseEntry:
    """読む種類の行だけを取り出すこと。"""

    def test_should_read_processing_error_and_runtime_lines_only(self):
        """
        【テスト対象】parse_entry
        【テスト内容】処理ログ・エラーログ・runtime・接続ログ・JSON でない行を渡す
        【期待結果】処理ログ・エラーログ・runtime だけが辞書で返り、接続ログと JSON でない行は None
        """
        lines = {
            "processing": {"log_type": "processing", "process_type": "meeting_started"},
            "error": {"log_type": "error", "error_code": "SYSTEM_X_Y"},
            "runtime": {"log_type": "runtime", "message": "Shutting down"},
            "connection": {"log_type": "connection", "reject_reason": "host"},
        }

        parsed = {name: log_reader.parse_entry(json.dumps(line)) for name, line in lines.items()}

        assert parsed["processing"] is not None
        assert parsed["error"] is not None
        assert parsed["runtime"] is not None
        assert parsed["connection"] is None
        assert log_reader.parse_entry("INFO: 起動しました") is None
        assert log_reader.parse_entry("[1, 2]") is None

    def test_should_read_a_line_after_a_docker_logs_timestamp(self):
        """
        【テスト対象】parse_entry（docker logs -t の行頭の日時）
        【テスト内容】行頭に日時が付いたエラーログの行を渡す
        【期待結果】日時を飛ばして、エラーログとして読めること
        """
        line = '2026-12-01T01:00:00.123456789Z {"log_type":"error","error_code":"A_B"}'

        assert log_reader.parse_entry(line) == {"log_type": "error", "error_code": "A_B"}

    def test_should_keep_parse_line_for_processing_logs_only(self):
        """
        【テスト対象】parse_line（処理ログだけを返す関数）
        【テスト内容】エラーログと処理ログを渡す
        【期待結果】エラーログは None、処理ログは辞書が返ること
        """
        assert log_reader.parse_line('{"log_type":"error","error_code":"A_B"}') is None
        assert log_reader.parse_line('{"log_type":"processing"}') == {"log_type": "processing"}


class TestMoment:
    """ログの日時の読み取り。"""

    def test_should_convert_a_log_timestamp_to_epoch_seconds(self):
        """
        【テスト対象】moment
        【テスト内容】ミリ秒までの UTC の日時を渡す
        【期待結果】エポック秒（ミリ秒の小数つき）になること
        """
        assert moment("2026-12-01T01:00:00.500Z") == epoch(0) + 0.5

    def test_should_return_none_for_values_that_are_not_a_moment(self):
        """
        【テスト対象】moment（読めない値）
        【テスト内容】数・空文字・日時でない文字・None を渡す
        【期待結果】すべて None
        """
        assert [moment(v) for v in (5, "", "あした", None, ["2026-12-01T01:00:00Z"])] == [None] * 5


class TestMeetingValues:
    """会議の値の集まり。"""

    def test_should_collect_moments_and_subtitles_of_a_meeting(self):
        """
        【テスト対象】read_logs（会議の開始・終了と字幕の日時）
        【テスト内容】開始・字幕 2 件・終了のログを読む
        【期待結果】開始と終了の日時、記録された字幕の件数、字幕ごとの届いた日時・送った日時・遅れが
                    集まること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=10, delay=4.0)
        builder.subtitle(MEETING, sent=20, delay=11.5, received=8)
        builder.meeting_ended(MEETING, 30, item_count=2)

        meeting = log_reader.read_logs(builder.lines()).meetings[MEETING]

        assert meeting.started_s == epoch(0)
        assert meeting.ended_s == epoch(30)
        assert meeting.recorded_subtitle_count == 2
        assert [(s.received_s, s.sent_s, s.delay_ms) for s in meeting.subtitles] == [
            (epoch(6), epoch(10), 4000.0),
            (epoch(8), epoch(20), 11500.0),
        ]

    def test_should_count_subtitles_without_a_sent_moment_as_unusable(self):
        """
        【テスト対象】read_logs（日時の無い字幕）
        【テスト内容】sent_at の無い字幕と、遅れが文字列の字幕と、ふつうの字幕を読む
        【期待結果】字幕の件数には数えるが、判定に使う字幕の一覧には入れず、
                    使えない件数が 2 になること
        """
        builder = LogBuilder()
        builder.processing("subtitle_sent", 5, MEETING, duration_ms=3000)
        builder.processing(
            "subtitle_sent", 6, MEETING, duration_ms="3000", sent_at="2026-12-01T01:00:06.000Z"
        )
        builder.subtitle(MEETING, sent=7, delay=2.0)

        result = log_reader.read_logs(builder.lines())

        meeting = result.meetings[MEETING]
        assert meeting.subtitle_count == 3
        assert len(meeting.subtitles) == 1
        assert result.unusable_subtitles == 2

    def test_should_collect_restarts_and_capture_events_and_connect_timeout(self):
        """
        【テスト対象】read_logs（通訳ワーカーの起動し直し・取り込みの停止と再開・接続の待ち時間切れ）
        【テスト内容】それぞれの処理ログを読む
        【期待結果】会議ごとに、起動し直した日時、(日時, stopped か resumed)、待ち時間切れの有無が
                    集まること
        """
        builder = LogBuilder()
        builder.processing("interpreter_restarting", 100, MEETING)
        builder.processing("capture_stopped", 200, MEETING)
        builder.processing("capture_resumed", 230, MEETING)
        builder.processing("audio_connect_timeout", 300, OTHER_MEETING)

        result = log_reader.read_logs(builder.lines())

        assert result.meetings[MEETING].restart_times == [epoch(100)]
        assert result.meetings[MEETING].capture_events == [
            (epoch(200), "stopped"),
            (epoch(230), "resumed"),
        ]
        assert result.meetings[OTHER_MEETING].audio_connect_timeout is True
        assert result.meetings[MEETING].audio_connect_timeout is False

    def test_should_keep_the_time_of_a_memory_group(self):
        """
        【テスト対象】read_logs（メモリのまとまりの日時）
        【テスト内容】会議の終了の時点のメモリの記録を読む
        【期待結果】まとまりの日時が、最初の行の日時になり、動いていたプロセスの役割が分かること
        """
        builder = LogBuilder()
        builder.memory(MEETING, 50, "meeting_ended", {"app_server": 30, "interpreter_worker": 900})

        snapshot = log_reader.read_logs(builder.lines()).meetings[MEETING].snapshots[0]

        assert snapshot.at_s == epoch(50)
        assert snapshot.roles() == {"app_server", "interpreter_worker"}


class TestErrorsAndRuntime:
    """エラーログと runtime の値。"""

    def test_should_collect_errors_of_a_meeting_and_all_errors(self):
        """
        【テスト対象】read_logs（エラーログ）
        【テスト内容】会議のエラーと、会議に結びつかないエラーを読む
        【期待結果】会議のエラーは会議の一覧にも入り、すべてのエラーの一覧には両方が入ること
        """
        builder = LogBuilder()
        builder.error("SYSTEM_INTERPRETER_UNAVAILABLE", 100, MEETING)
        builder.error("SYSTEM_STARTUP_FAILED", 200, None)

        result = log_reader.read_logs(builder.lines())

        assert [e.code for e in result.meetings[MEETING].errors] == [
            "SYSTEM_INTERPRETER_UNAVAILABLE"
        ]
        assert [e.code for e in result.errors] == [
            "SYSTEM_INTERPRETER_UNAVAILABLE",
            "SYSTEM_STARTUP_FAILED",
        ]

    def test_should_collect_shutdown_and_start_moments_from_runtime_lines(self):
        """
        【テスト対象】read_logs（runtime の停止と起動の日時）
        【テスト内容】uvicorn の「Shutting down」「Started server process [1]」と、ほかの文を読む
        【期待結果】停止と起動の日時が別々に集まり、ほかの文は集めないこと
        """
        builder = LogBuilder()
        builder.runtime("Started server process [1]", 0)
        builder.runtime("Application startup complete.", 1)
        builder.runtime("Shutting down", 500)

        result = log_reader.read_logs(builder.lines())

        assert result.server_start_times == [epoch(0)]
        assert result.shutdown_times == [epoch(500)]

    def test_should_collect_startup_recoveries(self):
        """
        【テスト対象】read_logs（起動時の復旧の記録）
        【テスト内容】途中だった会議を 1 件中断にし、1 件を要約失敗にした復旧の記録を読む
        【期待結果】日時と、3 つの件数が集まること
        """
        builder = LogBuilder()
        builder.recovery(600, interrupted=1, summary_failed=1)

        result = log_reader.read_logs(builder.lines())

        assert result.recoveries == [
            log_reader.RecoveryRecord(epoch(600), 1, 1, 0),
        ]


class TestJobs:
    """作成ジョブの記録。"""

    def test_should_keep_every_job_even_when_filtering_by_meeting(self):
        """
        【テスト対象】read_logs（会議番号の絞り込みと作成ジョブ）
        【テスト内容】別の会議の要約のジョブを含むログを、会議 MEETING だけに絞って読む
        【期待結果】会議の一覧は MEETING だけだが、作成ジョブには別の会議のジョブも入ること
                    （ほかの会議の要約が、この会議の字幕に影響するため）
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.job("summary", OTHER_MEETING, "j1", accepted=-100, started=-90, finished=-10)

        result = log_reader.read_logs(builder.lines(), frozenset({MEETING}))

        assert list(result.meetings) == [MEETING]
        assert result.jobs["j1"].meeting_id == OTHER_MEETING

    def test_should_collect_the_events_and_the_finish_values_of_a_job(self):
        """
        【テスト対象】read_logs（作成ジョブの記録）
        【テスト内容】受け付け・作り始め・順番を譲る・再開・終了の記録を読む
        【期待結果】記録が日時とともに順に並び、終了の記録の値（状況・作成時間・待ち・起動・読み込み）が
                    集まること
        """
        builder = LogBuilder()
        builder.job(
            "questions",
            MEETING,
            "j1",
            accepted=100,
            started=130,
            stops=[("job_yielded", 150, 160)],
            finished=200,
            wait=40,
            startup=25,
            load=20,
        )

        job = log_reader.read_logs(builder.lines()).jobs["j1"]

        assert [kind for kind, _ in job.events] == [
            "job_accepted",
            "job_started",
            "job_yielded",
            "job_resumed",
            "job_finished",
        ]
        assert (job.kind, job.meeting_id, job.status) == ("questions", MEETING, "succeeded")
        assert (job.duration_ms, job.wait_ms, job.startup_ms, job.load_ms) == (
            100000.0,
            40000.0,
            25000.0,
            20000.0,
        )
        assert job.accepted_s == epoch(100)
        assert job.finished_s == epoch(200)

    def test_should_list_the_spans_in_which_the_job_was_running(self):
        """
        【テスト対象】JobRecord.run_spans
        【テスト内容】作り始めて、後回しにされ、再開して、終了した要約と、終わりの記録の無い要約を調べる
        【期待結果】前者は (始まり, 後回し)・(再開, 終了) の 2 つ、
                    後者は終わりが None の 1 つになること
        """
        builder = LogBuilder()
        builder.job(
            "summary",
            MEETING,
            "j1",
            accepted=0,
            started=10,
            stops=[("job_postponed", 50, 300)],
            finished=400,
        )
        builder.job("summary", MEETING, "j2", accepted=0, started=10)

        jobs = log_reader.read_logs(builder.lines()).jobs

        assert jobs["j1"].run_spans() == [(epoch(10), epoch(50)), (epoch(300), epoch(400))]
        assert jobs["j2"].run_spans() == [(epoch(10), None)]

    def test_should_ignore_a_job_line_without_a_trace_id(self):
        """
        【テスト対象】read_logs（処理の識別子の無い作成ジョブの記録）
        【テスト内容】trace_id の無い job_finished を読む
        【期待結果】例外にならず、作成ジョブには入れないこと
        """
        builder = LogBuilder()
        builder.processing("job_finished", 5, MEETING, job_type="summary")

        assert log_reader.read_logs(builder.lines()).jobs == {}
