"""2 時間連続の動作の判定と、中断の原因の見分け。

目標（要件の性能の目標。仮置き）: 2 時間のあいだ字幕が途切れず、遅れが 10 秒以内を保ち、終了後に
要約ができる。次の 3 つの条件で判定する。

1. 字幕が途切れないこと
2. 字幕の遅れが目標に届くこと（`delay_judgement` の判定。除く区間の規則で判定する）
3. 終了後に要約ができること

規則（基本設計書の非機能要件設計書「字幕の遅れの判定から除く区間」）
- アプリ側の原因（アプリが止まる・通訳ワーカーを起動し直せない）で中断した測定は、「字幕が途切れた」
  として目標に届かないと判定する。
- 利用者の操作（ブラウザーを閉じるなど）で中断した場合は、測り直す。
- 原因は、処理ログの中断（meeting_interrupted）と、起動時の復旧の記録（startup_recovery）、
  エラーログで見分ける。

見分け方（上から順に当てはめる）
1. 会議の中断に、エラー SYSTEM_INTERPRETER_UNAVAILABLE が付く → アプリ側
   （通訳ワーカーを起動し直せなかった）
2. 会議の開始から中断までの間に、uvicorn の「Shutting down」がある → アプリ側（アプリが止まった）
3. 中断の記録があり、上のどちらも無い → 利用者の操作（画面との接続が切れた）
4. 終了も中断の記録も無く、その後の起動時の復旧が、中断にした会議を 1 件以上数えた
   → アプリ側（アプリが突然止まった）
5. 終了も中断の記録も無く、復旧の記録も無い → 判定できない（測定が続いている、またはログが
   途中で終わっている）

字幕が途切れないこと（条件 1）は、次の 3 つがどれも無いことで判定する。
- 通訳ワーカーの起動し直し（interpreter_restarting）
- 字幕の保存の失敗（SUBTITLE_SAVE_FAILED）
- 字幕の間隔が、基準（仮置き。既定 3 分）を超えた箇所。音声の取り込みを止めていた間は数えない。
  音声が流れていたのに字幕が出なかったかは、利用者に確かめる。音声が無かったと分かったときは、
  基準を変えて集計し直す。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from .delay_judgement import (
    ENDED,
    INTERRUPTED,
    RESULT_NG,
    RESULT_OK,
    RESULT_REDO,
    DelayJudgement,
    gap_seconds,
    stopped_spans,
)
from .log_reader import JobRecord, MeetingStats, ReadResult

# 2 時間連続の動作を測る、会議の長さ（秒）。
REQUIRED_SECONDS: Final = 2 * 3600.0
# 字幕の間隔の基準（秒）。仮置き。これを超えて字幕が 1 件も出ない箇所を、途切れた疑いとして数える。
DEFAULT_GAP_SECONDS: Final = 180.0

CAUSE_APP: Final = "app"
CAUSE_USER: Final = "user"
CAUSE_UNKNOWN: Final = "unknown"

WORKER_UNAVAILABLE_ERROR: Final = "SYSTEM_INTERPRETER_UNAVAILABLE"
SUBTITLE_SAVE_FAILED_ERROR: Final = "SUBTITLE_SAVE_FAILED"
SUMMARY_JOB: Final = "summary"


@dataclass(frozen=True)
class Interruption:
    """中断の原因。"""

    # app（アプリ側）・user（利用者の操作）・unknown（判定できない）。
    cause: str
    # 画面に出す原因の説明。
    description: str


@dataclass(frozen=True)
class Condition:
    """2 時間連続の動作の条件 1 つの結果。"""

    name: str
    result: str
    detail: str


@dataclass(frozen=True)
class SubtitleGap:
    """字幕の間隔が基準を超えた箇所。日時はエポック秒。"""

    start_s: float
    end_s: float
    seconds: float


@dataclass(frozen=True)
class ContinuityJudgement:
    """2 時間連続の動作の判定。"""

    result: str
    reasons: tuple[str, ...]
    conditions: tuple[Condition, ...]
    interruption: Interruption | None
    # 会議の長さ（秒）。終了の記録が無ければ None。
    duration_s: float | None
    gap_limit_s: float
    gaps: tuple[SubtitleGap, ...]
    restart_count: int
    save_failure_count: int
    longest_gap_s: float | None


def classify_interruption(meeting: MeetingStats, result: ReadResult) -> Interruption | None:
    """会議の中断の原因を見分ける。終了で終わった会議は None。"""
    if meeting.outcome == ENDED:
        return None
    codes = {error.code for error in meeting.errors}
    if meeting.outcome == INTERRUPTED:
        return _classify_recorded_interruption(meeting, result, codes)
    return _classify_missing_end(meeting, result)


def _classify_recorded_interruption(
    meeting: MeetingStats, result: ReadResult, codes: set[str]
) -> Interruption:
    """中断の記録がある会議の原因。"""
    if WORKER_UNAVAILABLE_ERROR in codes:
        return Interruption(
            CAUSE_APP,
            "通訳ワーカーを起動し直せなかったため、アプリが会議を中断しました"
            f"（エラー {WORKER_UNAVAILABLE_ERROR}）",
        )
    started, ended = meeting.started_s, meeting.ended_s
    if (
        started is not None
        and ended is not None
        and any(started <= at <= ended for at in result.shutdown_times)
    ):
        return Interruption(
            CAUSE_APP,
            "アプリが止まったため、会議が中断しました"
            "（コンテナの停止の知らせが、会議の中断の直前にあります）",
        )
    if meeting.audio_connect_timeout:
        return Interruption(
            CAUSE_USER,
            "音声の取り込みが始まらないまま、待ち時間が過ぎました"
            "（共有の確認に答えなかった、ブラウザーを閉じた、など）",
        )
    return Interruption(
        CAUSE_USER,
        "画面との接続が切れて、会議が中断しました（ブラウザーを閉じた、ネットワークが切れた、など）",
    )


def _classify_missing_end(meeting: MeetingStats, result: ReadResult) -> Interruption:
    """終了も中断の記録も無い会議の原因。次の起動時の復旧の記録で見分ける。"""
    started = meeting.started_s
    if started is not None and any(
        recovery.at_s is not None and recovery.at_s >= started and recovery.interrupted_count >= 1
        for recovery in result.recoveries
    ):
        return Interruption(
            CAUSE_APP,
            "アプリが突然止まりました（次の起動の復旧が、途中だった会議を中断にしました）",
        )
    return Interruption(
        CAUSE_UNKNOWN,
        "会議の終了も中断の記録もなく、起動時の復旧の記録もありません"
        "（測定が続いている、またはログが途中で終わっています）",
    )


def find_gaps(meeting: MeetingStats, gap_limit_s: float) -> tuple[list[SubtitleGap], float | None]:
    """字幕の間隔が基準を超えた箇所と、字幕の間隔の最大（秒）。

    隣り合う字幕の間隔を見る（最初の字幕までと、最後の字幕から会議の終了までは見ない。
    最初の字幕までは、会議開始時の待ち時間で判定する）。取り込みを止めていた間は数えない。
    """
    sent = sorted(
        subtitle.sent_s
        for subtitle in meeting.subtitles
        if subtitle.sent_s is not None and subtitle.delay_ms is not None
    )
    stopped = stopped_spans(meeting)
    gaps: list[SubtitleGap] = []
    longest: float | None = None
    for previous, current in zip(sent, sent[1:], strict=False):
        seconds = gap_seconds(previous, current, stopped)
        longest = seconds if longest is None else max(longest, seconds)
        if seconds > gap_limit_s:
            gaps.append(SubtitleGap(previous, current, seconds))
    return gaps, longest


def judge_continuity(
    meeting: MeetingStats,
    result: ReadResult,
    delay: DelayJudgement,
    jobs: Iterable[JobRecord],
    *,
    gap_limit_s: float = DEFAULT_GAP_SECONDS,
    required_seconds: float = REQUIRED_SECONDS,
) -> ContinuityJudgement:
    """2 時間連続の動作を、3 つの条件で判定する。

    優先順位: アプリ側の原因の中断（目標に届かない）→ 利用者の操作などの中断（測り直し）→
    会議が 2 時間に満たない（測り直し）→ 条件に届かないものがある（目標に届かない）→
    条件が判定できないものがある（測り直し）→ 目標に届いた。
    """
    interruption = classify_interruption(meeting, result)
    gaps, longest = find_gaps(meeting, gap_limit_s)
    restarts = len(meeting.restart_times)
    save_failures = sum(1 for error in meeting.errors if error.code == SUBTITLE_SAVE_FAILED_ERROR)
    conditions = (
        _subtitle_condition(interruption, restarts, save_failures, gaps, gap_limit_s, longest),
        _delay_condition(delay),
        _summary_condition(meeting, jobs),
    )
    duration = None if meeting.duration_ms is None else meeting.duration_ms / 1000
    reasons: list[str] = []
    if interruption is not None and interruption.cause == CAUSE_APP:
        verdict = RESULT_NG
        reasons.append(f"字幕が途切れました。{interruption.description}")
    elif interruption is not None:
        verdict = RESULT_REDO
        reasons.append(interruption.description)
        if interruption.cause == CAUSE_USER:
            reasons.append("利用者の操作による中断のため、測り直します")
    elif duration is None or duration < required_seconds:
        verdict = RESULT_REDO
        reasons.append(
            "会議の長さが 2 時間に満たないため、2 時間連続の動作は判定できません"
            f"（{_hm(duration)}）"
        )
    elif any(c.result == RESULT_NG for c in conditions):
        verdict = RESULT_NG
        reasons.extend(f"{c.name}: {c.detail}" for c in conditions if c.result == RESULT_NG)
    elif any(c.result == RESULT_REDO for c in conditions):
        verdict = RESULT_REDO
        reasons.extend(f"{c.name}: {c.detail}" for c in conditions if c.result == RESULT_REDO)
    else:
        verdict = RESULT_OK
    return ContinuityJudgement(
        result=verdict,
        reasons=tuple(reasons),
        conditions=conditions,
        interruption=interruption,
        duration_s=duration,
        gap_limit_s=gap_limit_s,
        gaps=tuple(gaps),
        restart_count=restarts,
        save_failure_count=save_failures,
        longest_gap_s=longest,
    )


def _hm(seconds: float | None) -> str:
    """会議の長さの文字列。「1 時間 30 分」の形。"""
    if seconds is None:
        return "長さは不明です"
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    return f"{hours} 時間 {rest // 60} 分"


def _subtitle_condition(
    interruption: Interruption | None,
    restarts: int,
    save_failures: int,
    gaps: list[SubtitleGap],
    gap_limit_s: float,
    longest: float | None,
) -> Condition:
    """条件 1: 字幕が途切れないこと。"""
    name = "字幕が途切れない"
    if interruption is not None and interruption.cause == CAUSE_APP:
        return Condition(name, RESULT_NG, f"字幕が途切れました。{interruption.description}")
    if interruption is not None:
        return Condition(name, RESULT_REDO, "会議が中断したため、判定できません")
    problems = []
    if restarts:
        problems.append(f"通訳ワーカーの起動し直しが {restarts} 回ありました")
    if save_failures:
        problems.append(f"字幕の保存の失敗が {save_failures} 件ありました")
    if gaps:
        problems.append(
            f"字幕が {gap_limit_s:g} 秒を超えて出ない箇所が {len(gaps)} か所ありました"
            f"（最長 {max(g.seconds for g in gaps):.0f} 秒。"
            "その間、音声が流れていたかを確かめます）"
        )
    if problems:
        return Condition(name, RESULT_NG, "。".join(problems))
    shown = "—" if longest is None else f"{longest:.1f} 秒"
    return Condition(
        name,
        RESULT_OK,
        f"起動し直し 0 回・保存の失敗 0 件。字幕の間隔の最大は {shown}（基準 {gap_limit_s:g} 秒）",
    )


def _delay_condition(delay: DelayJudgement) -> Condition:
    """条件 2: 字幕の遅れが目標に届くこと（字幕の遅れの判定と同じ）。"""
    name = "字幕の遅れが目標に届く"
    detail = "、".join(delay.reasons) if delay.reasons else "除く区間の規則で、すべて目標以内でした"
    return Condition(name, delay.result, detail)


def _summary_condition(meeting: MeetingStats, jobs: Iterable[JobRecord]) -> Condition:
    """条件 3: 終了後に要約ができること。"""
    name = "終了後に要約ができる"
    ended = meeting.ended_s
    summaries = sorted(
        (
            job
            for job in jobs
            if job.meeting_id == meeting.meeting_id
            and job.kind == SUMMARY_JOB
            and job.accepted_s is not None
            and (ended is None or job.accepted_s >= ended)
        ),
        key=lambda job: job.accepted_s or 0.0,
    )
    if meeting.outcome != ENDED:
        return Condition(name, RESULT_REDO, "会議が終了していないため、判定できません")
    if not summaries:
        return Condition(
            name,
            RESULT_REDO,
            "要約の作成の記録がありません（測定が終わっていないか、ログが欠けています）",
        )
    first = summaries[0]
    if first.finished_s is None:
        return Condition(name, RESULT_REDO, "要約の作成の終わりの記録がありません")
    if first.status == "succeeded":
        return Condition(name, RESULT_OK, "会議の終了で受け付けた要約が、できました")
    return Condition(name, RESULT_NG, "会議の終了で受け付けた要約が、失敗しました")
