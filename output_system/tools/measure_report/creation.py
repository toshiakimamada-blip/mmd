"""質問・要約の作成時間と、会議開始時の待ち時間を、目標と比べる。

目標（要件の性能の目標。質問・要約・開始待ちは仮置き）
- 質問の作成時間: ボタンを押してから 3 分以内
- 要約の作成時間: 会議の長さの 4 分の 1 以内（2 時間の会議で 30 分以内）
- 会議開始時の待ち時間: 開始ボタンを押してから、字幕が出始めるまで 2 分以内

作成時間は、処理ログの作成ジョブの記録から取る。
- 質問は、ボタンを押してから、質問のまとまりを保存するまで。アプリサーバーが依頼を受け付けた時点を、
  ボタンを押した時点として記録する（設計書の取り決め）。
- 要約は、受け付けてから、要約を保存するまで。受け付ける時点は、会議の終了では、届いている音声を
  字幕にし終えた時点。会議のあとは、要約を作るボタンを押した時点。
- どちらも、順番を待った時間と、生成ワーカーの起動（モデルの読み込みを含む）を含む。目標は、
  順番を待った時間を含めて判定する。報告では、順番を待った時間を分けて示す。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from .log_reader import JobRecord, MeetingStats

QUESTION_LIMIT_SECONDS: Final = 180.0
SUMMARY_LENGTH_RATIO: Final = 0.25
STARTUP_LIMIT_SECONDS: Final = 120.0

QUESTION_JOB: Final = "questions"
SUMMARY_JOB: Final = "summary"

# 目標への判定。
RESULT_OK: Final = "目標に届いた"
RESULT_NG: Final = "目標に届かない"
RESULT_UNMEASURED: Final = "未測定"

# 作成ジョブの場面。
SCENE_QUESTION_IN_MEETING: Final = "会議中に押した質問"
SCENE_QUESTION_DURING_SUMMARY: Final = "要約の作成中に押した質問"
SCENE_QUESTION_AFTER_SUMMARY: Final = "要約ができたあとの質問"
SCENE_QUESTION_AFTER_MEETING: Final = "会議のあとの質問"
SCENE_SUMMARY_AT_END: Final = "会議の終了で受け付けた要約"
SCENE_SUMMARY_BY_BUTTON: Final = "要約を作るボタンで受け付けた要約"

# 会議の終了で受け付けた要約とみなす、会議の終了からの最大の秒数。会議の終了の記録を出した
# 直後に、会議管理部が要約を受け付ける。
SUMMARY_AT_END_WINDOW_SECONDS: Final = 60.0


@dataclass(frozen=True)
class CreationRow:
    """作成ジョブ 1 件の、作成時間と判定。"""

    kind: str
    scene: str
    trace_id: str
    # 受け付けた日時（エポック秒）。
    accepted_s: float | None
    # 終了の状況。succeeded・failed。終わりの記録が無ければ None。
    status: str | None
    # 受け付けから終了までの時間（秒）。順番を待った時間を含む。
    total_s: float | None
    # そのうち、順番を待った時間（秒）。
    wait_s: float | None
    # 生成ワーカーの起動にかかった時間（モデルの読み込みを含む）と、そのうちモデルの読み込み。
    startup_s: float | None
    load_s: float | None
    # 目標の時間（秒）。決められなければ None。
    limit_s: float | None
    result: str

    @property
    def work_s(self) -> float | None:
        """順番を待った時間を除いた、作成にかかった時間（起動を含む）。"""
        if self.total_s is None or self.wait_s is None:
            return None
        return max(self.total_s - self.wait_s, 0.0)


@dataclass(frozen=True)
class StartupWait:
    """会議開始時の待ち時間（会議を作ってから、最初の字幕を画面へ送るまで）。"""

    seconds: float | None
    limit_s: float
    result: str


def judge_startup_wait(
    meeting: MeetingStats, limit_s: float = STARTUP_LIMIT_SECONDS
) -> StartupWait:
    """会議開始時の待ち時間を、目標（2 分以内。仮置き）と比べる。字幕が無ければ未測定。"""
    if meeting.first_subtitle_ms is None:
        return StartupWait(None, limit_s, RESULT_UNMEASURED)
    seconds = meeting.first_subtitle_ms / 1000
    return StartupWait(seconds, limit_s, RESULT_OK if seconds <= limit_s else RESULT_NG)


def creation_rows(meeting: MeetingStats, jobs: Iterable[JobRecord]) -> list[CreationRow]:
    """会議の作成ジョブを、受け付けた順に並べて、作成時間を目標と比べる。

    作成ジョブは、その会議の質問と要約だけ（会議番号が同じもの）。
    """
    own = sorted(
        (
            job
            for job in jobs
            if job.meeting_id == meeting.meeting_id
            and job.kind in (QUESTION_JOB, SUMMARY_JOB)
            and job.accepted_s is not None
        ),
        key=lambda job: job.accepted_s or 0.0,
    )
    summaries = [job for job in own if job.kind == SUMMARY_JOB]
    rows = []
    for job in own:
        scene = _scene(job, meeting, summaries)
        limit = _limit(job, meeting)
        rows.append(_row(job, scene, limit))
    return rows


def _limit(job: JobRecord, meeting: MeetingStats) -> float | None:
    """作成ジョブの目標の時間（秒）。要約は、会議の長さがログに無ければ None。"""
    if job.kind == QUESTION_JOB:
        return QUESTION_LIMIT_SECONDS
    if meeting.duration_ms is None:
        return None
    return meeting.duration_ms / 1000 * SUMMARY_LENGTH_RATIO


def _scene(job: JobRecord, meeting: MeetingStats, summaries: list[JobRecord]) -> str:
    """作成ジョブの場面。会議の中か外か、要約の作成中か、で分ける。"""
    accepted = job.accepted_s
    assert accepted is not None
    ended = meeting.ended_s
    if job.kind == SUMMARY_JOB:
        at_end = (
            ended is not None
            and job is summaries[0]
            and 0 <= accepted - ended <= SUMMARY_AT_END_WINDOW_SECONDS
        )
        return SCENE_SUMMARY_AT_END if at_end else SCENE_SUMMARY_BY_BUTTON
    if ended is None or accepted <= ended:
        return SCENE_QUESTION_IN_MEETING
    if not summaries:
        return SCENE_QUESTION_AFTER_MEETING
    # 質問を受け付けたときに、会議の要約が作成中（受け付けてから終わるまで）だったか。
    for summary in summaries:
        began = summary.accepted_s
        finished = summary.finished_s
        if began is not None and began <= accepted and (finished is None or accepted < finished):
            return SCENE_QUESTION_DURING_SUMMARY
    return SCENE_QUESTION_AFTER_SUMMARY


def _row(job: JobRecord, scene: str, limit_s: float | None) -> CreationRow:
    """作成ジョブ 1 件の行。終わりの記録が無い、または失敗したときの判定も決める。"""
    total = None if job.duration_ms is None else job.duration_ms / 1000
    if job.finished_s is None or job.status is None:
        result = RESULT_UNMEASURED
    elif job.status != "succeeded":
        result = RESULT_NG
    elif total is None or limit_s is None:
        result = RESULT_UNMEASURED
    else:
        result = RESULT_OK if total <= limit_s else RESULT_NG
    return CreationRow(
        kind=job.kind or "",
        scene=scene,
        trace_id=job.trace_id,
        accepted_s=job.accepted_s,
        status=job.status,
        total_s=total,
        wait_s=None if job.wait_ms is None else job.wait_ms / 1000,
        startup_s=None if job.startup_ms is None else job.startup_ms / 1000,
        load_s=None if job.load_ms is None else job.load_ms / 1000,
        limit_s=limit_s,
        result=result,
    )


def overall_result(rows: Iterable[CreationRow], kind: str) -> str:
    """種類（質問か要約）ごとの、全体の判定。1 件でも届かなければ届かない。1 件も無ければ未測定。

    要約は、会議の終了で受け付けた要約を、目標の判定に使う（2 時間連続の動作の条件が、終了後に
    要約ができること）。会議のあとにボタンで作り直した要約は、会議の終了で受け付けた要約が
    無いときだけ使う。
    """
    targets = [row for row in rows if row.kind == kind]
    if kind == SUMMARY_JOB:
        at_end = [row for row in targets if row.scene == SCENE_SUMMARY_AT_END]
        targets = at_end or targets
    if not targets:
        return RESULT_UNMEASURED
    results = {row.result for row in targets}
    if RESULT_NG in results:
        return RESULT_NG
    if RESULT_UNMEASURED in results:
        return RESULT_UNMEASURED
    return RESULT_OK
