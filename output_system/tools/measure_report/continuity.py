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

字幕が途切れないこと（条件 1）は、次のどれも無いことで判定する。
- 通訳ワーカーの起動し直し（interpreter_restarting）
- 会議番号つきのエラーログのうち、音声が字幕にならないもの（BREAKING_ERRORS）: 字幕の保存の失敗・
  文字起こしの失敗（区切りを飛ばす）・通訳ワーカーが応答しない（残りの音声が字幕にならない）・
  通訳ワーカーのエラー・通訳ワーカーが止まった
- 字幕の間隔が基準（仮置き。既定 3 分）を超えた箇所のうち、**音声がたまっていた**もの。間隔のあとの
  字幕の先頭の音声が、間隔の始まり（前の字幕を送った日時）より前に届いていたら、音声がたまって
  いた停滞とみなして、目標に届かないにする。間隔の始まりより後に届いたなら、その間は音声が
  届いていない（無音だった）可能性が高い。この場合は、不合格にせず、「要確認（無音の疑い）」として
  別に出す。最後の字幕から会議の終了までの間も、同じように見る（あとの字幕が無いため、すべて
  「要確認（無音の疑い）」にする）。音声の取り込みを止めていた間は数えない。
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from .constants import (
    DEFAULT_GAP_SECONDS,
    RESULT_NG,
    RESULT_OK,
    RESULT_REDO,
    SUMMARY_JOB,
)
from .delay_judgement import (
    ENDED,
    INTERRUPTED,
    DelayJudgement,
    gap_seconds,
    received_at,
    stopped_spans,
)
from .log_reader import JobRecord, MeetingStats, ReadResult, SubtitleRecord

# 2 時間連続の動作を測る、会議の長さ（秒）。
REQUIRED_SECONDS: Final = 2 * 3600.0
CAUSE_APP: Final = "app"
CAUSE_USER: Final = "user"
CAUSE_UNKNOWN: Final = "unknown"

WORKER_UNAVAILABLE_ERROR: Final = "SYSTEM_INTERPRETER_UNAVAILABLE"

# 会議番号つきで出ていたら、「字幕が途切れない」を目標に届かないにする、エラーコード。
# どれも、届いた音声が、字幕にならない（落ちる）ことを表す。字幕を落とさないエラー
# （SUBTITLE_TRANSLATION_FAILED は、日本語訳が空の字幕を保存して続ける）は、入れない。
BREAKING_ERRORS: Final = {
    "SUBTITLE_SAVE_FAILED": "字幕の保存に失敗し、その字幕を画面へ送らなかった",
    "SUBTITLE_TRANSCRIPTION_FAILED": "文字起こしに失敗し、発話の区切りを飛ばした",
    "SYSTEM_INTERPRETER_NOT_RESPONDING": "通訳ワーカーが応答せず、残りの音声が字幕にならなかった",
    "SYSTEM_INTERPRETER_FAILED": "通訳ワーカーがエラーを返した",
    "SYSTEM_INTERPRETER_EXITED": "通訳ワーカーが、頼んでいないのに止まった",
}

# 間隔の種類。
GAP_STALL: Final = "stall"
GAP_QUIET: Final = "quiet"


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
    # stall: 音声がたまっていた（目標に届かない）。quiet: 無音の疑い（要確認。判定は変えない）。
    kind: str = GAP_STALL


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
    # 音声がたまっていた箇所（目標に届かない）と、無音の疑いの箇所（要確認）。
    gaps: tuple[SubtitleGap, ...]
    quiet_gaps: tuple[SubtitleGap, ...]
    restart_count: int
    # この会議のエラーログの、コードごとの件数（コードの昇順）。
    error_counts: tuple[tuple[str, int], ...]
    longest_gap_s: float | None
    # 手順の抜けの注記（字幕の遅れの判定と同じ。判定は変えない）。
    notes: tuple[str, ...] = ()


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
    """終了も中断の記録も無い会議の原因。次の起動時の復旧の記録と、アプリの停止の知らせで見分ける。"""
    started = meeting.started_s
    if started is not None and any(
        recovery.at_s is not None and recovery.at_s >= started and recovery.interrupted_count >= 1
        for recovery in result.recoveries
    ):
        return Interruption(
            CAUSE_APP,
            "アプリが突然止まりました（次の起動の復旧が、途中だった会議を中断にしました）",
        )
    if started is not None and any(at >= started for at in result.shutdown_times):
        return Interruption(
            CAUSE_APP,
            "アプリが止まったとみなします（会議の開始のあとに、アプリの停止の知らせがあります。"
            "起動時の復旧の記録は、まだありません）",
        )
    return Interruption(
        CAUSE_UNKNOWN,
        "会議の終了も中断の記録もなく、起動時の復旧の記録もありません"
        "（測定が続いている、またはログが途中で終わっています）",
    )


