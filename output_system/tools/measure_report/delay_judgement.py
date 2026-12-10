"""字幕の遅れの判定（非機能要件設計書「字幕の遅れの判定から除く区間」）。

判定は、次の 2 つがどちらも成り立つことで決める。

1. 除く区間（`sections.merge_sections` でまとめたもの）の外で、判定の対象のすべての字幕の遅れが
   10 秒以内であること
2. 会議の終了までに戻らなければ目標に届かないとする区間が、戻らなかったものを 1 つも含まないこと

規則の細目（設計書が正本）
- 判定の対象は、会議の開始から 2 時間以内に、先頭の音声が届いた発話の字幕。2 時間を超えて届いた
  発話は、遅れが 10 秒以内かを判定しない。ただし、区間が戻ったかと打ち切りの基準時刻は、会議の
  終了で数える。
- 字幕が区間の内か外かは、字幕を画面へ送った日時で決める。
- 打ち切りの基準時刻は、会議の終了の 10 分前（仮置き）。基準時刻以前に受け付けた質問の区間が戻らな
  かったら、「戻らなかった」で目標に届かない。基準時刻より後に受け付けた質問の区間は、判定から
  除いたままにして、「会議の終了で打ち切り」と示す。
- ほかの会議の要約による区間と、AI モデルの読み込みによる区間は、戻らなければ目標に届かない。
- 中断で終わった会議は、字幕の遅れの判定に使わない（測り直し）。
- 会議の終了までに戻った区間の長さには、上限を置かない。報告を見て、利用者が受け入れるかを決める。

結果は「目標に届いた」「目標に届かない」「測り直し」の 3 つ。
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Final

from .constants import (
    DEFAULT_LIMIT_SECONDS,
    RESULT_NG,
    RESULT_OK,
    RESULT_REDO,
)
from .log_reader import JobRecord, MeetingStats, SubtitleRecord
from .sections import (
    KIND_LABELS,
    KIND_QUESTION,
    STATUS_CUT_AT_END,
    STATUS_NOT_RETURNED,
    STATUS_RETURNED,
    MergedSection,
    Section,
    extract_sections,
    merge_sections,
    status_of,
)
from .values import elapsed_text, percentile

# 判定の対象にする、会議の開始からの時間（秒）。要件が想定する会議の最長の長さ。
WINDOW_SECONDS: Final = 2 * 3600.0
# 打ち切りの基準時刻。会議の終了の何分前か（仮置き）。
DEFAULT_CUTOFF_MINUTES: Final = 10.0
# 会議の終わり方。
ENDED: Final = "meeting_ended"
INTERRUPTED: Final = "meeting_interrupted"


@dataclass(frozen=True)
class SectionOutcome:
    """まとめた区間 1 つの結果。"""

    section: MergedSection
    # 戻った・戻らなかった・会議の終了で打ち切り（sections.STATUS_*）。
    status: str
    # 区間の中（両端を含む）に画面へ送った字幕の件数と、その遅れの最大（秒）。
    subtitle_count: int
    max_delay_s: float | None
    # 戻るまでの時間（秒）。原因が終わった時点から、区間の終わりまで。戻った区間だけ。
    return_seconds: float | None
    # 会議の終了で打ち切った区間の、原因が終わった時点から会議の終了までの時間（秒）。
    # 会議の終了のあとに原因が終わったときは負の値。記録が無ければ None。
    cut_seconds: float | None


@dataclass(frozen=True)
class DelayJudgement:
    """字幕の遅れの判定の結果。"""

    result: str
    # 結果の理由。測り直しは、測り直しになる理由。目標に届かないは、届かない理由。
    reasons: tuple[str, ...]
    outcomes: tuple[SectionOutcome, ...]
    limit_s: float
    # 打ち切りの基準時刻（エポック秒）。会議の終了の記録が無ければ None。
    cutoff_s: float | None
    # 区間の外で、判定の対象になった字幕。
    judged_count: int
    judged_median_s: float | None
    judged_p95_s: float | None
    judged_max_s: float | None
    over_limit: tuple[SubtitleRecord, ...]
    # 区間の内にあり、判定から除いた字幕の件数。
    in_section_count: int
    # 2 時間を超えて届いた発話の字幕の件数（遅れを判定しない）。
    after_window_count: int
    # 日時か遅れが読めず、判定に使えなかった字幕の行の数（1 件でもあれば、測り直し）。
    unusable_count: int = 0
    # 手順の抜けの注記。判定は変えない。
    notes: tuple[str, ...] = ()


def stopped_spans(meeting: MeetingStats) -> list[tuple[float, float]]:
    """音声の取り込みを止めていた期間。(停止, 再開)。再開が無ければ、会議の終了まで。"""
    spans: list[tuple[float, float]] = []
    opened: float | None = None
    for at, event in sorted(meeting.capture_events):
        if event == "stopped" and opened is None:
            opened = at
        elif event == "resumed" and opened is not None:
            spans.append((opened, at))
            opened = None
    if opened is not None:
        spans.append((opened, meeting.ended_s if meeting.ended_s is not None else float("inf")))
    return spans


def gap_seconds(previous_s: float, current_s: float, stopped: list[tuple[float, float]]) -> float:
    """2 つの字幕の間隔（秒）。取り込みを止めていた間は、数えない。"""
    gap = current_s - previous_s
    for begin, finish in stopped:
        overlap = min(current_s, finish) - max(previous_s, begin)
        if overlap > 0:
            gap -= overlap
    return max(gap, 0.0)


def received_at(subtitle: SubtitleRecord) -> float | None:
    """先頭の音声が届いた日時。ログに無ければ、送った日時から遅れを引いた値。"""
    if subtitle.received_s is not None:
        return subtitle.received_s
    if subtitle.sent_s is not None and subtitle.delay_ms is not None:
        return subtitle.sent_s - subtitle.delay_ms / 1000
    return None


def judge_delay(
    meeting: MeetingStats,
    jobs: Iterable[JobRecord],
    *,
    limit_s: float = DEFAULT_LIMIT_SECONDS,
    cutoff_minutes: float = DEFAULT_CUTOFF_MINUTES,
    window_seconds: float = WINDOW_SECONDS,
    server_starts: Sequence[float] = (),
) -> DelayJudgement:
    """会議 1 件の、字幕の遅れを判定する。

    Args:
        meeting: 会議の記録。
        jobs: すべての作成ジョブ。
        limit_s: 字幕の遅れの目標（秒）。ちょうどは目標以内に数える。
        cutoff_minutes: 打ち切りの基準時刻。会議の終了の何分前か。
        window_seconds: 判定の対象にする、会議の開始からの時間（秒）。
        server_starts: アプリサーバーが起動した日時（sections.extract_sections を参照）。
    """
    cutoff = None if meeting.ended_s is None else meeting.ended_s - cutoff_minutes * 60
    raw = extract_sections(
        meeting, jobs, limit_s=limit_s, cutoff_s=cutoff, server_starts=server_starts
    )
    merged = merge_sections(raw)
    outcomes = tuple(_outcome(group, meeting) for group in merged)
    judged, in_section, after_window = _split_subtitles(meeting, merged, window_seconds)
    over = tuple(item for item in judged if (item.delay_ms or 0) > limit_s * 1000)
    delays = [item.delay_ms / 1000 for item in judged if item.delay_ms is not None]

    redo = _redo_reasons(meeting)
    reasons: list[str] = []
    if over:
        worst = max((item.delay_ms or 0) for item in over) / 1000
        reasons.append(
            f"区間の外で、遅れが {limit_s:g} 秒を超えた字幕が {len(over)} 件ありました"
            f"（最大 {worst:.2f} 秒）"
        )
    origin = meeting.started_s
    for outcome in outcomes:
        if outcome.status == STATUS_NOT_RETURNED:
            names = "・".join(KIND_LABELS.get(kind, kind) for kind in outcome.section.kinds)
            began = elapsed_text(outcome.section.start_s, origin)
            reasons.append(
                f"{names}の区間（会議の開始から {began}）が、会議の終了までに戻りませんでした"
            )
    if redo:
        result, reasons = RESULT_REDO, redo
    elif reasons:
        result = RESULT_NG
    else:
        result = RESULT_OK
    return DelayJudgement(
        result=result,
        reasons=tuple(reasons),
        outcomes=outcomes,
        limit_s=limit_s,
        cutoff_s=cutoff,
        judged_count=len(judged),
        judged_median_s=median(delays) if delays else None,
        judged_p95_s=percentile(delays, 95),
        judged_max_s=max(delays) if delays else None,
        over_limit=over,
        in_section_count=in_section,
        after_window_count=after_window,
        unusable_count=meeting.unusable_subtitle_count,
        notes=_procedure_notes(raw),
    )


def _procedure_notes(raw_sections: Sequence[Section]) -> tuple[str, ...]:
    """手順の抜けの注記。判定は変えない。

    設計書の手順 3 は、会議中に質問を作るボタンを、打ち切りの基準時刻までに押すことを求める。
    会議中の質問が、基準時刻以前に 1 件も無いと、会議の終了までに遅れが戻るかを確かめられない。
    会議中に質問を作るかは、利用者の判断待ちのため、判定は変えず、注記だけを付ける。
    区間を切り出せない会議（開始か終了の記録が無い）には、付けない。
    """
    if not raw_sections:
        return ()
    if any(section.kind == KIND_QUESTION and section.must_return for section in raw_sections):
        return ()
    return (
        "手順の抜け（会議中の質問が無い）: 打ち切りの基準時刻以前に受け付けた、"
        "会議中の質問の作成が、"
        "1 件もありません。会議中に質問を作るかは、利用者の判断待ちのため、判定は変えていません",
    )


def _redo_reasons(meeting: MeetingStats) -> list[str]:
    """測り直しになる理由。1 つも無ければ、空。

    中断で終わった会議は、届いた音声をすべて字幕にしたとは限らないため、判定に使わない。
    """
    reasons: list[str] = []
    if meeting.started_s is None:
        reasons.append("会議の開始の記録がありません（ログが途中から始まっている可能性があります）")
    if meeting.unusable_subtitle_count:
        reasons.append(
            f"日時が読めない字幕の行が {meeting.unusable_subtitle_count} 件あります。"
            "画面へ送った日時か遅れの値が読めない行は、区間の内外と遅れを決められず、"
            "判定に使えません（遅れが大きい字幕が含まれている可能性があります）"
        )
    if meeting.outcome == INTERRUPTED:
        reasons.append(
            "会議が中断で終わりました。中断で終わった会議は、字幕の遅れの判定に使いません"
        )
    elif meeting.outcome != ENDED:
        reasons.append(
            "会議の終了の記録がありません（測定が終わっていないか、アプリが止まった可能性があります）"
        )
    if not meeting.subtitles:
        reasons.append("判定に使える字幕が 1 件もありません")
    if (
        meeting.outcome == ENDED
        and meeting.recorded_subtitle_count is not None
        and meeting.recorded_subtitle_count != meeting.subtitle_count
    ):
        reasons.append(
            f"ログの字幕の件数（{meeting.subtitle_count} 件）が、"
            f"会議の記録の件数（{meeting.recorded_subtitle_count} 件）と合いません"
            "（ログが欠けている可能性があります）"
        )
    return reasons


def _split_subtitles(
    meeting: MeetingStats, merged: list[MergedSection], window_seconds: float
) -> tuple[list[SubtitleRecord], int, int]:
    """字幕を、判定の対象（区間の外で、2 時間以内に届いた発話）と、除いたものに分ける。

    Returns:
        判定の対象の字幕、区間の内で除いた字幕の件数、2 時間を超えて届いた発話の字幕の件数。
    """
    if meeting.started_s is None:
        return [], 0, 0
    limit = meeting.started_s + window_seconds
    judged: list[SubtitleRecord] = []
    in_section = 0
    after_window = 0
    for subtitle in meeting.subtitles:
        received = received_at(subtitle)
        if subtitle.sent_s is None or received is None:
            continue
        if received > limit:
            after_window += 1
        elif any(group.contains(subtitle.sent_s) for group in merged):
            in_section += 1
        else:
            judged.append(subtitle)
    return judged, in_section, after_window


def _outcome(group: MergedSection, meeting: MeetingStats) -> SectionOutcome:
    """まとめた区間 1 つの、最大の遅れと、戻るまでの時間。"""
    status = status_of(group.returned, group.must_return)
    inside = [
        subtitle.delay_ms / 1000
        for subtitle in meeting.subtitles
        if subtitle.sent_s is not None
        and subtitle.delay_ms is not None
        and group.contains(subtitle.sent_s)
    ]
    cause_end = group.cause_end_s
    return_seconds = None
    cut_seconds = None
    if status == STATUS_RETURNED and cause_end is not None:
        return_seconds = max(group.end_s - cause_end, 0.0)
    elif status == STATUS_CUT_AT_END and cause_end is not None and meeting.ended_s is not None:
        cut_seconds = meeting.ended_s - cause_end
    return SectionOutcome(
        section=group,
        status=status,
        subtitle_count=len(inside),
        max_delay_s=max(inside) if inside else None,
        return_seconds=return_seconds,
        cut_seconds=cut_seconds,
    )
