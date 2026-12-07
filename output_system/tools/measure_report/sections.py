"""字幕の遅れの判定から除く区間を、処理ログの日時から切り出す。

規則の正本は、基本設計書の非機能要件設計書「字幕の遅れの判定から除く区間」。その表の 3 行を、
次のとおりログの値に当てはめる。

質問の作成による区間
- 始まり: 会議中に、質問の作成ジョブを受け付けた時点（job_accepted）
- 原因が終わった時点: その作成ジョブの終了（job_finished）
- 終わり: 原因が終わったあとで、遅れが 10 秒以内の字幕を初めて画面へ送った時点

ほかの会議の要約による区間
- 始まり: 会議の開始。その時点で、ほかの会議の要約が作成中（ブロックの途中）だった場合だけ
- 原因が終わった時点: その要約が待機中へ戻った時点（job_postponed）。順番を譲った
  （job_yielded）・終了した（job_finished）時点も、作るのをやめた時点として同じに扱う
- 終わり: 原因が終わったあとで、遅れが 10 秒以内の字幕を初めて画面へ送った時点

AI モデルの読み込みによる区間
- 始まり: 会議の開始
- 原因が終わった時点: 最初の字幕を画面へ送った時点
- 終わり: 原因が終わった時点から数えて、遅れが 10 秒以内の字幕を初めて画面へ送った時点

共通の規則
- 日時は、処理ログの `timestamp`（作成ジョブ・会議の開始と終了）と、`sent_at`（字幕を画面へ
  送った日時）。
- 区間の終わりが無い（会議の終了までに、遅れが 10 秒以内の字幕を送れなかった）ときは、区間の
  終わりを会議の終了にして、「戻らなかった」の印（`returned` が False）を付ける。
- 会議の終了は、届いている音声を最後まで字幕にして、終了日時を記録した時点（`meeting_ended` の
  `timestamp`）。終了ボタンを受け付けた時点ではない。
- 区間が重なるときは、1 つにまとめる（`merge_sections`）。
- 字幕が区間の内か外かは、字幕を画面へ送った日時で決める。区間は両端を含む。
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from .log_reader import JobRecord, MeetingStats
from .values import NO_VALUE, duration_text, elapsed_text, table

KIND_QUESTION: Final = "question"
KIND_OTHER_SUMMARY: Final = "other_summary"
KIND_MODEL_LOAD: Final = "model_load"

KIND_LABELS: Final = {
    KIND_QUESTION: "質問の作成",
    KIND_OTHER_SUMMARY: "ほかの会議の要約",
    KIND_MODEL_LOAD: "AI モデルの読み込み",
}

QUESTION_JOB: Final = "questions"
SUMMARY_JOB: Final = "summary"

# 区間の結末。報告では、戻るまでの時間の代わりに、「戻らなかった」か「会議の終了で打ち切り」と示す。
STATUS_RETURNED: Final = "戻った"
STATUS_NOT_RETURNED: Final = "戻らなかった"
STATUS_CUT_AT_END: Final = "会議の終了で打ち切り"


def status_of(returned: bool, must_return: bool) -> str:
    """区間の結末。戻ったか、戻らなかったか、会議の終了で打ち切ったか。"""
    if returned:
        return STATUS_RETURNED
    return STATUS_NOT_RETURNED if must_return else STATUS_CUT_AT_END


@dataclass(frozen=True)
class Section:
    """切り出した区間 1 つ（まとめる前）。日時はエポック秒。"""

    kind: str
    # 区間の始まり。
    start_s: float
    # 原因が終わった時点。質問の作成ジョブの終了・要約が待機中へ戻った時点・最初の字幕を画面へ
    # 送った時点。記録が無ければ None。
    cause_end_s: float | None
    # 区間の終わり。戻らなかったときは、会議の終了。
    end_s: float
    # 会議の終了までに、遅れが 10 秒以内の字幕を画面へ送れたか（区間の終わりが実際の字幕の日時か）。
    returned: bool
    # 会議の終了までに戻らなければ、目標に届かないとする区間か。False は、会議の終了で打ち切る区間
    # （打ち切りの基準時刻より後に受け付けた、質問の作成による区間）。
    must_return: bool
    # 区間の元になった作成ジョブの会議番号。AI モデルの読み込みは None。
    source_meeting_id: str | None = None


@dataclass(frozen=True)
class MergedSection:
    """重なる区間を 1 つにまとめた区間。区間は両端を含む。"""

    members: tuple[Section, ...]

    @property
    def start_s(self) -> float:
        return min(member.start_s for member in self.members)

    @property
    def end_s(self) -> float:
        return max(member.end_s for member in self.members)

    @property
    def returned(self) -> bool:
        """すべての区間が戻ったとき True。1 つでも戻らなければ、まとめた区間も戻っていない。"""
        return all(member.returned for member in self.members)

    @property
    def must_return(self) -> bool:
        """戻らなければ目標に届かないとする区間が、1 つでも含まれるとき True。

        ほかの区間と重なったことで、戻らなかった遅れを判定から外さないため。
        """
        return any(member.must_return for member in self.members)

    @property
    def cause_end_s(self) -> float | None:
        """原因が終わった時点。まとめた区間では、いちばん遅いもの。1 つでも記録が無ければ None。"""
        ends = [member.cause_end_s for member in self.members]
        if any(end is None for end in ends):
            return None
        return max(end for end in ends if end is not None)

    @property
    def kinds(self) -> tuple[str, ...]:
        """含まれる区間の種類。始まりの早い順で、同じ種類は 1 つにする。"""
        ordered = sorted(self.members, key=lambda member: member.start_s)
        return tuple(dict.fromkeys(member.kind for member in ordered))

    def contains(self, sent_s: float) -> bool:
        """字幕を画面へ送った日時が、この区間の内か（両端を含む）。"""
        return self.start_s <= sent_s <= self.end_s


def _first_recovery(
    timeline: list[tuple[float, float]],
    after_s: float,
    *,
    limit_s: float,
    until_s: float,
    inclusive: bool,
) -> float | None:
    """原因が終わった時点のあとで、遅れが目標以内の字幕を、初めて画面へ送った日時。

    Args:
        timeline: (画面へ送った日時, 遅れ（秒）)。日時の昇順。
        after_s: 原因が終わった時点。
        limit_s: 字幕の遅れの目標（秒）。ちょうどは目標以内に数える。
        until_s: ここまで（会議の終了）に送った字幕だけを見る。
        inclusive: True なら、原因が終わった時点に送った字幕も見る（AI モデルの読み込み。最初の
            字幕そのものが、原因の終わり）。
    """
    for sent_s, delay_s in timeline:
        if sent_s > until_s:
            break
        if (sent_s >= after_s if inclusive else sent_s > after_s) and delay_s <= limit_s:
            return sent_s
    return None


def extract_sections(
    meeting: MeetingStats,
    jobs: Iterable[JobRecord],
    *,
    limit_s: float,
    cutoff_s: float | None,
    server_starts: Sequence[float] = (),
) -> list[Section]:
    """会議 1 件の、3 種類の区間を切り出す。始まりの早い順に返す。

    会議の開始か終了の記録が無いときは、区間を切れないため、空の一覧を返す。

    Args:
        meeting: 会議の記録。
        jobs: すべての作成ジョブ（ほかの会議の要約と、別の会議の質問を見るため）。
        limit_s: 字幕の遅れの目標（秒）。
        cutoff_s: 打ち切りの基準時刻（会議の終了の 10 分前。エポック秒）。これより後に受け付けた
            質問の区間は、会議の終了までに戻らなくても、判定から除いたままにする。None なら、
            すべての質問の区間が、戻らなければ目標に届かない。
        server_starts: アプリサーバーが起動した日時（runtime の「Started server process」）。
            作るのをやめた記録が無い要約を、アプリの起動し直しで止まったものとして扱うため。
            `docker logs` は、アプリが起動し直しても、前の起動のログを残す。
    """
    start = meeting.started_s
    end = meeting.ended_s
    if start is None or end is None:
        return []
    timeline = sorted(
        (subtitle.sent_s, subtitle.delay_ms / 1000)
        for subtitle in meeting.subtitles
        if subtitle.sent_s is not None and subtitle.delay_ms is not None
    )
    sections: list[Section] = []
    for job in jobs:
        if job.kind == QUESTION_JOB:
            section = _question_section(job, start, end, timeline, limit_s, cutoff_s)
        elif job.kind == SUMMARY_JOB and job.meeting_id != meeting.meeting_id:
            section = _other_summary_section(job, start, end, timeline, limit_s, server_starts)
        else:
            continue
        if section is not None:
            sections.append(section)
    sections.append(_model_load_section(start, end, timeline, limit_s))
    return sorted(sections, key=lambda section: (section.start_s, section.kind))


def _closed_section(
    kind: str,
    start: float,
    cause_end: float | None,
    meeting_end: float,
    timeline: list[tuple[float, float]],
    limit_s: float,
    *,
    must_return: bool,
    source_meeting_id: str | None,
    inclusive: bool = False,
) -> Section:
    """区間の終わりを探して、区間を作る。見つからなければ、会議の終了までを区間にする。"""
    recovery = (
        None
        if cause_end is None
        else _first_recovery(
            timeline, cause_end, limit_s=limit_s, until_s=meeting_end, inclusive=inclusive
        )
    )
    return Section(
        kind=kind,
        start_s=start,
        cause_end_s=cause_end,
        end_s=meeting_end if recovery is None else recovery,
        returned=recovery is not None,
        must_return=must_return,
        source_meeting_id=source_meeting_id,
    )


def _question_section(
    job: JobRecord,
    meeting_start: float,
    meeting_end: float,
    timeline: list[tuple[float, float]],
    limit_s: float,
    cutoff_s: float | None,
) -> Section | None:
    """会議中に受け付けた、質問の作成ジョブの区間。会議中でなければ None。"""
    accepted = job.accepted_s
    if accepted is None or not (meeting_start <= accepted <= meeting_end):
        return None
    return _closed_section(
        KIND_QUESTION,
        accepted,
        job.finished_s,
        meeting_end,
        timeline,
        limit_s,
        must_return=cutoff_s is None or accepted <= cutoff_s,
        source_meeting_id=job.meeting_id,
    )


def _other_summary_section(
    job: JobRecord,
    meeting_start: float,
    meeting_end: float,
    timeline: list[tuple[float, float]],
    limit_s: float,
    server_starts: Sequence[float] = (),
) -> Section | None:
    """会議の開始の時点で作成中（ブロックの途中）だった、ほかの会議の要約の区間。

    作成中でなければ None。原因が終わった時点は、その要約が作るのをやめた時点（待機中へ戻った・
    順番を譲った・終了した）。やめた記録が無くても、そのあとにアプリが起動し直していれば、
    起動し直した時点で止まったものとする（生成ワーカーは、アプリサーバーの子のプロセスのため）。
    やめた記録も、起動し直しも無ければ None（戻らなかった区間になる）。
    """
    for run_start, run_stop in job.run_spans():
        stop = _stopped_at(run_start, run_stop, server_starts)
        if run_start <= meeting_start and (stop is None or stop > meeting_start):
            return _closed_section(
                KIND_OTHER_SUMMARY,
                meeting_start,
                stop,
                meeting_end,
                timeline,
                limit_s,
                must_return=True,
                source_meeting_id=job.meeting_id,
            )
    return None


def _stopped_at(
    run_start: float, run_stop: float | None, server_starts: Sequence[float]
) -> float | None:
    """作成ジョブが作るのをやめた日時。記録のやめた時点と、そのあとの最初の起動し直しの、早いほう。"""
    restart = next((at for at in sorted(server_starts) if at > run_start), None)
    candidates = [at for at in (run_stop, restart) if at is not None]
    return min(candidates) if candidates else None


def _model_load_section(
    meeting_start: float,
    meeting_end: float,
    timeline: list[tuple[float, float]],
    limit_s: float,
) -> Section:
    """AI モデルの読み込みによる区間。会議の開始から、遅れが目標以内の字幕を初めて送るまで。

    原因が終わった時点は、最初の字幕を画面へ送った時点。字幕が 1 件も無ければ None。
    """
    first_sent = timeline[0][0] if timeline else None
    return _closed_section(
        KIND_MODEL_LOAD,
        meeting_start,
        first_sent,
        meeting_end,
        timeline,
        limit_s,
        must_return=True,
        source_meeting_id=None,
        inclusive=True,
    )


def merge_sections(sections: Iterable[Section]) -> list[MergedSection]:
    """重なる区間を、1 つにまとめる。始まりの早い順に返す。

    区間は両端を含み、次の区間の始まりが、いまの区間の終わり以前なら、重なるとみなす。
    """
    ordered = sorted(sections, key=lambda section: (section.start_s, section.end_s))
    groups: list[list[Section]] = []
    group_end = 0.0
    for section in ordered:
        if groups and section.start_s <= group_end:
            groups[-1].append(section)
            group_end = max(group_end, section.end_s)
        else:
            groups.append([section])
            group_end = section.end_s
    return [MergedSection(tuple(group)) for group in groups]


def sections_table(
    meeting: MeetingStats, sections: Iterable[Section], *, level: int = 2
) -> list[str]:
    """切り出した区間（まとめる前）の一覧。始まり・原因が終わった時点・終わり・種類・結末。

    日時は、会議の開始からの経過時間（時:分:秒）で書く。
    """
    mark = "#" * level
    out = [f"{mark} 字幕の遅れの判定から除く区間（会議 `{meeting.meeting_id}`・まとめる前）", ""]
    origin = meeting.started_s
    if origin is None or meeting.ended_s is None:
        out.extend(["会議の開始または終了の記録が無いため、区間を切り出せませんでした。", ""])
        return out
    rows = [
        [
            KIND_LABELS.get(section.kind, section.kind),
            elapsed_text(section.start_s, origin),
            elapsed_text(section.cause_end_s, origin),
            elapsed_text(section.end_s, origin),
            duration_text(section.end_s - section.start_s),
            status_of(section.returned, section.must_return),
        ]
        for section in sections
    ]
    out.append("時刻は、会議の開始からの経過時間（時:分:秒）です。")
    out.append("")
    out.extend(
        table(["種類", "始まり", "原因が終わった時点", "区間の終わり", "区間の長さ", "結末"], rows)
        if rows
        else [NO_VALUE]
    )
    out.append("")
    return out
