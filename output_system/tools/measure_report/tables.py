"""区間を切らない集計の表（会議ごとの字幕の遅れ・段の所要時間・メモリの使用量）。

すべての字幕を数える、参考の集計。字幕の遅れの判定から除く区間の規則は適用しない。
目標に届いたかの判定は、報告書の「字幕の遅れ」の節（`delay_judgement`）にある。
"""

from statistics import median
from typing import Final

from .log_reader import STAGES, MeetingStats, ReadResult
from .values import NO_VALUE, megabytes_text, percentile, seconds_text, table

# 目標の字幕の遅れ（秒）。要件の性能の目標。--limit-seconds で変えられる。
DEFAULT_LIMIT_SECONDS: Final = 10.0

# 表に出すパーセンタイル。
PERCENTILE: Final = 95

# 表の先頭に書く注意。この表が、区間を切らない参考の集計であることを、表を読む人に伝える。
CAVEAT: Final = (
    "この表は、区間を切らずに、すべての字幕を数えた参考の集計です。"
    "字幕の遅れの判定から除く区間の規則（質問の作成中・ほかの会議の要約・AI モデルの読み込み）を"
    "適用していません。そのため、目標を満たしたかの判定には使えません。"
    "判定は、報告書の「字幕の遅れ」の節にあります。"
)

# 役割（process_role）の表示名。
ROLE_LABELS: Final = {
    "app_server": "アプリサーバー",
    "interpreter_worker": "通訳ワーカー",
    "generation_worker": "生成ワーカー",
    "conversion_process": "変換プロセス",
    "container": "コンテナ全体（cgroup）",
}

# 時点（memory_trigger）の表示名。
TRIGGER_LABELS: Final = {
    "meeting_ended": "会議の終了",
    "meeting_interrupted": "会議の中断",
    "job_finished": "作成ジョブの終了",
}
JOB_LABELS: Final = {"summary": "要約", "questions": "質問"}


def _stage_cell(values: list[float] | None) -> str:
    """段ごとの所要時間の欄。「中央値 / 最大」（秒）。値が無ければ「—」。"""
    if not values:
        return NO_VALUE
    return f"{seconds_text(median(values))} / {seconds_text(max(values))}"


def outcome_label(outcome: str | None) -> str:
    """会議の終わり方の表示名。"""
    if outcome == "meeting_ended":
        return "終了"
    if outcome == "meeting_interrupted":
        return "中断"
    return "終わりの記録なし"


def render_tables(
    result: ReadResult, limit_seconds: float = DEFAULT_LIMIT_SECONDS, *, level: int = 2
) -> list[str]:
    """3 つの表を、見出しつきの行にする。

    Args:
        result: read_logs の結果。
        limit_seconds: 字幕の遅れの目標（秒）。これより長い字幕を数える。
        level: 表の見出しの階層（2 なら「##」）。
    """
    limit_ms = limit_seconds * 1000
    meetings = list(result.meetings.values())
    mark = "#" * level
    out: list[str] = [f"{mark} 会議ごとの字幕の遅れ", ""]
    out.append(
        f"字幕の遅れは、先頭の音声が届いてから字幕を画面へ送るまでの時間（秒）です。"
        f"目標は {limit_seconds:g} 秒以内です。"
    )
    out.append("")
    delay_rows = []
    for meeting in meetings:
        over = sum(1 for delay in meeting.delays_ms if delay > limit_ms)
        delay_rows.append(
            [
                f"`{meeting.meeting_id}`",
                meeting.started_at or NO_VALUE,
                outcome_label(meeting.outcome),
                seconds_text(meeting.duration_ms),
                str(meeting.subtitle_count),
                seconds_text(median(meeting.delays_ms) if meeting.delays_ms else None),
                seconds_text(percentile(meeting.delays_ms, PERCENTILE)),
                seconds_text(max(meeting.delays_ms) if meeting.delays_ms else None),
                f"{over}" if meeting.delays_ms else NO_VALUE,
                seconds_text(meeting.first_subtitle_ms),
            ]
        )
    out.extend(
        table(
            [
                "会議番号",
                "開始（UTC）",
                "終わり方",
                "会議の長さ（秒）",
                "字幕の件数",
                "遅れ 中央値（秒）",
                f"遅れ {PERCENTILE} パーセンタイル（秒）",
                "遅れ 最大（秒）",
                f"{limit_seconds:g} 秒を超えた件数",
                "最初の字幕まで（秒）",
            ],
            delay_rows,
        )
    )
    out.append("")

    out.extend([f"{mark} 会議ごとの段の所要時間", ""])
    out.append("各欄は「中央値 / 最大」（秒）です。区切りの長さは、発話の区切りの音声の長さです。")
    out.append("")
    stage_rows = [
        [f"`{meeting.meeting_id}`", *(_stage_cell(meeting.stages_ms.get(n)) for n, _ in STAGES)]
        for meeting in meetings
    ]
    out.extend(table(["会議番号", *(label for _, label in STAGES)], stage_rows))
    out.append("")

    out.extend([f"{mark} メモリの使用量（MB）", ""])
    out.append(
        "会議の終了・中断の時点と、作成ジョブの終了の時点に取った値です。動いていたプロセスだけが"
        "並びます。「合計」は 4 つのプロセスの常駐メモリの合計です（コンテナ全体は含みません）。"
        "コンテナ全体は、ファイルのキャッシュを含みます。"
    )
    out.append("")
    memory_rows = _memory_rows(meetings)
    if memory_rows:
        out.extend(
            table(["会議番号", "時点", "プロセス", "常駐メモリ", "最大値（これまで）"], memory_rows)
        )
    else:
        out.append("メモリの記録（process_memory）はありません。")
    out.append("")
    return out


def render(result: ReadResult, limit_seconds: float = DEFAULT_LIMIT_SECONDS) -> str:
    """区間を切らない集計だけを、Markdown の文面にする（表の先頭に注意を付ける）。"""
    meetings = list(result.meetings.values())
    out: list[str] = ["# 処理ログの集計", "", f"> 注意: {CAVEAT}", ""]
    out.append(
        f"- 読んだ行: {result.lines} 行（処理ログ {result.processing_lines} 行。"
        "それ以外は読み飛ばしました）"
    )
    out.append(f"- 会議: {len(meetings)} 件")
    out.append("")
    out.extend(render_tables(result, limit_seconds))
    return "\n".join(out)


def _memory_rows(meetings: list[MeetingStats]) -> list[list[str]]:
    """メモリの表の行。使用量のまとまりごとに、プロセスの行と合計の行を並べる。"""
    rows: list[list[str]] = []
    for meeting in meetings:
        for snapshot in meeting.snapshots:
            label = TRIGGER_LABELS.get(snapshot.trigger, snapshot.trigger)
            if snapshot.job_type is not None:
                label += f"（{JOB_LABELS.get(snapshot.job_type, snapshot.job_type)}）"
            for row in snapshot.rows:
                rows.append(
                    [
                        f"`{meeting.meeting_id}`",
                        label,
                        ROLE_LABELS.get(row.role, row.role),
                        megabytes_text(row.resident_mb),
                        megabytes_text(row.peak_mb),
                    ]
                )
            total = snapshot.total_resident_mb()
            if total is not None:
                rows.append(
                    [
                        f"`{meeting.meeting_id}`",
                        label,
                        "**合計（4 プロセス）**",
                        f"**{megabytes_text(total)}**",
                        NO_VALUE,
                    ]
                )
    return rows