def find_gaps(
    meeting: MeetingStats, gap_limit_s: float
) -> tuple[list[SubtitleGap], list[SubtitleGap], float | None]:
    """字幕の間隔が基準を超えた箇所を、音声がたまっていたものと、無音の疑いのものに分ける。

    隣り合う字幕の間隔を見る。除く区間の中も、見る（除く区間でも、字幕が途切れないことは確かめる）。
    最後の字幕から会議の終了までの間も、見る。最初の字幕までは、会議開始時の待ち時間で判定する。
    取り込みを止めていた間は数えない。

    - 間隔のあとの字幕の、先頭の音声が届いた日時が、間隔の始まり（前の字幕を送った日時）より前:
      音声がたまっていた（stall）
    - 届いた日時が、間隔の始まり以後: 間隔の間は、音声が届いていない。無音の疑い（quiet）
    - 最後の字幕から会議の終了まで: あとの字幕が無いため、無音の疑い（quiet）

    Returns:
        音声がたまっていた箇所、無音の疑いの箇所、隣り合う字幕の間隔の最大（秒。最後の字幕から
        会議の終了までは含めない。間隔が無ければ None）。
    """
    records: list[SubtitleRecord] = sorted(
        (
            subtitle
            for subtitle in meeting.subtitles
            if subtitle.sent_s is not None and subtitle.delay_ms is not None
        ),
        key=lambda subtitle: subtitle.sent_s or 0.0,
    )
    stopped = stopped_spans(meeting)
    stalls: list[SubtitleGap] = []
    quiet: list[SubtitleGap] = []
    longest: float | None = None
    for previous, current in zip(records, records[1:], strict=False):
        assert previous.sent_s is not None and current.sent_s is not None
        seconds = gap_seconds(previous.sent_s, current.sent_s, stopped)
        longest = seconds if longest is None else max(longest, seconds)
        if seconds <= gap_limit_s:
            continue
        arrival = received_at(current)
        kind = GAP_STALL if arrival is not None and arrival < previous.sent_s else GAP_QUIET
        gap = SubtitleGap(previous.sent_s, current.sent_s, seconds, kind)
        (stalls if kind == GAP_STALL else quiet).append(gap)
    last = records[-1].sent_s if records else None
    if last is not None and meeting.outcome == ENDED and meeting.ended_s is not None:
        tail = gap_seconds(last, meeting.ended_s, stopped)
        if tail > gap_limit_s:
            quiet.append(SubtitleGap(last, meeting.ended_s, tail, GAP_QUIET))
    return stalls, quiet, longest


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
    gaps, quiet_gaps, longest = find_gaps(meeting, gap_limit_s)
    restarts = len(meeting.restart_times)
    error_counts = tuple(sorted(Counter(error.code for error in meeting.errors).items()))
    breaking = {code: count for code, count in error_counts if code in BREAKING_ERRORS}
    conditions = (
        _subtitle_condition(
            interruption, restarts, breaking, gaps, quiet_gaps, gap_limit_s, longest
        ),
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
        quiet_gaps=tuple(quiet_gaps),
        restart_count=restarts,
        error_counts=error_counts,
        longest_gap_s=longest,
        notes=delay.notes,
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
    breaking: dict[str, int],
    gaps: list[SubtitleGap],
    quiet_gaps: list[SubtitleGap],
    gap_limit_s: float,
    longest: float | None,
) -> Condition:
    """条件 1: 字幕が途切れないこと。"""
    name = "字幕が途切れない"
    if interruption is not None and interruption.cause == CAUSE_APP:
        return Condition(name, RESULT_NG, f"字幕が途切れました。{interruption.description}")
    if interruption is not None:
        return Condition(name, RESULT_REDO, "会議が中断したため、判定できません")
    quiet_note = _quiet_note(quiet_gaps, gap_limit_s)
    problems = []
    if restarts:
        problems.append(f"通訳ワーカーの起動し直しが {restarts} 回ありました")
    for code, count in breaking.items():
        problems.append(f"{BREAKING_ERRORS[code]}: {code}（{count} 件）")
    if gaps:
        problems.append(
            f"音声がたまっていたのに、字幕が {gap_limit_s:g} 秒を超えて出なかった箇所が "
            f"{len(gaps)} か所ありました（最長 {max(g.seconds for g in gaps):.0f} 秒）"
        )
    if problems:
        return Condition(
            name, RESULT_NG, "。".join([*problems, *([quiet_note] if quiet_note else [])])
        )
    shown = "—" if longest is None else f"{longest:.1f} 秒"
    detail = (
        f"起動し直し 0 回・音声が字幕にならないエラー 0 件。字幕の間隔の最大は {shown}"
        f"（基準 {gap_limit_s:g} 秒）"
    )
    return Condition(name, RESULT_OK, f"{detail}。{quiet_note}" if quiet_note else detail)


def _quiet_note(quiet_gaps: list[SubtitleGap], gap_limit_s: float) -> str:
    """無音の疑いの箇所の注記。判定は変えないことと、確かめることを書く。無ければ空。"""
    if not quiet_gaps:
        return ""
    return (
        f"要確認（無音の疑い）: 字幕が {gap_limit_s:g} 秒を超えて出ず、その間、音声が届いていない"
        f"箇所が {len(quiet_gaps)} か所あります"
        f"（最長 {max(g.seconds for g in quiet_gaps):.0f} 秒）。"
        "判定は変えていません。その間、音声が流れていたかを確かめます"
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
