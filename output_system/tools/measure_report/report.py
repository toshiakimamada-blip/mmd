"""実際に使う状態の性能測定の報告書（Markdown）を作る。

報告書の作りは、次のとおり。結論（要対応か）を先に書き、根拠を後に置く。事実（測った値）と、
意見（原因の推測と提案）は、別の見出しに分ける。

1. 結論（要対応か）。会議ごとの判定の一覧と、要対応の項目
2. 会議ごとに
   - 目標と、実際に使う状態で測った値の対応表（開発環境の参考値を、別の列に並べる）
   - 測った値の内訳（事実）: 字幕の遅れ・除く区間ごとの最大の遅れと戻るまでの時間・遅れの推移・
     作成時間と順番を待った時間・開始待ち・メモリ・2 時間連続の動作
   - 原因の推測と、候補の手立て（意見）
3. 測定の条件（判定に使った値。仮置きの値は、仮置きと書く）
4. 付録: 切り出した区間（まとめる前）と、区間を切らない集計

会議の内容（字幕・要約・質問の本文）は、アプリがログへ出さないため、報告書にも出ない。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median
from typing import Final

from . import creation as creation_rules
from . import memory as memory_rules
from .constants import (
    DEFAULT_GAP_SECONDS,
    DEFAULT_LIMIT_SECONDS,
    QUESTION_JOB,
    RESULT_NG,
    RESULT_PARTIAL,
    RESULT_REDO,
    RESULT_UNMEASURED,
    SUMMARY_JOB,
)
from .continuity import (
    BREAKING_ERRORS,
    CAUSE_APP,
    GAP_QUIET,
    WORKER_UNAVAILABLE_ERROR,
    ContinuityJudgement,
    judge_continuity,
)
from .creation import (
    QUESTION_LIMIT_SECONDS,
    STARTUP_LIMIT_SECONDS,
    CreationRow,
    StartupWait,
    creation_rows,
    judge_startup_wait,
)
from .delay_judgement import (
    DEFAULT_CUTOFF_MINUTES,
    WINDOW_SECONDS,
    DelayJudgement,
    SectionOutcome,
    judge_delay,
)
from .log_reader import MeetingStats, ReadResult
from .memory import MemoryEvaluation, SceneCoverage, evaluate_memory, scene_coverage
from .sections import (
    KIND_LABELS,
    STATUS_CUT_AT_END,
    STATUS_NOT_RETURNED,
    STATUS_RETURNED,
    Section,
    extract_sections,
    sections_table,
)
from .tables import JOB_LABELS, ROLE_LABELS, TRIGGER_LABELS, render_tables
from .values import (
    NO_VALUE,
    duration_text,
    elapsed_text,
    jst_text,
    megabytes_text,
    percentile,
    table,
)

# 開発環境の参考値。開発環境の測定レポート（2026 年 12 月 1〜2 日の測定）の対応表から写した値。
# 会議アプリ（Teams など）を動かさない状態の値で、目標の判定には使わない。
DEV_REFERENCE: Final = {
    "字幕の遅れ": (
        "中央値 12.27 秒・最大 26.75 秒。見本 116 件のうち 84 件が 10 秒を超えました。"
        "会議中に質問を作る間は、最大 125.87 秒"
    ),
    "2 時間連続の動作": "未検証（6 分の見本では、字幕は途切れませんでした）",
    "質問の作成時間": "単独 293.1 秒。通訳と同時（会議中）348.0 秒",
    "要約の作成時間": "2 時間分 35.9 分（既存の記録）。6 分の見本 298.4 秒",
    "会議開始時の待ち時間": "4.5〜5.7 秒（出荷するコンテナ）。作り直した直後の 1 回目は 36.7 秒",
    "メモリ": "会議中に質問を作る間の合計 4,437MB（配分 7.0GB の 62%）",
}

# 字幕の遅れの推移の、区切りの長さ（分）。
TREND_BUCKET_MINUTES: Final = 10

# 候補の手立て。届かない項目に添える。選ぶのは利用者。
REMEDIES: Final = {
    "字幕の遅れ": (
        "調整値の見直し（発話の区切りの長さの上限、文字起こしと翻訳が使う CPU の割り当て）／"
        "AI モデルの差し替え（文字起こしを、小さいモデルへ）／目標の緩和／高性能な PC"
    ),
    "2 時間連続の動作": (
        "届かなかった条件ごとの手立てに従います（字幕の遅れは上の行）。"
        "アプリ側の原因の中断は、エラーログから原因を調べて、アプリを直します"
    ),
    "質問の作成時間": (
        "質問が読む字幕の量を減らす／会議中の質問の作成に使う CPU の割り当ての見直し／"
        "AI モデルの差し替え／目標の緩和／高性能な PC"
    ),
    "要約の作成時間": (
        "要約のブロックの大きさ・文章生成モデルへ一度に渡す量の見直し／AI モデルの差し替え／"
        "目標の緩和／高性能な PC"
    ),
    "会議開始時の待ち時間": "AI モデルの差し替え（読み込みが軽いもの）／目標の緩和／高性能な PC",
    "メモリ": (
        "文章生成モデルへ一度に渡す量を減らす／それでも収まらないときは AI モデルの差し替え／"
        "目標（配分）の見直し／メモリの多い PC"
    ),
}


@dataclass(frozen=True)
class ItemRow:
    """目標と測った値の対応表の 1 行。"""

    name: str
    goal: str
    measured: str
    result: str


@dataclass(frozen=True)
class MeetingReport:
    """会議 1 件ぶんの、判定と値。"""

    meeting: MeetingStats
    delay: DelayJudgement
    continuity: ContinuityJudgement
    creation: list[CreationRow]
    startup: StartupWait
    memory: list[MemoryEvaluation]
    raw_sections: list[Section]
    items: list[ItemRow]


def build_meeting_report(
    meeting: MeetingStats,
    result: ReadResult,
    *,
    limit_s: float = DEFAULT_LIMIT_SECONDS,
    cutoff_minutes: float = DEFAULT_CUTOFF_MINUTES,
    gap_limit_s: float = DEFAULT_GAP_SECONDS,
) -> MeetingReport:
    """会議 1 件の判定を、すべて求める。"""
    jobs = list(result.jobs.values())
    delay = judge_delay(
        meeting,
        jobs,
        limit_s=limit_s,
        cutoff_minutes=cutoff_minutes,
        server_starts=result.server_start_times,
    )
    continuity = judge_continuity(meeting, result, delay, jobs, gap_limit_s=gap_limit_s)
    rows = creation_rows(meeting, jobs)
    startup = judge_startup_wait(meeting)
    memory = evaluate_memory(meeting)
    raw_sections = extract_sections(
        meeting,
        jobs,
        limit_s=limit_s,
        cutoff_s=delay.cutoff_s,
        server_starts=result.server_start_times,
    )
    items = [
        _delay_item(meeting, delay),
        _continuity_item(continuity),
        _creation_item(rows, QUESTION_JOB),
        _creation_item(rows, SUMMARY_JOB, meeting),
        _startup_item(startup),
        _memory_item(memory),
    ]
    return MeetingReport(meeting, delay, continuity, rows, startup, memory, raw_sections, items)


# --- 目標と測った値の対応表の行 ------------------------------------------------------------


def _delay_item(meeting: MeetingStats, delay: DelayJudgement) -> ItemRow:
    """字幕の遅れの行。"""
    counts = {STATUS_RETURNED: 0, STATUS_NOT_RETURNED: 0, STATUS_CUT_AT_END: 0}
    for outcome in delay.outcomes:
        counts[outcome.status] += 1
    sections_text = (
        f"除く区間 {len(delay.outcomes)} 個（戻った {counts[STATUS_RETURNED]}・"
        f"戻らなかった {counts[STATUS_NOT_RETURNED]}・"
        f"会議の終了で打ち切り {counts[STATUS_CUT_AT_END]}）"
    )
    if delay.judged_count:
        measured = (
            f"区間の外の字幕 {delay.judged_count} 件: 中央値 {_sec(delay.judged_median_s)}・"
            f"最大 {_sec(delay.judged_max_s)}・{delay.limit_s:g} 秒超 {len(delay.over_limit)} 件。"
            f"{sections_text}"
        )
    elif meeting.subtitles:
        measured = f"区間の外の字幕はありません。{sections_text}"
    else:
        measured = "判定に使える字幕がありません"
    if delay.unusable_count:
        measured += (
            f"。日時が読めない字幕の行が {delay.unusable_count} 件あります（判定に使えません）"
        )
    if delay.result == RESULT_REDO:
        measured += f"。測り直し: {delay.reasons[0]}"
    if delay.notes:
        measured += f"。注記: {delay.notes[0].split(': ')[0]}。判定は変えていません"
    return ItemRow(
        "字幕の遅れ",
        f"{delay.limit_s:g} 秒以内（除く区間の外。除く区間は、戻らなければ目標に届かない）",
        measured,
        delay.result,
    )


def _continuity_item(continuity: ContinuityJudgement) -> ItemRow:
    """2 時間連続の動作の行。"""
    parts = [f"{c.name}: {c.result}" for c in continuity.conditions]
    measured = f"会議の長さ {duration_text(continuity.duration_s)}。" + "／".join(parts)
    if continuity.result == RESULT_REDO and continuity.reasons:
        measured += f"。測り直し: {continuity.reasons[0]}"
    if continuity.quiet_gaps:
        measured += f"。要確認（無音の疑い）{len(continuity.quiet_gaps)} か所。判定は変えていません"
    if continuity.notes:
        measured += f"。注記: {continuity.notes[0].split(': ')[0]}。判定は変えていません"
    return ItemRow(
        "2 時間連続の動作",
        "2 時間、字幕が途切れず、遅れが目標に届き、終了後に要約ができる（仮置き）",
        measured,
        continuity.result,
    )


def _creation_item(
    rows: list[CreationRow], kind: str, meeting: MeetingStats | None = None
) -> ItemRow:
    """質問または要約の作成時間の行。"""
    if kind == QUESTION_JOB:
        name = "質問の作成時間"
        goal = f"ボタンを押してから {QUESTION_LIMIT_SECONDS / 60:g} 分以内（仮置き）"
    else:
        name = "要約の作成時間"
        length = None if meeting is None or meeting.duration_ms is None else meeting.duration_ms
        goal = "会議の長さの 4 分の 1 以内（仮置き）"
        if length is not None:
            goal += f"。この会議では {duration_text(length / 1000 * 0.25)}"
    targets = [row for row in rows if row.kind == kind]
    if kind == SUMMARY_JOB:
        at_end = [row for row in targets if row.scene == creation_rules.SCENE_SUMMARY_AT_END]
        targets = at_end or targets
    result = creation_rules.overall_result(rows, kind)
    if not targets:
        return ItemRow(name, goal, "作成の記録がありません（未測定）", result)
    pieces = [
        f"{row.scene} {duration_text(row.total_s)}（順番を待った時間 {duration_text(row.wait_s)}）"
        if row.total_s is not None
        else f"{row.scene} 終わりの記録なし"
        for row in targets
    ]
    return ItemRow(name, goal, f"{len(targets)} 件: " + "／".join(pieces), result)


def _startup_item(startup: StartupWait) -> ItemRow:
    """会議開始時の待ち時間の行。"""
    goal = (
        f"開始ボタンを押してから、字幕が出始めるまで {startup.limit_s / 60:g} 分以内（仮置き）。"
        "会議を作ってから、利用者が音声を流し始めるまでの時間を含む"
    )
    measured = (
        "最初の字幕の記録がありません"
        if startup.seconds is None
        else duration_text(startup.seconds)
    )
    return ItemRow("会議開始時の待ち時間", goal, measured, startup.result)


def _memory_item(evaluations: list[MemoryEvaluation]) -> ItemRow:
    """メモリの行。観測できた場面と、できなかった場面を並べ、もっとも配分に近かった場面を示す。"""
    goal = "場面ごとの配分に収まる（会議中 2.5GB・会議中に質問を作っている間 7.0GB など。仮置き）"
    result = memory_rules.overall_result(evaluations)
    coverage = scene_coverage(evaluations)
    seen = [c.scene for c in coverage if c.observed_count]
    unseen = [c.scene for c in coverage if not c.observed_count]
    scenes = (
        f"観測できた場面 {len(seen)}／{len(coverage)}"
        + (f"（{'・'.join(seen)}）" if seen else "")
        + (f"。観測できなかった場面: {'・'.join(unseen)}" if unseen else "")
    )
    measured_items = [item for item in evaluations if item.ratio is not None]
    if not measured_items:
        return ItemRow("メモリ", goal, f"配分と比べられる記録がありません。{scenes}", result)
    worst = max(measured_items, key=lambda item: item.ratio or 0.0)
    measured = (
        f"{scenes}。もっとも配分に近い場面は「{worst.scene}」。4 プロセスの合計 "
        f"{megabytes_text(worst.total_mb)}MB／配分 {megabytes_text(worst.budget_mb)}MB"
        f"（{(worst.ratio or 0) * 100:.0f}%）"
    )
    if result == RESULT_PARTIAL and any(c.strictest and not c.observed_count for c in coverage):
        measured += "。配分が最も厳しい場面を観測できていないため、収まったとは言えません"
    return ItemRow("メモリ", goal, measured, result)


def _sec(seconds: float | None) -> str:
    """秒の値。「4.00 秒」の形。値が無ければ「—」。"""
    return NO_VALUE if seconds is None else f"{seconds:.2f} 秒"


# --- 報告書全体 ------------------------------------------------------------------------


def render_report(
    result: ReadResult,
    *,
    limit_s: float = DEFAULT_LIMIT_SECONDS,
    cutoff_minutes: float = DEFAULT_CUTOFF_MINUTES,
    gap_limit_s: float = DEFAULT_GAP_SECONDS,
    generated_at: float | None = None,
) -> str:
    """報告書（Markdown）を作る。会議が 1 件も無いときは、会議が無いことだけを書く。

    Args:
        result: read_logs の結果。
        limit_s: 字幕の遅れの目標（秒）。
        cutoff_minutes: 打ち切りの基準時刻。会議の終了の何分前か（仮置き）。
        gap_limit_s: 字幕の間隔の基準（秒。仮置き）。
        generated_at: 報告書を作った日時（エポック秒）。None なら書かない。
    """
    reports = [
        build_meeting_report(
            meeting, result, limit_s=limit_s, cutoff_minutes=cutoff_minutes, gap_limit_s=gap_limit_s
        )
        for meeting in result.meetings.values()
    ]
    out: list[str] = ["# 実際に使う状態での性能の測定結果", ""]
    if generated_at is not None:
        out.append(f"作成: {jst_text(generated_at)}。処理ログの集計コマンドが作りました。")
        out.append("")
    out.extend(_conclusion(reports, result))
    for report in reports:
        out.extend(_meeting_section(report, limit_s, cutoff_minutes, gap_limit_s))
    out.extend(_conditions(limit_s, cutoff_minutes, gap_limit_s))
    out.extend(_appendix(reports, result, limit_s))
    return "\n".join(out).rstrip("\n") + "\n"


def _conclusion(reports: list[MeetingReport], result: ReadResult) -> list[str]:
    """結論（要対応か）。"""
    out = ["## 結論（要対応か）", ""]
    if not reports:
        out.extend(
            ["会議の記録が見つかりませんでした。ログのファイルと会議番号を確かめてください。", ""]
        )
        return out
    for report in reports:
        out.extend(_conclusion_of(report))
    out.append(
        f"読んだ行は {result.lines} 行（処理ログ {result.processing_lines} 行）です。"
        "会議の内容（字幕・要約・質問の本文）は、ログに出ていないため、この報告にもありません。"
    )
    out.append("")
    if len(reports) > 1:
        header = ["会議", *(item.name for item in reports[0].items)]
        rows = [[f"`{r.meeting.meeting_id}`", *(item.result for item in r.items)] for r in reports]
        out.extend(table(header, rows))
        out.append("")
    return out


def _conclusion_of(report: MeetingReport) -> list[str]:
    """会議 1 件の結論。要対応・測り直し・測れていない項目を、先に書く。"""
    by_result: dict[str, list[str]] = {
        RESULT_NG: [],
        RESULT_REDO: [],
        RESULT_PARTIAL: [],
        RESULT_UNMEASURED: [],
    }
    for item in report.items:
        if item.result in by_result:
            by_result[item.result].append(item.name)
    identity = f"会議 `{report.meeting.meeting_id}`"
    ng, redo = by_result[RESULT_NG], by_result[RESULT_REDO]
    partial, unmeasured = by_result[RESULT_PARTIAL], by_result[RESULT_UNMEASURED]
    lines: list[str] = []
    if ng:
        lines.append(f"- {identity}: **要対応です。** 目標に届かない項目は、{'・'.join(ng)}です。")
    elif redo or partial or unmeasured:
        lines.append(f"- {identity}: 目標に届かない項目はありません。")
    else:
        lines.append(f"- {identity}: **要対応の項目はありません。** すべての目標に届きました。")
    if redo:
        lines.append(
            f"  - 測り直しが要る項目は、{'・'.join(redo)}です。理由は、下の各節にあります。"
        )
    if partial:
        lines.append(
            f"  - 一部だけ測れた項目は、{'・'.join(partial)}です。"
            "観測できた場面と、できなかった場面は、下の各節にあります。"
        )
    if unmeasured:
        lines.append(f"  - 測れていない項目は、{'・'.join(unmeasured)}です。")
    checks = _checks(report)
    if checks:
        lines.append(
            "  - 要確認（判定は変えていません。「要対応」の理由にしません）: " + "／".join(checks)
        )
    if _decision_pieces(report):
        lines.append(
            "  - 利用者に決めてほしいことと、候補の手立ては、"
            "「原因の推測と、候補の手立て（意見）」の節にあります。"
        )
    lines.append("")
    return lines


def _checks(report: MeetingReport) -> list[str]:
    """要確認の項目。判定は変えない。無音の疑いの箇所と、手順の抜け。"""
    checks: list[str] = []
    quiet = report.continuity.quiet_gaps
    if quiet:
        checks.append(
            f"字幕が {report.continuity.gap_limit_s:g} 秒を超えて出ず、その間、音声が届いていない"
            f"箇所が {len(quiet)} か所あります（無音の疑い）。"
            "その間、音声が流れていたかを確かめます"
        )
    for note in report.delay.notes:
        checks.append(f"{note.split(': ')[0]}。会議中に質問を作るかは、利用者の判断待ちです")
    return checks


def _meeting_section(
    report: MeetingReport, limit_s: float, cutoff_minutes: float, gap_limit_s: float
) -> list[str]:
    """会議 1 件の節。"""
    meeting = report.meeting
    out = [f"## 会議 `{meeting.meeting_id}`", ""]
    out.append(
        f"- 開始: {jst_text(meeting.started_s)}。"
        f"長さ: {duration_text(_seconds(meeting.duration_ms))}。"
        f"終わり方: {_outcome(meeting)}。字幕: {meeting.subtitle_count} 件"
    )
    out.append("")
    out.extend(_target_table(report))
    out.extend(_facts(report, limit_s, cutoff_minutes))
    out.extend(_opinions(report))
    return out


def _seconds(milliseconds: float | None) -> float | None:
    return None if milliseconds is None else milliseconds / 1000


def _outcome(meeting: MeetingStats) -> str:
    if meeting.outcome == "meeting_ended":
        return "終了"
    if meeting.outcome == "meeting_interrupted":
        return "中断"
    return "終わりの記録なし"


def _target_table(report: MeetingReport) -> list[str]:
    """目標と、実際に使う状態で測った値の対応表。開発環境の参考値を、別の列に並べる。"""
    out = ["### 目標と、測った値", ""]
    out.append(
        "「測った値」は、この会議のログから集計した値です。「開発環境の参考値」は、会議アプリを動かさない"
        "開発環境で、先に測った値です。目標に届いたかの判定には、「測った値」だけを使います。"
    )
    out.append("")
    rows = [
        [
            item.name,
            item.goal,
            item.measured,
            f"**{item.result}**",
            DEV_REFERENCE.get(item.name, NO_VALUE),
        ]
        for item in report.items
    ]
    out.extend(table(["項目", "目標", "測った値", "判定", "開発環境の参考値"], rows))
    out.append("")
    return out


# --- 測った値の内訳（事実） ----------------------------------------------------------------


def _facts(report: MeetingReport, limit_s: float, cutoff_minutes: float) -> list[str]:
    """測った値の内訳（事実）。"""
    out = ["### 測った値の内訳（事実）", ""]
    out.extend(_delay_facts(report, limit_s, cutoff_minutes))
    out.extend(_creation_facts(report))
    out.extend(_startup_and_memory_facts(report))
    out.extend(_continuity_facts(report))
    return out


def _delay_facts(report: MeetingReport, limit_s: float, cutoff_minutes: float) -> list[str]:
    """字幕の遅れの内訳。"""
    delay = report.delay
    meeting = report.meeting
    out = ["#### 字幕の遅れ", ""]
    out.append(f"判定: **{delay.result}**。")
    out.append("")
    for reason in delay.reasons:
        out.append(f"- {reason}")
    if delay.reasons:
        out.append("")
    if delay.unusable_count:
        out.append(
            f"日時が読めず、判定に使えなかった字幕の行: {delay.unusable_count} 件。"
            "遅れが大きい字幕が含まれていた可能性があるため、判定は測り直しにしています。"
        )
        out.append("")
    for note in delay.notes:
        out.append(f"注記: {note}。")
        out.append("")
    out.append(
        "区間の外の字幕（判定の対象）: "
        f"{delay.judged_count} 件。中央値 {_sec(delay.judged_median_s)}、"
        f"95 パーセンタイル {_sec(delay.judged_p95_s)}、最大 {_sec(delay.judged_max_s)}、"
        f"{limit_s:g} 秒を超えた字幕 {len(delay.over_limit)} 件。"
        f"区間の内にあり、判定から除いた字幕 {delay.in_section_count} 件。"
        f"会議の開始から 2 時間を超えて届き、判定しない字幕 {delay.after_window_count} 件。"
    )
    out.append("")
    out.extend(_section_table(delay, meeting, cutoff_minutes))
    out.extend(_over_limit_stages(delay))
    out.extend(_trend(report, delay))
    return out


def _section_table(
    delay: DelayJudgement, meeting: MeetingStats, cutoff_minutes: float
) -> list[str]:
    """除く区間ごとの、最大の遅れと、戻るまでの時間。2 つを別の列にする。"""
    out = ["##### 除く区間ごとの、最大の遅れと、戻るまでの時間", ""]
    if not delay.outcomes:
        out.extend(["区間を切り出せませんでした（会議の開始または終了の記録がありません）。", ""])
        return out
    out.append(
        "時刻は、会議の開始からの経過時間（時:分:秒）です。「戻るまでの時間」は、原因が終わった時点から、"
        f"遅れが {delay.limit_s:g} 秒以内へ戻るまでの時間です。会議の終了までに戻った区間の長さに、"
        "上限は置いていません。"
    )
    out.append("")
    rows = [_section_row(outcome, meeting) for outcome in delay.outcomes]
    out.extend(
        table(
            [
                "区間の種類",
                "始まり",
                "原因が終わった時点",
                "区間の終わり",
                "最大の遅れ",
                "戻るまでの時間",
                "区間の中の字幕",
                "結末",
            ],
            rows,
        )
    )
    out.append("")
    out.append(
        "- 結末の「戻らなかった」は、会議の終了までに遅れが目標以内へ戻らなかった区間です。"
        "判定から除かず、目標に届かないと判定します。"
    )
    out.append(
        f"- 「会議の終了で打ち切り」は、打ち切りの基準時刻（会議の終了の {cutoff_minutes:g} 分前。"
        "仮置き）より後に受け付けた、質問の作成による区間です。判定から除いたままにします。"
    )
    out.append("")
    return out


def _section_row(outcome: SectionOutcome, meeting: MeetingStats) -> list[str]:
    """除く区間 1 つの行。"""
    section = outcome.section
    origin = meeting.started_s
    kinds = "＋".join(KIND_LABELS.get(kind, kind) for kind in section.kinds)
    if outcome.status == STATUS_RETURNED:
        back = duration_text(outcome.return_seconds)
    elif outcome.status == STATUS_NOT_RETURNED:
        back = "戻らなかった"
    elif outcome.cut_seconds is None:
        back = "会議の終了で打ち切り"
    elif outcome.cut_seconds >= 0:
        back = (
            "会議の終了で打ち切り"
            f"（作成ジョブの終了から会議の終了まで {duration_text(outcome.cut_seconds)}）"
        )
    else:
        back = (
            "会議の終了で打ち切り"
            f"（作成ジョブは、会議の終了の {duration_text(-outcome.cut_seconds)} 後に終了）"
        )
    return [
        kinds,
        elapsed_text(section.start_s, origin),
        elapsed_text(section.cause_end_s, origin),
        elapsed_text(section.end_s, origin),
        _sec(outcome.max_delay_s),
        back,
        str(outcome.subtitle_count),
        outcome.status,
    ]


def _over_limit_stages(delay: DelayJudgement) -> list[str]:
    """目標を超えた字幕（区間の外）の、段ごとの時間の中央値。"""
    if not delay.over_limit:
        return []
    stages = {
        "待ち": [s.wait_ms for s in delay.over_limit if s.wait_ms is not None],
        "文字起こし": [s.transcribe_ms for s in delay.over_limit if s.transcribe_ms is not None],
        "翻訳": [s.translate_ms for s in delay.over_limit if s.translate_ms is not None],
    }
    cells = [
        f"{name} {median(values) / 1000:.2f} 秒" if values else f"{name} {NO_VALUE}"
        for name, values in stages.items()
    ]
    return [
        f"区間の外で目標を超えた字幕 {len(delay.over_limit)} 件の、段ごとの時間の中央値: "
        + "、".join(cells)
        + "。",
        "",
    ]


def _trend(report: MeetingReport, delay: DelayJudgement) -> list[str]:
    """字幕の遅れの推移。会議の開始から 10 分ごと。"""
    meeting = report.meeting
    origin = meeting.started_s
    if origin is None or not meeting.subtitles:
        return []
    width = TREND_BUCKET_MINUTES * 60
    buckets: dict[int, list[tuple[float, bool, bool]]] = {}
    groups = [outcome.section for outcome in delay.outcomes]
    # 「区間の外で目標を超えた」は、判定と同じ規則（2 時間以内に届いた発話だけ）で数える。
    over_ids = {id(subtitle) for subtitle in delay.over_limit}
    for subtitle in meeting.subtitles:
        if subtitle.sent_s is None or subtitle.delay_ms is None:
            continue
        index = max(int((subtitle.sent_s - origin) // width), 0)
        inside = any(group.contains(subtitle.sent_s) for group in groups)
        buckets.setdefault(index, []).append(
            (subtitle.delay_ms / 1000, inside, id(subtitle) in over_ids)
        )
    rows = []
    for index in sorted(buckets):
        values = buckets[index]
        delays = [delay_s for delay_s, _, _ in values]
        over = sum(1 for _, _, counted in values if counted)
        rows.append(
            [
                f"{index * TREND_BUCKET_MINUTES}〜{(index + 1) * TREND_BUCKET_MINUTES} 分",
                str(len(values)),
                _sec(median(delays)),
                _sec(percentile(delays, 95)),
                _sec(max(delays)),
                str(sum(1 for _, inside, _ in values if inside)),
                str(over),
            ]
        )
    out = [
        f"##### 字幕の遅れの推移（会議の開始から {TREND_BUCKET_MINUTES} 分ごと。"
        "字幕を画面へ送った日時で分ける）",
        "",
    ]
    out.extend(
        table(
            [
                "経過時間",
                "字幕の件数",
                "遅れの中央値",
                "95 パーセンタイル",
                "最大",
                "区間の内",
                f"区間の外で {delay.limit_s:g} 秒超",
            ],
            rows,
        )
    )
    out.append("")
    return out


def _creation_facts(report: MeetingReport) -> list[str]:
    """質問・要約の作成時間と、順番を待った時間。"""
    out = ["#### 作成時間と、順番を待った時間", ""]
    if not report.creation:
        out.extend(["この会議の質問・要約の作成の記録はありません。", ""])
        return out
    out.append(
        "作成時間は、受け付けから保存までの時間で、順番を待った時間を含みます。目標は、この時間で判定します。"
        "「待ちを除く」は、作成時間から順番を待った時間を引いた値です。起動は、生成ワーカーの起動に"
        "かかった時間で、AI モデルの読み込みを含みます（起動しなかった作成ジョブは「—」）。"
    )
    out.append("")
    rows = [
        [
            row.scene,
            duration_text(row.total_s),
            duration_text(row.wait_s),
            duration_text(row.work_s),
            f"{duration_text(row.startup_s)}（読み込み {duration_text(row.load_s)}）"
            if row.startup_s is not None
            else NO_VALUE,
            duration_text(row.limit_s),
            _creation_status(row),
        ]
        for row in report.creation
    ]
    out.extend(
        table(
            ["場面", "作成時間", "順番を待った時間", "待ちを除く", "起動", "目標", "判定"],
            rows,
        )
    )
    out.append("")
    out.append(
        "作成時間と順番を待った時間は、判定と同じ値です。会議のあとに押した質問のうち、"
        "要約の作成中に押したものは、要約がブロックの区切りで順番を譲るのを待つため、待ちが長くなることがあります。"
    )
    out.append("")
    return out


def _creation_status(row: CreationRow) -> str:
    """作成ジョブの判定の欄。失敗は、その旨を添える。"""
    if row.status is not None and row.status != "succeeded":
        return f"{row.result}（作成に失敗）"
    return row.result


def _startup_and_memory_facts(report: MeetingReport) -> list[str]:
    """会議開始時の待ち時間と、メモリ。"""
    startup = report.startup
    out = ["#### 会議開始時の待ち時間", ""]
    if startup.seconds is None:
        out.extend(["最初の字幕の記録がありません。", ""])
    else:
        out.extend(
            [
                f"会議を作ってから、最初の字幕を画面へ送るまで {duration_text(startup.seconds)}"
                f"（目標 {duration_text(startup.limit_s)}。仮置き）。判定: **{startup.result}**。"
                "ブラウザーの共有の確認に答えている時間は含みません。"
                "会議を作ってから、利用者が音声を流し始めるまでの時間も入ります"
                "（「会議中」の画面に移ってから、音声を流し始めるのが遅いと、長くなります）。",
                "",
            ]
        )
    out.extend(["#### メモリの使用量", ""])
    out.extend(_memory_scenes(report))
    if not report.memory:
        out.extend(["メモリの記録（process_memory）はありません。", ""])
        return out
    out.append(
        "合計は、アプリサーバー・通訳ワーカー・生成ワーカー・変換プロセスの常駐メモリの和です"
        "（コンテナ全体は、ファイルのキャッシュを含むため、比べません）。"
        "配分は、設計書の仮置きの上限です。1GB は 1,024MB として数えます。"
        "最大値の合計は、各プロセスのこれまでの最大の和で、同じ時点の値ではありません（参考）。"
    )
    out.append("")
    rows = [_memory_row(item, report.meeting) for item in report.memory]
    out.extend(
        table(
            [
                "時点",
                "場面",
                "プロセスごとの常駐（MB）",
                "合計（MB）",
                "配分（MB）",
                "割合",
                "最大値の合計（MB。同じ時点の値ではない）",
                "判定",
            ],
            rows,
        )
    )
    out.append("")
    return out


def _memory_scenes(report: MeetingReport) -> list[str]:
    """メモリの、観測できた場面と、観測できなかった場面。"""
    coverage = scene_coverage(report.memory)
    result = memory_rules.overall_result(report.memory)
    out = [f"判定: **{result}**。"]
    out.append("")
    out.append(
        "実際に使う状態の測定では、次の 3 つの場面が起きます。配分が最も厳しいのは、"
        "会議中に質問を作っている場面です（アプリが使えるメモリ約 8GB に対して、配分 7.0GB）。"
        "観測できなかった場面があるときは、配分に収まったとは言えないため、"
        "「一部だけ測定」にします。"
    )
    out.append("")
    out.extend(
        table(
            ["メモリの場面", "配分（MB）", "観測", "最も高い使用率", "備考"], _scene_rows(coverage)
        )
    )
    out.append("")
    return out


def _scene_rows(coverage: list[SceneCoverage]) -> list[list[str]]:
    """場面の表の行。"""
    return [
        [
            entry.scene,
            megabytes_text(entry.budget_mb),
            f"観測できた（{entry.observed_count} 回）" if entry.observed_count else "観測なし",
            "—" if entry.worst_ratio is None else f"{entry.worst_ratio * 100:.0f}%",
            "配分に最も余裕が無い場面" if entry.strictest else "",
        ]
        for entry in coverage
    ]


def _memory_row(item: MemoryEvaluation, meeting: MeetingStats) -> list[str]:
    """メモリの使用量のまとまり 1 つの行。"""
    snapshot = item.snapshot
    moment = TRIGGER_LABELS.get(snapshot.trigger, snapshot.trigger)
    if snapshot.job_type is not None:
        moment += f"（{JOB_LABELS.get(snapshot.job_type, snapshot.job_type)}）"
    detail = "、".join(
        f"{ROLE_LABELS.get(row.role, row.role)} {megabytes_text(row.resident_mb)}"
        for row in snapshot.rows
        if row.role != "container"
    )
    ratio = "—" if item.ratio is None else f"{item.ratio * 100:.0f}%"
    return [
        f"{moment}（開始から {elapsed_text(snapshot.at_s, meeting.started_s)}）",
        item.scene or "配分の表に無い組み合わせ",
        detail or NO_VALUE,
        megabytes_text(item.total_mb),
        megabytes_text(item.budget_mb),
        ratio,
        megabytes_text(item.peak_total_mb),
        item.result,
    ]


def _continuity_facts(report: MeetingReport) -> list[str]:
    """2 時間連続の動作の内訳。"""
    continuity = report.continuity
    out = ["#### 2 時間連続の動作", ""]
    out.append(f"判定: **{continuity.result}**（目標は仮置きです）。")
    out.append("")
    for reason in continuity.reasons:
        out.append(f"- {reason}")
    if continuity.reasons:
        out.append("")
    out.extend(
        table(
            ["条件", "結果", "内容"], [[c.name, c.result, c.detail] for c in continuity.conditions]
        )
    )
    out.append("")
    if continuity.interruption is not None:
        out.append(f"中断の原因（ログから見分けた結果）: {continuity.interruption.description}。")
        if continuity.interruption.cause == CAUSE_APP:
            out.append(
                "アプリの停止の知らせは、アプリが自分で止まった場合も、コンテナを止めた場合も、同じ形で"
                "ログに出ます。PC の停止やスリープが原因ではなかったかを、利用者に確かめます。"
            )
        out.append("")
    out.extend(_error_table(report))
    gaps = [*continuity.gaps, *continuity.quiet_gaps]
    if gaps:
        out.extend(
            [
                f"字幕の間隔が基準（{continuity.gap_limit_s:g} 秒）を超えた箇所（除く区間の中も"
                "含みます）。間隔のあとの字幕の先頭の音声が、間隔の始まりより前に届いていた箇所は、"
                "音声がたまっていた停滞で、目標に届かないにします。始まりより後に届いた箇所と、"
                "最後の字幕から会議の終了までの間は、音声が届いていない無音の疑いで、判定は変えず、"
                "要確認にします。",
                "",
            ]
        )
        origin = report.meeting.started_s
        out.extend(
            table(
                ["間隔の種類", "始まり", "終わり", "間隔"],
                [
                    [
                        "無音の疑い（要確認）"
                        if gap.kind == GAP_QUIET
                        else "音声がたまっていた（不合格）",
                        elapsed_text(gap.start_s, origin),
                        elapsed_text(gap.end_s, origin),
                        duration_text(gap.seconds),
                    ]
                    for gap in sorted(gaps, key=lambda item: item.start_s)
                ],
            )
        )
        out.append("")
    return out


def _error_table(report: MeetingReport) -> list[str]:
    """この会議の、エラーログのコードと件数。字幕が途切れないの判定に使うかも示す。"""
    counts = report.continuity.error_counts
    if not counts:
        return ["この会議のエラーログは、ありません。", ""]
    out = ["この会議のエラーログ（会議番号つき）の、コードと件数", ""]
    rows = [[code, str(count), _error_use(code)] for code, count in counts]
    out.extend(table(["エラーコード", "件数", "字幕が途切れないの判定"], rows))
    out.append("")
    return out


def _error_use(code: str) -> str:
    """エラーコードを、字幕が途切れないの判定に使うか。"""
    if code in BREAKING_ERRORS:
        return "使う（目標に届かない）"
    if code == WORKER_UNAVAILABLE_ERROR:
        return "使う（アプリ側の中断）"
    return "使わない"


# --- 原因の推測と、候補の手立て（意見） -------------------------------------------------------


def _opinions(report: MeetingReport) -> list[str]:
    """原因の推測と、候補の手立て。事実とは別の節にする。"""
    out = ["### 原因の推測と、候補の手立て（意見）", ""]
    out.append("この節は、測った値からの推測と提案です。測った値そのものではありません。")
    out.append("")
    problems = [item for item in report.items if item.result == RESULT_NG]
    if not problems:
        out.extend(["目標に届かない項目がないため、候補の手立ては要りません。", ""])
    else:
        out.extend(
            table(
                ["届かない項目", "候補の手立て（選ぶのは利用者）"],
                [[i.name, REMEDIES[i.name]] for i in problems],
            )
        )
        out.append("")
        out.extend(_guesses(report))
    out.extend(_decisions(report))
    return out


def _guesses(report: MeetingReport) -> list[str]:
    """届かない項目の、原因の推測。測った値から言えることだけを、推測と明記して書く。"""
    out: list[str] = []
    delay = report.delay
    if delay.over_limit:
        stages = {
            "待ち": [s.wait_ms for s in delay.over_limit if s.wait_ms is not None],
            "文字起こし": [
                s.transcribe_ms for s in delay.over_limit if s.transcribe_ms is not None
            ],
            "翻訳": [s.translate_ms for s in delay.over_limit if s.translate_ms is not None],
        }
        medians = {name: median(values) / 1000 for name, values in stages.items() if values}
        if medians:
            longest = max(medians, key=lambda name: medians[name])
            note = {
                "待ち": "処理が音声に追いついていない（処理待ちの音声がたまっている）",
                "文字起こし": "文字起こしに時間がかかっている",
                "翻訳": "翻訳に時間がかかっている",
            }[longest]
            out.append(
                f"- 字幕の遅れ（推測）: 目標を超えた字幕では、「{longest}」の時間が最も長い"
                f"（中央値 {medians[longest]:.2f} 秒）ため、{note}可能性があります。"
            )
    for row in report.creation:
        if row.result == RESULT_NG and row.total_s is not None and row.wait_s is not None:
            share = row.wait_s / row.total_s if row.total_s else 0.0
            if share >= 0.3:
                out.append(
                    f"- {row.scene}（推測）: 作成時間のうち、"
                    f"順番を待った時間が {share * 100:.0f}% あります。"
                    "ほかの作成や、要約のブロックの区切りを待った可能性があります。"
                )
    if out:
        out.append("")
    return out


def _decision_pieces(report: MeetingReport) -> list[str]:
    """利用者に決めてほしいこと。戻った区間の長さの受け入れと、届かない項目への対応。"""
    pieces: list[str] = []
    returned = [o for o in report.delay.outcomes if o.status == STATUS_RETURNED]
    if returned:
        text = "、".join(
            f"{'＋'.join(KIND_LABELS.get(k, k) for k in o.section.kinds)}"
            f"（最大の遅れ {_sec(o.max_delay_s)}、戻るまで {duration_text(o.return_seconds)}）"
            for o in returned
        )
        pieces.append(
            "会議の終了までに戻った区間の長さには、上限を置いていません。"
            f"次の長さを受け入れるかを決めてください: {text}。"
        )
    if any(o.status == STATUS_CUT_AT_END for o in report.delay.outcomes):
        pieces.append(
            "会議の終了で打ち切った区間があります。"
            "打ち切りの基準時刻（仮置き）でよいかを決めてください。"
        )
    if any(item.result == RESULT_NG for item in report.items):
        pieces.append(
            "目標に届かない項目について、手立て（調整値の見直し・AI モデルの差し替え・"
            "目標の緩和・高性能な PC）を決めてください。"
            "調整値または AI モデルを変えたときは、測り直します。"
        )
    if any(item.result == RESULT_REDO for item in report.items):
        pieces.append("測り直しの項目があります。手順書のとおりに測り直します。")
    return pieces


def _decisions(report: MeetingReport) -> list[str]:
    """利用者に決めてほしいことの節。"""
    pieces = _decision_pieces(report) or ["決めてほしいことはありません。"]
    return ["**利用者に決めてほしいこと**", "", *(f"- {piece}" for piece in pieces), ""]


# --- 測定の条件と付録 ------------------------------------------------------------------------


def _conditions(limit_s: float, cutoff_minutes: float, gap_limit_s: float) -> list[str]:
    """判定に使った値。仮置きの値は、仮置きと書く。"""
    out = ["## 測定の条件", ""]
    out.extend(
        table(
            ["値", "この報告で使った値", "出どころ"],
            [
                [
                    "字幕の遅れの目標",
                    f"{limit_s:g} 秒以内（ちょうどは目標以内）",
                    "利用者が決めた目標",
                ],
                [
                    "判定の対象の字幕",
                    f"会議の開始から {WINDOW_SECONDS / 3600:g} 時間以内に、先頭の音声が届いた発話",
                    "設計書",
                ],
                [
                    "打ち切りの基準時刻",
                    f"会議の終了の {cutoff_minutes:g} 分前（仮置き）",
                    "設計書（仮置き）",
                ],
                [
                    "質問の作成時間の目標",
                    f"{QUESTION_LIMIT_SECONDS / 60:g} 分以内（仮置き）",
                    "要件（仮置き）",
                ],
                ["要約の作成時間の目標", "会議の長さの 4 分の 1 以内（仮置き）", "要件（仮置き）"],
                [
                    "会議開始時の待ち時間の目標",
                    f"{STARTUP_LIMIT_SECONDS / 60:g} 分以内（仮置き）",
                    "要件（仮置き）",
                ],
                [
                    "字幕の間隔の基準",
                    f"{gap_limit_s:g} 秒（仮置き）。これを超えて字幕が出ない箇所のうち、"
                    "音声がたまっていたものを不合格、音声が届いていないもの（無音の疑い）を"
                    "要確認として数える",
                    "この集計コマンドで決めた値（設計書にはありません）",
                ],
                [
                    "メモリの配分",
                    "設計書の、利用時の場面ごとの上限（仮置き）。1GB は 1,024MB",
                    "設計書（仮置き）",
                ],
            ],
        )
    )
    out.append("")
    out.append(
        "区間の規則と、判定の規則は、基本設計書の非機能要件設計書「字幕の遅れの判定から除く区間」にあります。"
        "日時は、処理ログの日時です。時間の長さは、アプリが単調増加時計で求めた値を使います。"
    )
    out.append("")
    return out


def _appendix(reports: Iterable[MeetingReport], result: ReadResult, limit_s: float) -> list[str]:
    """付録。切り出した区間（まとめる前）と、区間を切らない集計。"""
    out = ["## 付録", ""]
    for report in reports:
        out.extend(sections_table(report.meeting, report.raw_sections, level=3))
    out.append("### 区間を切らない集計（参考）")
    out.append("")
    out.append(
        "すべての字幕を数えた、参考の集計です。字幕の遅れの判定から除く区間の規則を適用していないため、"
        "目標に届いたかの判定には使えません。判定は、上の「字幕の遅れ」の節にあります。"
    )
    out.append("")
    out.extend(render_tables(result, limit_s, level=4))
    return out


__all__ = ["MeetingReport", "build_meeting_report", "render_report"]
