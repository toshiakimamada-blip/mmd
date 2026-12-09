"""コンテナのログ（docker logs の出力）を読み、集計と判定の元になる値を集める。

読むのは、JSON 1 行のログ 3 種類のうち、次の記録。
- 処理ログ（`log_type` が `processing`）: 会議の開始・終了・中断、字幕を画面へ送った時点、
  作成ジョブ、プロセスごとのメモリの使用量、通訳ワーカーの起動し直し、音声の取り込みの停止と再開、
  起動時の復旧
- エラーログ（`error`）: エラーコードと、会議番号。中断の原因を見分けるために使う
- runtime（`runtime`）: uvicorn の「Shutting down」と「Started server process」。アプリが止まった
  ことを見分けるために使う

接続ログと、それ以外の JSON の行・JSON でない行（起動の知らせ、部品の警告など）は読み飛ばす。
`docker logs -t` が付ける行頭の日時も読み飛ばす。会議の内容（字幕・要約・質問の本文）は、
アプリがログへ出さないため、ここにも入らない。
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

from .values import moment, number, text

# 合計に数えるプロセス。コンテナ全体は、ファイルのキャッシュを含むため、合計に入れない。
PROCESS_ROLES: Final = (
    "app_server",
    "interpreter_worker",
    "generation_worker",
    "conversion_process",
)

# 段ごとの所要時間の項目。(ログの項目名, 表の見出し)。
STAGES: Final = (
    ("audio_ms", "区切りの長さ"),
    ("wait_ms", "待ち"),
    ("transcribe_ms", "文字起こし"),
    ("translate_ms", "翻訳"),
    ("save_notify_ms", "保存と通知"),
)

# 作成ジョブの記録の種類。
JOB_ACCEPTED: Final = "job_accepted"
JOB_STARTED: Final = "job_started"
JOB_RESUMED: Final = "job_resumed"
JOB_YIELDED: Final = "job_yielded"
JOB_POSTPONED: Final = "job_postponed"
JOB_FINISHED: Final = "job_finished"
JOB_EVENTS: Final = (
    JOB_ACCEPTED,
    JOB_STARTED,
    JOB_RESUMED,
    JOB_YIELDED,
    JOB_POSTPONED,
    JOB_FINISHED,
)
# 生成ワーカーが、その作成ジョブを作り始めた記録と、作るのをやめた記録。
JOB_RUN_STARTS: Final = (JOB_STARTED, JOB_RESUMED)
JOB_RUN_STOPS: Final = (JOB_YIELDED, JOB_POSTPONED, JOB_FINISHED)

# 読む runtime の文面。uvicorn が出す固定の文。
SHUTTING_DOWN_MESSAGE: Final = "Shutting down"
SERVER_STARTED_PREFIX: Final = "Started server process"

READ_LOG_TYPES: Final = ("processing", "error", "runtime")


@dataclass
class MemoryRow:
    """メモリの使用量の記録 1 行（プロセス 1 つ）。"""

    role: str
    resident_mb: float | None
    peak_mb: float | None


@dataclass
class MemorySnapshot:
    """同じ時点（会議の終了・作成ジョブの終了など）に取った、プロセスごとの使用量。"""

    trigger: str
    job_type: str | None
    trace_id: str | None
    rows: list[MemoryRow] = field(default_factory=list)
    # 記録した日時（エポック秒）。まとまりの最初の行の日時。
    at_s: float | None = None

    def total_resident_mb(self) -> float | None:
        """4 つのプロセスの常駐メモリの合計。1 つも無ければ None。"""
        values = [
            row.resident_mb
            for row in self.rows
            if row.role in PROCESS_ROLES and row.resident_mb is not None
        ]
        return sum(values) if values else None

    def roles(self) -> frozenset[str]:
        """動いていたプロセス（コンテナ全体を除く）の役割。"""
        return frozenset(row.role for row in self.rows if row.role in PROCESS_ROLES)


@dataclass(frozen=True)
class SubtitleRecord:
    """字幕を画面へ送った記録（subtitle_sent）1 件。日時はエポック秒。"""

    # 先頭の音声が届いた日時。無ければ None。
    received_s: float | None
    # 字幕を画面へ送った日時。字幕が区間の内か外かは、この日時で決める。無ければ None。
    sent_s: float | None
    # 字幕の遅れ（ミリ秒）。単調増加時計の差。無ければ None。
    delay_ms: float | None
    # 段ごとの時間（ミリ秒）。
    wait_ms: float | None = None
    transcribe_ms: float | None = None
    translate_ms: float | None = None


@dataclass(frozen=True)
class ErrorRecord:
    """エラーログ 1 件。"""

    code: str
    at_s: float | None


@dataclass
class JobRecord:
    """作成ジョブ 1 件の記録。処理の識別子（trace_id）で、ジョブの記録をまとめる。"""

    trace_id: str
    meeting_id: str | None = None
    # 種類。summary か questions。
    kind: str | None = None
    # 記録の種類と日時（エポック秒）。ログに出た順。
    events: list[tuple[str, float]] = field(default_factory=list)
    # 終了の記録の値。
    status: str | None = None
    duration_ms: float | None = None
    wait_ms: float | None = None
    startup_ms: float | None = None
    load_ms: float | None = None

    def first_at(self, process_type: str) -> float | None:
        """その種類の記録が、最初に出た日時。無ければ None。"""
        return next((at for kind, at in self.events if kind == process_type), None)

    @property
    def accepted_s(self) -> float | None:
        """受け付けた日時。"""
        return self.first_at(JOB_ACCEPTED)

    @property
    def finished_s(self) -> float | None:
        """終了した日時（成功も失敗も）。終わりの記録が無ければ None。"""
        return self.first_at(JOB_FINISHED)

    def run_spans(self) -> list[tuple[float, float | None]]:
        """生成ワーカーが作っていた期間。(始まり, 終わり)。終わりの記録が無ければ終わりは None。

        始まり（job_started・job_resumed）から、次の終わり（job_yielded・job_postponed・
        job_finished）まで。
        """
        spans: list[tuple[float, float | None]] = []
        opened: float | None = None
        for kind, at in self.events:
            if kind in JOB_RUN_STARTS:
                if opened is not None:
                    spans.append((opened, None))
                opened = at
            elif kind in JOB_RUN_STOPS and opened is not None:
                spans.append((opened, at))
                opened = None
        if opened is not None:
            spans.append((opened, None))
        return spans


@dataclass(frozen=True)
class RecoveryRecord:
    """起動時の復旧の記録（startup_recovery）1 件。"""

    at_s: float | None
    interrupted_count: int
    summary_failed_count: int
    unrecovered_count: int


@dataclass
class MeetingStats:
    """会議 1 件ぶんの集計の元になる値。"""

    meeting_id: str
    started_at: str | None = None
    # 会議の終わり方。meeting_ended か meeting_interrupted。終わりの記録が無ければ None。
    outcome: str | None = None
    duration_ms: float | None = None
    # 字幕の遅れ（ミリ秒）。subtitle_sent の duration_ms。
    delays_ms: list[float] = field(default_factory=list)
    subtitle_count: int = 0
    first_subtitle_ms: float | None = None
    # 段ごとの所要時間（ミリ秒）。項目名ごと。
    stages_ms: dict[str, list[float]] = field(default_factory=dict)
    snapshots: list[MemorySnapshot] = field(default_factory=list)
    # 判定の元になる値。日時はエポック秒。
    started_s: float | None = None
    # 会議の終了（または中断）の記録の日時。終了は、届いている音声を最後まで字幕にした時点。
    ended_s: float | None = None
    # 会議の記録が持つ字幕の件数（終了・中断の記録の item_count）。
    recorded_subtitle_count: int | None = None
    subtitles: list[SubtitleRecord] = field(default_factory=list)
    # 通訳ワーカーを起動し直した日時。
    restart_times: list[float] = field(default_factory=list)
    # 音声の取り込みの停止と再開。(日時, stopped か resumed)。
    capture_events: list[tuple[float, str]] = field(default_factory=list)
    errors: list[ErrorRecord] = field(default_factory=list)
    audio_connect_timeout: bool = False
    # 画面へ送った日時か、遅れの値が読めず、判定に使えなかった字幕の行の数。黙って外すと、遅れが
    # 大きい字幕を見落とすため、数えて、判定を測り直しにする。
    unusable_subtitle_count: int = 0


@dataclass
class ReadResult:
    """ログを読んだ結果。"""

    meetings: dict[str, MeetingStats] = field(default_factory=dict)
    lines: int = 0
    processing_lines: int = 0
    # 作成ジョブ。処理の識別子ごと。会議番号で絞り込んでも、すべてのジョブを持つ
    # （ほかの会議の要約や、別の会議の質問が、この会議の字幕に影響するため）。
    jobs: dict[str, JobRecord] = field(default_factory=dict)
    recoveries: list[RecoveryRecord] = field(default_factory=list)
    # uvicorn の「Shutting down」（アプリの停止の始まり）と、
    # 「Started server process」（起動）の日時。
    shutdown_times: list[float] = field(default_factory=list)
    server_start_times: list[float] = field(default_factory=list)
    # 会議に結びつかないエラーログも含む、すべてのエラーログ。
    errors: list[ErrorRecord] = field(default_factory=list)
    # 日時の無い、または読めない字幕の件数（判定に使えない）。
    unusable_subtitles: int = 0


def _candidates(line: str) -> list[str]:
    """行から、JSON として読む候補を取り出す。

    行全体が JSON ならそれを読む。そうでなければ、最初の「{」から読み直す（`docker logs -t` が
    行頭に付ける日時を飛ばすため）。
    """
    stripped = line.strip()
    candidates = [stripped]
    brace = stripped.find("{")
    if brace > 0:
        candidates.append(stripped[brace:])
    return candidates


def parse_entry(line: str) -> dict[str, object] | None:
    """ログの 1 行から、処理ログ・エラーログ・runtime の記録を取り出す。それ以外は None。

    JSON でない行、JSON でも辞書でない行、読む種類に当たらない行（接続ログなど）は、読み飛ばす。
    """
    for candidate in _candidates(line):
        if not candidate.startswith("{"):
            continue
        try:
            value = json.loads(candidate)
        except (ValueError, RecursionError):
            # 壊れた JSON は ValueError、深く入れ子になった配列は RecursionError。どちらも飛ばす。
            continue
        if isinstance(value, dict) and value.get("log_type") in READ_LOG_TYPES:
            return value
    return None


def parse_line(line: str) -> dict[str, object] | None:
    """ログの 1 行から、処理ログを取り出す。処理ログでなければ None。"""
    entry = parse_entry(line)
    if entry is not None and entry.get("log_type") == "processing":
        return entry
    return None


def read_logs(lines: Iterable[str], meeting_ids: frozenset[str] | None = None) -> ReadResult:
    """ログの行を順に読み、会議ごとの値を集める。

    Args:
        lines: ログの行。
        meeting_ids: 集計する会議番号。None なら、すべての会議。作成ジョブ・起動時の復旧・
            runtime は、会議番号に関わらず集める。
    """
    result = ReadResult()
    # 直前の、メモリの記録の行がつくる使用量のまとまり。同じ時点の行を 1 つにまとめる。
    open_snapshot: dict[str, MemorySnapshot] = {}
    for line in lines:
        result.lines += 1
        entry = parse_entry(line)
        if entry is None:
            continue
        log_type = entry.get("log_type")
        if log_type == "runtime":
            _add_runtime(result, entry)
        elif log_type == "error":
            _add_error(result, entry, meeting_ids)
        else:
            result.processing_lines += 1
            _add_processing(result, entry, meeting_ids, open_snapshot)
    return result


def _add_runtime(result: ReadResult, entry: dict[str, object]) -> None:
    """runtime の記録から、アプリの停止と起動の日時を集める。"""
    message = text(entry.get("message"))
    at = moment(entry.get("timestamp"))
    if message is None or at is None:
        return
    if message == SHUTTING_DOWN_MESSAGE:
        result.shutdown_times.append(at)
    elif message.startswith(SERVER_STARTED_PREFIX):
        result.server_start_times.append(at)


def _add_error(
    result: ReadResult, entry: dict[str, object], meeting_ids: frozenset[str] | None
) -> None:
    """エラーログを、すべてのエラーと、会議のエラーへ足す。"""
    code = text(entry.get("error_code"))
    if code is None:
        return
    record = ErrorRecord(code, moment(entry.get("timestamp")))
    result.errors.append(record)
    meeting_id = text(entry.get("meeting_id"))
    if meeting_id is None or (meeting_ids is not None and meeting_id not in meeting_ids):
        return
    result.meetings.setdefault(meeting_id, MeetingStats(meeting_id)).errors.append(record)


def _add_processing(
    result: ReadResult,
    entry: dict[str, object],
    meeting_ids: frozenset[str] | None,
    open_snapshot: dict[str, MemorySnapshot],
) -> None:
    """処理ログ 1 行を、会議・作成ジョブ・起動時の復旧の集計へ足す。"""
    kind = text(entry.get("process_type"))
    if kind in JOB_EVENTS:
        _add_job_event(result, entry, kind)
    elif kind == "startup_recovery":
        result.recoveries.append(
            RecoveryRecord(
                at_s=moment(entry.get("timestamp")),
                interrupted_count=_count(entry.get("interrupted_count")),
                summary_failed_count=_count(entry.get("summary_failed_count")),
                unrecovered_count=_count(entry.get("unrecovered_count")),
            )
        )
    meeting_id = text(entry.get("meeting_id"))
    if meeting_id is None or (meeting_ids is not None and meeting_id not in meeting_ids):
        return
    meeting = result.meetings.setdefault(meeting_id, MeetingStats(meeting_id))
    at = moment(entry.get("timestamp"))
    if kind == "meeting_started":
        meeting.started_at = text(entry.get("timestamp"))
        meeting.started_s = at
    elif kind in ("meeting_ended", "meeting_interrupted"):
        meeting.outcome = kind
        meeting.duration_ms = number(entry.get("duration_ms"))
        meeting.ended_s = at
        count = number(entry.get("item_count"))
        meeting.recorded_subtitle_count = None if count is None else int(count)
    elif kind == "subtitle_sent":
        _add_subtitle(result, meeting, entry)
    elif kind == "process_memory":
        _add_memory(meeting, entry, open_snapshot, at)
    elif kind == "interpreter_restarting" and at is not None:
        meeting.restart_times.append(at)
    elif kind in ("capture_stopped", "capture_resumed") and at is not None:
        meeting.capture_events.append((at, kind.removeprefix("capture_")))
    elif kind == "audio_connect_timeout":
        meeting.audio_connect_timeout = True


def _count(value: object) -> int:
    """件数の値を整数にする。読めない値は 0。"""
    parsed = number(value)
    return 0 if parsed is None or parsed < 0 else int(parsed)


def _add_job_event(result: ReadResult, entry: dict[str, object], kind: str) -> None:
    """作成ジョブの記録を、処理の識別子ごとのジョブへ足す。"""
    trace_id = text(entry.get("trace_id"))
    if trace_id is None:
        return
    job = result.jobs.setdefault(trace_id, JobRecord(trace_id))
    job.meeting_id = job.meeting_id or text(entry.get("meeting_id"))
    job.kind = job.kind or text(entry.get("job_type"))
    at = moment(entry.get("timestamp"))
    if at is not None:
        job.events.append((kind, at))
    if kind == JOB_FINISHED:
        job.status = text(entry.get("job_status"))
        job.duration_ms = number(entry.get("duration_ms"))
        job.wait_ms = number(entry.get("wait_ms"))
        job.startup_ms = number(entry.get("startup_ms"))
        job.load_ms = number(entry.get("load_ms"))


def _add_subtitle(result: ReadResult, meeting: MeetingStats, entry: dict[str, object]) -> None:
    """字幕 1 件の記録（subtitle_sent）を、会議の集計へ足す。"""
    meeting.subtitle_count += 1
    delay = number(entry.get("duration_ms"))
    if delay is not None:
        meeting.delays_ms.append(delay)
    first = number(entry.get("first_subtitle_ms"))
    if first is not None and meeting.first_subtitle_ms is None:
        meeting.first_subtitle_ms = first
    for name, _label in STAGES:
        value = number(entry.get(name))
        if value is not None:
            meeting.stages_ms.setdefault(name, []).append(value)
    sent = moment(entry.get("sent_at"))
    received = moment(entry.get("received_at"))
    if sent is None or delay is None:
        result.unusable_subtitles += 1
        meeting.unusable_subtitle_count += 1
        return
    meeting.subtitles.append(
        SubtitleRecord(
            received_s=received,
            sent_s=sent,
            delay_ms=delay,
            wait_ms=number(entry.get("wait_ms")),
            transcribe_ms=number(entry.get("transcribe_ms")),
            translate_ms=number(entry.get("translate_ms")),
        )
    )


def _add_memory(
    meeting: MeetingStats,
    entry: dict[str, object],
    open_snapshot: dict[str, MemorySnapshot],
    at: float | None,
) -> None:
    """メモリの記録（process_memory）を、同じ時点のまとまりへ足す。

    次のどれかのとき、新しいまとまりにする。会議番号・時点・処理の識別子・作成ジョブの種類が
    直前のまとまりと違うとき。同じ役割の行がすでにあるとき（同じ時点をもう 1 回取ったとき）。
    """
    trigger = text(entry.get("memory_trigger")) or "unknown"
    role = text(entry.get("process_role")) or "unknown"
    job_type = text(entry.get("job_type"))
    trace_id = text(entry.get("trace_id"))
    current = open_snapshot.get(meeting.meeting_id)
    if (
        current is None
        or current.trigger != trigger
        or current.job_type != job_type
        or current.trace_id != trace_id
        or any(row.role == role for row in current.rows)
    ):
        current = MemorySnapshot(trigger, job_type, trace_id, at_s=at)
        open_snapshot[meeting.meeting_id] = current
        meeting.snapshots.append(current)
    current.rows.append(
        MemoryRow(role, number(entry.get("memory_mb")), number(entry.get("peak_memory_mb")))
    )
