"""性能測定の報告書（tools/measure_report）のテストで使う、合成ログの組み立て道具。

アプリが出す処理ログ・エラーログ・runtime（JSON 1 行）を、時刻（基準の日時からの秒数）を指定して
作る。会議の内容（字幕・要約・質問の本文）は、アプリのログに出ないため、ここにも出てこない。

使い方:

    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.subtitle(MEETING, sent=5, delay=4.0)
    builder.meeting_ended(MEETING, 7200)
    result = read_logs(builder.lines())

行は、時刻の順に並べて返す（ログは、出た順＝時刻の順に並ぶため）。
"""

import json
from datetime import UTC, datetime, timedelta

# 合成ログの基準の日時。時刻の引数は、ここからの秒数。
BASE = datetime(2026, 12, 1, 1, 0, 0, tzinfo=UTC)

MEETING = "a" * 32
OTHER_MEETING = "b" * 32


def moment(seconds: float) -> str:
    """基準の日時から seconds 秒後の日時を、ログと同じ形（UTC・ミリ秒・Z）にする。"""
    value = BASE + timedelta(seconds=seconds)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def epoch(seconds: float) -> float:
    """基準の日時から seconds 秒後の日時の、エポック秒。"""
    return (BASE + timedelta(seconds=seconds)).timestamp()


class LogBuilder:
    """合成ログを集めて、時刻の順の行にする。"""

    def __init__(self) -> None:
        self._rows: list[tuple[float, int, str]] = []

    def _add(self, seconds: float, line: str) -> None:
        self._rows.append((seconds, len(self._rows), line))

    def lines(self) -> list[str]:
        """時刻の順（同じ時刻は、足した順）に並べた行。"""
        return [line for _, _, line in sorted(self._rows)]

    def processing(
        self, process_type: str, seconds: float, meeting_id: str | None = None, **fields: object
    ) -> None:
        """処理ログを 1 行足す。"""
        entry = {
            "timestamp": moment(seconds),
            "log_type": "processing",
            "level": "info",
            "process_type": process_type,
            "meeting_id": meeting_id,
            **fields,
        }
        self._add(seconds, json.dumps(entry, separators=(",", ":")))

    def error(self, code: str, seconds: float, meeting_id: str | None = None) -> None:
        """エラーログを 1 行足す。"""
        entry = {
            "timestamp": moment(seconds),
            "log_type": "error",
            "level": "error",
            "error_code": code,
            "component": "meetings.session",
            "meeting_id": meeting_id,
        }
        self._add(seconds, json.dumps(entry, separators=(",", ":")))

    def runtime(self, message: str, seconds: float) -> None:
        """runtime のログを 1 行足す。"""
        entry = {
            "timestamp": moment(seconds),
            "log_type": "runtime",
            "level": "info",
            "logger": "uvicorn.error",
            "message": message,
        }
        self._add(seconds, json.dumps(entry, separators=(",", ":")))

    # --- 会議 -----------------------------------------------------------------------

    def meeting_started(self, meeting_id: str, seconds: float) -> None:
        self.processing("meeting_started", seconds, meeting_id)

    def meeting_ended(
        self,
        meeting_id: str,
        seconds: float,
        *,
        started: float = 0.0,
        item_count: int | None = None,
    ) -> None:
        """会議の終了。会議の長さは、会議の開始（started）からの秒数。"""
        self.processing(
            "meeting_ended",
            seconds,
            meeting_id,
            duration_ms=(seconds - started) * 1000,
            item_count=item_count,
        )

    def meeting_interrupted(
        self,
        meeting_id: str,
        seconds: float,
        *,
        started: float = 0.0,
        item_count: int | None = None,
    ) -> None:
        self.processing(
            "meeting_interrupted",
            seconds,
            meeting_id,
            duration_ms=(seconds - started) * 1000,
            item_count=item_count,
        )

    def subtitle(
        self,
        meeting_id: str,
        *,
        sent: float,
        delay: float,
        received: float | None = None,
        **fields: object,
    ) -> None:
        """字幕を画面へ送った記録。delay は秒。received を省くと、sent - delay。"""
        arrival = sent - delay if received is None else received
        self.processing(
            "subtitle_sent",
            sent,
            meeting_id,
            trace_id=f"u{len(self._rows)}",
            duration_ms=delay * 1000,
            received_at=moment(arrival),
            sent_at=moment(sent),
            **fields,
        )

    def steady_subtitles(
        self,
        meeting_id: str,
        *,
        start: float,
        stop: float,
        every: float = 5.0,
        delay: float = 4.0,
    ) -> None:
        """start から stop まで、every 秒ごとに、同じ遅れの字幕を送る。"""
        sent = start
        while sent <= stop:
            self.subtitle(meeting_id, sent=sent, delay=delay)
            sent += every

    # --- 作成ジョブ -------------------------------------------------------------------

    def job(
        self,
        kind: str,
        meeting_id: str,
        trace_id: str,
        *,
        accepted: float,
        started: float | None = None,
        finished: float | None = None,
        stops: list[tuple[str, float, float | None]] | None = None,
        status: str = "succeeded",
        wait: float = 0.0,
        startup: float | None = None,
        load: float | None = None,
    ) -> None:
        """作成ジョブの記録。

        受け付け（accepted）・作り始め（started）・終了（finished）に、途中で作るのをやめた記録
        （stops: [("job_postponed" か "job_yielded", やめた時刻, 再開した時刻か None), ...]）を
        足す。作成時間は、受け付けから終了まで。
        """
        common = {"trace_id": trace_id, "job_type": kind}
        self.processing(
            "job_accepted", accepted, meeting_id, job_status="queued", duration_ms=0, **common
        )
        if started is not None:
            self.processing("job_started", started, meeting_id, job_status="running", **common)
        for stop_type, stopped, resumed in stops or []:
            self.processing(stop_type, stopped, meeting_id, job_status="queued", **common)
            if resumed is not None:
                self.processing("job_resumed", resumed, meeting_id, job_status="running", **common)
        if finished is not None:
            fields: dict[str, object] = {
                "duration_ms": (finished - accepted) * 1000,
                "wait_ms": wait * 1000,
                "job_status": status,
                **common,
            }
            if startup is not None:
                fields["startup_ms"] = startup * 1000
            if load is not None:
                fields["load_ms"] = load * 1000
            self.processing("job_finished", finished, meeting_id, **fields)

    def memory(
        self,
        meeting_id: str,
        seconds: float,
        trigger: str,
        rows: dict[str, float],
        *,
        trace_id: str | None = None,
        job_type: str | None = None,
    ) -> None:
        """プロセスごとのメモリの使用量。rows は、役割ごとの常駐メモリ（MB）。"""
        for role, megabytes in rows.items():
            self.processing(
                "process_memory",
                seconds,
                meeting_id,
                trace_id=trace_id or f"m{trigger}",
                memory_trigger=trigger,
                process_role=role,
                memory_mb=megabytes,
                peak_memory_mb=megabytes + 10,
                job_type=job_type,
            )

    def recovery(
        self, seconds: float, *, interrupted: int = 0, summary_failed: int = 0, unrecovered: int = 0
    ) -> None:
        """起動時の復旧の記録。"""
        self.processing(
            "startup_recovery",
            seconds,
            None,
            interrupted_count=interrupted,
            summary_failed_count=summary_failed,
            unrecovered_count=unrecovered,
        )
