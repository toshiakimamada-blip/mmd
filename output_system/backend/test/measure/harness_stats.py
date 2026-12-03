"""測定ハーネスの集計と表の組み立て。プロセスも時計も使わない、純粋な計算だけを置く。

3 つの測定コマンド（measure_interpreter.py・measure_generation.py・measure_concurrent.py）が使う。
数え方は、処理ログの集計コマンド（tools/summarize_processing_log.py）と同じにしている。

- 中央値: 小さい順に並べて、真ん中の値（件数が偶数のときは、真ん中の 2 つの平均）
- 95 パーセンタイル: 最近順位法。小さい順に並べた ceil(0.95 × 件数) 番目の値（実際に出た値）
- 10 秒を超えた件数: 遅れが 10 秒より長い字幕の件数（ちょうど 10 秒は数えない）

目標と配分の値は、基本設計書の非機能要件設計書にある。値を変えるときは、設計書と一緒に直す。
"""

import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Final

# 処理ログの集計コマンド（標準ライブラリだけの 1 ファイル）の、目標の秒数・百分位・その計算を、
# そのまま使う。2 つの道具で、目標と 95 パーセンタイルの意味が食い違わないようにするため。
_TOOLS_DIR = Path(__file__).resolve().parents[3] / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.append(str(_TOOLS_DIR))
from summarize_processing_log import (  # noqa: E402
    DEFAULT_LIMIT_SECONDS,
    PERCENTILE,
    percentile,
)

# --- 目標と配分（基本設計書の非機能要件設計書） --------------------------------------

# 字幕の遅れの目標（秒）。処理ログの集計コマンドの既定と同じ値。
DELAY_TARGET_SECONDS: Final = DEFAULT_LIMIT_SECONDS
# 質問の作成時間の目標（秒）。ボタンを押してから 3 分以内（モデルの読み込みを含む）。
QUESTION_TARGET_SECONDS: Final = 180.0
# 要約の作成時間の目標は、会議の長さの 1/4。
SUMMARY_TARGET_DIVISOR: Final = 4
# 会議の長さが分からないときの見立て。字幕 1 行を 4.8 秒の発言とみなす（2 時間で約 1,500 行）。
SECONDS_PER_LINE: Final = 4.8

# 字幕の遅れの配分（仮置き）。秒。
ALLOCATION_SEGMENT: Final = 5.0
ALLOCATION_TRANSCRIBE: Final = 3.0
ALLOCATION_TRANSLATE: Final = 1.0
ALLOCATION_SAVE_NOTIFY: Final = 0.5
ALLOCATION_MARGIN: Final = 0.5

# 1GB = 1,024MB（設計書が、メモリの総量 7,767MB を 7.6GB と書く数え方と同じ）。
MB_PER_GB: Final = 1024.0
# 配分の表にある、アプリサーバーの実測の値の既定（MB）。docs/measurement.md の、出荷するコンテナの
# 会議の中断の記録（常駐メモリの最大 55.1MB）。測定のハーネスは、アプリサーバーを通さないため、
# この値を足して、配分の合計と比べる。
APP_SERVER_REFERENCE_MB: Final = 55.1

NO_VALUE: Final = "—"


@dataclass(frozen=True, slots=True)
class MemoryAllocation:
    """メモリの配分（仮置きの上限）の 1 つの場面。単位は GB。"""

    scenario: str
    app_server_gb: float
    interpreter_gb: float
    generation_gb: float
    # 測定のハーネスの外にある分（自動テスト時の、開発用のコンテナとテスト用のブラウザー）。
    other_gb: float

    @property
    def total_gb(self) -> float:
        return self.app_server_gb + self.interpreter_gb + self.generation_gb + self.other_gb


# 会議中に質問を作っている場面（余裕が最も小さい）。非機能要件設計書「メモリの配分」。
ALLOCATIONS: Final = (
    MemoryAllocation("利用時", 0.5, 2.0, 4.5, 0.0),
    MemoryAllocation("自動テスト時", 0.3, 1.5, 3.5, 1.6 + 0.5),
)


# --- 集計 ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Spread:
    """値の並びの、件数・中央値・95 パーセンタイル・最大。"""

    count: int
    median: float
    p95: float
    maximum: float


def spread(values: Sequence[float]) -> Spread | None:
    """値の件数・中央値・95 パーセンタイル（最近順位法）・最大を求める。値が無ければ None。"""
    if not values:
        return None
    p95 = percentile(list(values), PERCENTILE)
    assert p95 is not None
    return Spread(count=len(values), median=float(median(values)), p95=p95, maximum=max(values))


def count_over(values: Iterable[float], limit: float) -> int:
    """limit より大きい値の件数。ちょうど limit は数えない。"""
    return sum(1 for value in values if value > limit)


# --- 字幕 1 件 -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubtitleRecord:
    """通訳エンジンが返した字幕 1 件と、測った時間。時刻は、音声を送り始めた時点からの秒数。"""

    index: int
    # 音声の先頭から、この区切りの先頭までの位置（秒）。
    start_seconds: float
    # 発話の区切りの音声の長さ（秒）。
    audio_seconds: float
    english: str
    japanese: str | None
    # 段ごとの時間（秒）。通訳ワーカーが測った値。
    wait_seconds: float
    transcribe_seconds: float
    translate_seconds: float
    # 先頭の音声を送った時刻と、字幕を受け取った時刻（秒）。同じ時計（単調増加時計）の値。
    sent_seconds: float
    arrived_seconds: float

    @property
    def delay_seconds(self) -> float:
        """字幕の遅れ。先頭の音声を送ってから、字幕を受け取るまで。"""
        return self.arrived_seconds - self.sent_seconds

    @property
    def worker_seconds(self) -> float:
        """通訳ワーカーが測った段の合計（待ち・文字起こし・翻訳）。"""
        return self.wait_seconds + self.transcribe_seconds + self.translate_seconds

    @property
    def segment_seconds(self) -> float:
        """区切りができるまでの時間（算出）。遅れから、ワーカーが測った段の合計を引いた残り。

        声が終わって区切りが確定するまでの時間と、段の間の受け渡しの時間を含む。
        """
        return max(0.0, self.delay_seconds - self.worker_seconds)


_RECORD_KEYS: Final = (
    "index",
    "start_seconds",
    "audio_seconds",
    "english",
    "japanese",
    "wait_seconds",
    "transcribe_seconds",
    "translate_seconds",
    "sent_seconds",
    "arrived_seconds",
)


def encode_subtitle_line(record: SubtitleRecord) -> str:
    """字幕 1 件を、JSON の 1 行にする。日本語は、そのままの文字で書く。"""
    body: dict[str, Any] = {key: getattr(record, key) for key in _RECORD_KEYS}
    body["delay_seconds"] = round(record.delay_seconds, 4)
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def decode_subtitle_line(line: str) -> SubtitleRecord | None:
    """JSON の 1 行から、字幕 1 件を読む。字幕の行でなければ None（表や空行を読み飛ばす）。"""
    try:
        body = json.loads(line)
    except ValueError:
        return None
    if not isinstance(body, dict) or not all(key in body for key in _RECORD_KEYS):
        return None
    english = body["english"]
    japanese = body["japanese"]
    if not isinstance(english, str) or not (japanese is None or isinstance(japanese, str)):
        return None
    try:
        return SubtitleRecord(
            index=int(body["index"]),
            start_seconds=float(body["start_seconds"]),
            audio_seconds=float(body["audio_seconds"]),
            english=english,
            japanese=japanese,
            wait_seconds=float(body["wait_seconds"]),
            transcribe_seconds=float(body["transcribe_seconds"]),
            translate_seconds=float(body["translate_seconds"]),
            sent_seconds=float(body["sent_seconds"]),
            arrived_seconds=float(body["arrived_seconds"]),
        )
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class SubtitleFile:
    """字幕のファイルの中身。"""

    # 英語の原文。並んだ順。
    english: list[str]
    # 会議の長さ（秒）。すべての字幕が位置の情報（start_seconds・audio_seconds）を持つとき、
    # 字幕の終わりの最大。持たない字幕が 1 件でもあるときは None。
    last_end_seconds: float | None


def read_subtitle_file(lines: Iterable[str]) -> SubtitleFile:
    """字幕のファイル（JSON 1 行 1 件）から、英語の原文と、会議の長さを読む。

    通訳エンジンの測定の出力（表と字幕の行が混ざったもの）も、時間を持たない最小の行
    （`{"english": "..."}`）も読める。JSON でない行・原文が空の行は読み飛ばす。
    """
    english: list[str] = []
    ends: list[float] = []
    missing = False
    for line in lines:
        try:
            body = json.loads(line)
        except ValueError:
            continue
        if not isinstance(body, dict) or not isinstance(body.get("english"), str):
            continue
        text = body["english"].strip()
        if not text:
            continue
        english.append(text)
        start, length = body.get("start_seconds"), body.get("audio_seconds")
        if isinstance(start, int | float) and isinstance(length, int | float):
            ends.append(float(start) + float(length))
        else:
            missing = True
    return SubtitleFile(english, None if missing or not ends else max(ends))


def english_lines(lines: Iterable[str]) -> list[str]:
    """字幕のファイルから、英語の原文だけを、並んだ順に取る。"""
    return read_subtitle_file(lines).english


# --- 段ごとの集計 --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StageRow:
    """段ごとの行。配分が無い段は allocation が None。"""

    name: str
    spread: Spread | None
    allocation: float | None
    # 配分を超えた件数。比べない行は None。
    over_count: int | None
    note: str = ""


def stage_rows(records: Sequence[SubtitleRecord]) -> list[StageRow]:
    """字幕の一覧から、段ごとの行（集計と、配分を超えた件数）を作る。"""

    def row(name: str, values: list[float], allocation: float | None, note: str = "") -> StageRow:
        over = None if allocation is None else count_over(values, allocation)
        return StageRow(name, spread(values), allocation, over, note)

    return [
        row(
            "区切りができるまで（算出）",
            [r.segment_seconds for r in records],
            ALLOCATION_SEGMENT,
            "遅れから、待ち・文字起こし・翻訳を引いた残り。受け渡しの時間を含む",
        ),
        row("待ち", [r.wait_seconds for r in records], None, "配分なし（余裕の 0.5 秒の中）"),
        row("文字起こし", [r.transcribe_seconds for r in records], ALLOCATION_TRANSCRIBE),
        row("翻訳", [r.translate_seconds for r in records], ALLOCATION_TRANSLATE),
        StageRow(
            "保存と通知",
            None,
            ALLOCATION_SAVE_NOTIFY,
            None,
            "ハーネスでは含まれない（アプリサーバーを通さないため）",
        ),
        row(
            "字幕の遅れ",
            [r.delay_seconds for r in records],
            DELAY_TARGET_SECONDS,
            "先頭の音声を送ってから、字幕を受け取るまで",
        ),
    ]


# --- 字幕の遅れの推移 ----------------------------------------------------------------


def delay_in_period(
    records: Sequence[SubtitleRecord], start_seconds: float, end_seconds: float
) -> Spread | None:
    """字幕を受け取った時刻が [開始, 終わり) の字幕の、遅れの集計。無ければ None。"""
    values = [r.delay_seconds for r in records if start_seconds <= r.arrived_seconds < end_seconds]
    return spread(values)


def recovery_seconds(
    records: Sequence[SubtitleRecord], after: float, limit: float = DELAY_TARGET_SECONDS
) -> float | None:
    """時刻 after 以降に、遅れが limit 以内の字幕を初めて受け取るまでの秒数。無ければ None。

    遅れがちょうど limit の字幕は、戻ったとみなす（「10 秒を超えた件数」の規則と対になる）。
    """
    for record in sorted(records, key=lambda item: item.arrived_seconds):
        if record.arrived_seconds >= after and record.delay_seconds <= limit:
            return record.arrived_seconds - after
    return None


@dataclass(frozen=True, slots=True)
class TimelineRow:
    """字幕の遅れの推移の、区間 1 つ。"""

    start_seconds: float
    count: int
    max_delay_seconds: float


def delay_timeline(records: Sequence[SubtitleRecord], window_seconds: float) -> list[TimelineRow]:
    """字幕を受け取った時刻で区間に分け、区間ごとの件数と最大の遅れを出す。字幕の無い区間は出さない。"""
    windows: dict[int, list[float]] = {}
    for record in records:
        windows.setdefault(int(record.arrived_seconds // window_seconds), []).append(
            record.delay_seconds
        )
    return [
        TimelineRow(number * window_seconds, len(values), max(values))
        for number, values in sorted(windows.items())
    ]


# --- メモリ --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MemorySample:
    """ある時点の、プロセスごとの常駐メモリ（MB）。役割は interpreter・generation・harness。"""

    # 控えた時刻（単調増加時計）。字幕の時刻の原点（音声を送り始めた時刻）と同じ時計。
    time_seconds: float
    resident_mb: dict[str, float]
    peak_mb: dict[str, float]
    # PC 全体の、新しく使えるメモリ（MemAvailable）。取れなかったとき None。
    available_mb: float | None


@dataclass(frozen=True, slots=True)
class MemoryPeaks:
    """メモリの集計。動かなかったプロセスは None。"""

    interpreter_mb: float | None
    generation_mb: float | None
    harness_mb: float | None
    # 同じ時点の、2 つのワーカーの常駐メモリの合計の最大（控えた時点の値）。
    workers_simultaneous_mb: float
    # 各ワーカーの最大の合計。同時に起きたとは限らない、上限の見積もり。
    workers_peak_sum_mb: float
    min_available_mb: float | None


def _peak_of(samples: Sequence[MemorySample], role: str) -> float | None:
    values = [
        value
        for sample in samples
        for value in (sample.resident_mb.get(role), sample.peak_mb.get(role))
        if value is not None
    ]
    return max(values) if values else None


def summarize_memory(samples: Sequence[MemorySample]) -> MemoryPeaks:
    """メモリの控えから、プロセスごとの最大と、2 つのワーカーの同時の最大を求める。"""
    interpreter = _peak_of(samples, "interpreter")
    generation = _peak_of(samples, "generation")
    simultaneous = max(
        (
            sample.resident_mb.get("interpreter", 0.0) + sample.resident_mb.get("generation", 0.0)
            for sample in samples
        ),
        default=0.0,
    )
    available = [s.available_mb for s in samples if s.available_mb is not None]
    return MemoryPeaks(
        interpreter_mb=interpreter,
        generation_mb=generation,
        harness_mb=_peak_of(samples, "harness"),
        workers_simultaneous_mb=simultaneous,
        workers_peak_sum_mb=(interpreter or 0.0) + (generation or 0.0),
        min_available_mb=min(available) if available else None,
    )


@dataclass(frozen=True, slots=True)
class MemoryVerdict:
    """場面ごとの、合計の使用量と配分の比べ方。"""

    scenario: str
    allocation_mb: float
    measured_mb: float
    # 配分に収まるか（測った値 <= 配分）。
    fits: bool
    # 配分 - 測った値。収まらないとき負。
    margin_mb: float


def memory_verdicts(
    workers_mb: float, app_server_mb: float = APP_SERVER_REFERENCE_MB
) -> list[MemoryVerdict]:
    """2 つのワーカーの使用量から、場面ごとの合計を求め、配分の合計と比べる。

    合計 = 2 つのワーカー + アプリサーバー + ハーネスの外にある分。アプリサーバーは、ハーネスが
    通さないため、実測の参考値を足す。自動テスト時の開発用のコンテナとテスト用のブラウザーは、
    測れないため、配分の値をそのまま足す（その分は、配分いっぱいに使うとみなした見積もり）。
    """
    verdicts: list[MemoryVerdict] = []
    for allocation in ALLOCATIONS:
        measured = workers_mb + app_server_mb + allocation.other_gb * MB_PER_GB
        total = allocation.total_gb * MB_PER_GB
        verdicts.append(
            MemoryVerdict(allocation.scenario, total, measured, measured <= total, total - measured)
        )
    return verdicts


@dataclass(frozen=True, slots=True)
class WorkerVerdict:
    """ワーカー 1 つの最大と、その場面の配分の比べ方。"""

    worker: str
    scenario: str
    allocation_mb: float
    measured_mb: float
    fits: bool


def worker_verdicts(
    interpreter_mb: float | None, generation_mb: float | None
) -> list[WorkerVerdict]:
    """通訳ワーカーと生成ワーカーの最大を、それぞれの配分と比べる。動かなかったワーカーは出さない。"""
    rows: list[WorkerVerdict] = []
    for allocation in ALLOCATIONS:
        for worker, measured, allocated in (
            ("通訳ワーカー", interpreter_mb, allocation.interpreter_gb),
            ("生成ワーカー", generation_mb, allocation.generation_gb),
        ):
            if measured is not None:
                limit = allocated * MB_PER_GB
                rows.append(
                    WorkerVerdict(worker, allocation.scenario, limit, measured, measured <= limit)
                )
    return rows


# --- 要約と質問の目標 ----------------------------------------------------------------


def summary_target_seconds(meeting_seconds: float) -> float:
    """要約の作成時間の目標。会議の長さの 1/4。"""
    return meeting_seconds / SUMMARY_TARGET_DIVISOR


def question_within_target(seconds_including_load: float) -> bool:
    """質問の作成時間（モデルの読み込みを含む）が、目標の 3 分以内か。ちょうど 3 分は以内。"""
    return seconds_including_load <= QUESTION_TARGET_SECONDS


def meeting_seconds(*, line_count: int, last_end_seconds: float | None) -> float:
    """会議の長さ（秒）。位置の情報があれば最後の字幕の終わり、無ければ 1 行 4.8 秒の見立て。"""
    if last_end_seconds is not None:
        return last_end_seconds
    return line_count * SECONDS_PER_LINE


# --- 表の書き方 ----------------------------------------------------------------------


def seconds_cell(value: float | None) -> str:
    """秒の値を小数 2 桁で。無ければ「—」。"""
    return NO_VALUE if value is None else f"{value:.2f}"


def megabytes_cell(value: float | None) -> str:
    """MB の値を、小数 1 桁で。無ければ「—」。"""
    return NO_VALUE if value is None else f"{value:,.1f}"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    """Markdown の表の行を作る。"""
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def memory_lines(peaks: MemoryPeaks) -> list[str]:
    """メモリの集計を、ワーカーごとの配分との比べ方と合わせて、Markdown の行にする。"""
    rows = [
        [
            verdict.worker,
            verdict.scenario,
            f"{verdict.allocation_mb:,.0f}",
            megabytes_cell(verdict.measured_mb),
            "収まる" if verdict.fits else "**収まらない**",
        ]
        for verdict in worker_verdicts(peaks.interpreter_mb, peaks.generation_mb)
    ]
    return table(["ワーカー", "場面", "配分の上限（MB）", "測った最大（MB）", "判定"], rows)


# --- 通訳エンジンの測定の報告 ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InterpreterRunSummary:
    """通訳エンジンの測定 1 回の結果。報告の元になる。"""

    audio_path: str
    audio_seconds: float
    # 流す速さ。1.0 は実時間、None は最速（実時間を待たずに送る）。
    speed: float | None
    records: list[SubtitleRecord]
    # 処理を待つ音声の長さの最大（秒）。通訳ワーカーが 1 秒ごとに知らせる値。
    backlog_peak_seconds: float
    # ワーカーの起動から準備完了まで（秒）と、そのうちモデルの読み込み。
    startup_seconds: float
    load_seconds: float
    # 音声を送り始めてから、停止完了を受け取るまで（秒）。
    elapsed_seconds: float
    memory: MemoryPeaks
    # 通訳ワーカーが数えた、外へ通信しようとした回数。取れなかったとき None。
    network_attempts: int | None
    settings_text: str


def render_interpreter_report(summary: InterpreterRunSummary) -> str:
    """通訳エンジンの測定の結果を、Markdown の報告にする。"""
    fast = summary.speed is None
    records = summary.records
    mode = "最速（実時間を待たずに送る）" if fast else f"実時間（{summary.speed:g} 倍の速さ）"
    lines = [
        "# 通訳エンジンの測定結果",
        "",
        "開発環境の値は参考値です。目標に届いたかの判定は、実際に使う状態の測定で行います。",
        "",
        "## 条件",
        "",
        f"- 音声: {summary.audio_path}（{summary.audio_seconds:.1f} 秒）",
        f"- 流し方: {mode}",
        f"- 起動: {summary.startup_seconds:.1f} 秒"
        f"（モデルの読み込み {summary.load_seconds:.1f} 秒）",
        f"- 調整値: {summary.settings_text}",
        f"- 字幕: {len(records)} 件",
        "",
        "## 段ごとの時間（秒）",
        "",
    ]
    rows: list[list[str]] = []
    for item in stage_rows(records):
        # 最速では、遅れと区切りが、音声を速く送った影響を受ける。目標と比べない。
        compare = not (fast and item.name in ("区切りができるまで（算出）", "字幕の遅れ"))
        shown = item.spread
        rows.append(
            [
                item.name,
                NO_VALUE if shown is None else str(shown.count),
                seconds_cell(None if shown is None else shown.median),
                seconds_cell(None if shown is None else shown.p95),
                seconds_cell(None if shown is None else shown.maximum),
                NO_VALUE if item.allocation is None or not compare else f"{item.allocation:g}",
                NO_VALUE if item.over_count is None or not compare else str(item.over_count),
                item.note,
            ]
        )
    lines += table(
        [
            "段",
            "件数",
            "中央値",
            "95 パーセンタイル",
            "最大",
            "配分（仮置き）",
            "配分を超えた件数",
            "注記",
        ],
        rows,
    )
    lines.append("")
    if fast:
        speed = summary.audio_seconds / summary.elapsed_seconds if summary.elapsed_seconds else 0.0
        lines.append("- 遅れと区切りは、音声を実時間より速く送ったため、目標と比べません。")
        lines.append(
            f"- 処理の速さ: 音声 {summary.audio_seconds:.1f} 秒を "
            f"{summary.elapsed_seconds:.1f} 秒で"
            f"処理（実時間の {speed:.2f} 倍）"
        )
    else:
        delays = [r.delay_seconds for r in records]
        over = count_over(delays, DELAY_TARGET_SECONDS)
        lines.append(f"- 10 秒を超えた字幕: {over} 件 / {len(records)} 件")
    lines.append(f"- 待つ音声の長さの最大: {summary.backlog_peak_seconds:.1f} 秒")
    if summary.network_attempts is not None:
        lines.append(
            f"- 外へ通信しようとした回数（ワーカーが数えた値）: {summary.network_attempts}"
        )
    lines += ["", "## メモリ", ""]
    lines += memory_lines(summary.memory)
    lines += [
        "",
        f"- 通訳ワーカーの常駐メモリの最大: {megabytes_cell(summary.memory.interpreter_mb)} MB",
        f"- PC 全体の使えるメモリの最小: {megabytes_cell(summary.memory.min_available_mb)} MB",
        "",
        "## 注意",
        "",
        "- 保存と通知（配分 0.5 秒）は、ハーネスでは含まれません。アプリサーバーを通さずに、"
        "通訳ワーカーへ直接、音声を送っているためです。",
        "- 遅れは、先頭の音声を送った時刻から、字幕を受け取った時刻までです（同じ単調増加時計）。",
        "- 開発環境の値は参考値です。",
    ]
    return "\n".join(lines) + "\n"


# --- 生成エンジンの測定の報告 ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SummaryMeasurement:
    """要約の作成 1 回の測定。時間の単位は秒。"""

    line_count: int
    char_count: int
    # ブロックの大きさ（文字数）。調整値 generation_input_max_chars。
    block_chars: int
    block_count: int
    total_seconds: float
    # ブロックごとの中間メモの作成時間。1 ブロックは直接要約するため、空。
    block_seconds: tuple[float, ...]
    # 中間メモを統合して要約にした時間。1 ブロックのときは None。
    merge_seconds: float | None
    # 会議の長さ（秒）と、それが推定かどうか。
    meeting_seconds: float
    meeting_seconds_estimated: bool
    # 要約の 4 項目。
    overview: str
    key_points: str
    decisions: str
    action_items: str


@dataclass(frozen=True, slots=True)
class QuestionMeasurement:
    """質問の作成 1 回の測定。"""

    scene: str
    input_chars: int
    # 依頼から結果まで（秒）。
    seconds: float
    # 生成ワーカーの起動（モデルの読み込みを含む）の秒数。読み込み済みのワーカーで作ったとき None。
    startup_seconds: float | None
    # 質問（英語, 日本語）の組。
    pairs: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class SummaryJudgement:
    """要約の作成時間と、会議の長さの 1/4 の比べ方。"""

    seconds_with_startup: float
    target_seconds: float
    within: bool
    ratio_of_meeting: float


def summary_judgement(measurement: SummaryMeasurement, startup_seconds: float) -> SummaryJudgement:
    """要約の作成時間（起動を含む）を、会議の長さの 1/4 と比べる。ちょうど目標は、以内。"""
    total = measurement.total_seconds + startup_seconds
    target = summary_target_seconds(measurement.meeting_seconds)
    ratio = total / measurement.meeting_seconds if measurement.meeting_seconds else 0.0
    return SummaryJudgement(total, target, total <= target, ratio)


def block_times_text(block_seconds: Sequence[float]) -> str:
    """ブロックごとの時間を、小数 1 桁で並べる。7 つ以上は、先頭 6 つと最後の 3 つだけ。"""
    if not block_seconds:
        return NO_VALUE
    values = [f"{seconds:.1f}" for seconds in block_seconds]
    if len(values) > 9:
        values = [*values[:6], "…", *values[-3:]]
    return " / ".join(values)


@dataclass(frozen=True, slots=True)
class GenerationRunSummary:
    """生成エンジンの測定 1 回の結果。報告の元になる。"""

    subtitle_source: str
    cpu_text: str
    # ワーカーの起動から準備完了まで（秒）と、そのうちモデルの読み込み。
    startup_seconds: float
    load_seconds: float
    summaries: list[SummaryMeasurement]
    questions: list[QuestionMeasurement]
    memory: MemoryPeaks
    network_attempts: int | None
    settings_text: str


def _verdict_text(within: bool) -> str:
    return "目標以内" if within else "超えた"


def render_generation_report(summary: GenerationRunSummary) -> str:
    """生成エンジンの測定の結果を、Markdown の報告にする。"""
    lines = [
        "# 生成エンジンの測定結果",
        "",
        "開発環境の値は参考値です。目標に届いたかの判定は、実際に使う状態の測定で行います。",
        "",
        "## 条件",
        "",
        f"- 字幕: {summary.subtitle_source}",
        f"- CPU の割り当て: {summary.cpu_text}",
        f"- 起動: {summary.startup_seconds:.1f} 秒"
        f"（モデルの読み込み {summary.load_seconds:.1f} 秒）",
        f"- 調整値: {summary.settings_text}",
        "",
    ]
    if summary.questions:
        lines += [
            "## 質問の作成時間（目標: 3 分 = 180 秒以内。モデルの読み込みを含む）",
            "",
        ]
        rows = []
        for question in summary.questions:
            with_startup = (
                None
                if question.startup_seconds is None
                else question.seconds + question.startup_seconds
            )
            judged = question.seconds if with_startup is None else with_startup
            rows.append(
                [
                    question.scene,
                    str(question.input_chars),
                    f"{question.seconds:.1f}",
                    NO_VALUE if with_startup is None else f"{with_startup:.1f}",
                    _verdict_text(question_within_target(judged)),
                ]
            )
        lines += table(
            ["場面", "入力の文字数", "作成時間（秒）", "起動を含む時間（秒）", "判定"], rows
        )
        lines.append("")
    for measurement in summary.summaries:
        judgement = summary_judgement(measurement, summary.startup_seconds)
        block = spread(list(measurement.block_seconds))
        how = (
            "字幕の位置から求めた"
            if not measurement.meeting_seconds_estimated
            else (f"字幕 1 行を {SECONDS_PER_LINE} 秒とみなした推定")
        )
        lines += [
            f"## 要約の作成時間（字幕 {measurement.line_count} 行・{measurement.char_count} 文字）",
            "",
            f"- ブロックの大きさ: {measurement.block_chars} 文字",
            f"- ブロック数: {measurement.block_count}"
            + (
                ""
                if measurement.block_seconds
                else "（1 ブロックは、中間メモを作らず直接要約する）"
            ),
            f"- ブロックごとの時間（秒）: {block_times_text(measurement.block_seconds)}",
        ]
        if block is not None:
            lines.append(
                f"- ブロック 1 つあたり: 中央値 {block.median:.2f} 秒、"
                f"95 パーセンタイル {block.p95:.2f} 秒、最大 {block.maximum:.2f} 秒"
            )
        lines += [
            f"- 統合: {seconds_cell(measurement.merge_seconds)} 秒",
            f"- 作成時間の合計: {measurement.total_seconds:.1f} 秒"
            f"（起動を含めて {judgement.seconds_with_startup:.1f} 秒）",
            f"- 会議の長さ: {measurement.meeting_seconds:.0f} 秒（{how}）。"
            f"目標（4 分の 1）: {judgement.target_seconds:.0f} 秒",
            f"- 判定: {_verdict_text(judgement.within)}"
            f"（会議の長さの {judgement.ratio_of_meeting:.3f} 倍）",
            "",
        ]
    lines += ["## メモリ", ""]
    lines += memory_lines(summary.memory)
    lines += [
        "",
        f"- 生成ワーカーの常駐メモリの最大: {megabytes_cell(summary.memory.generation_mb)} MB",
        f"- PC 全体の使えるメモリの最小: {megabytes_cell(summary.memory.min_available_mb)} MB",
    ]
    if summary.network_attempts is not None:
        lines.append(
            f"- 外へ通信しようとした回数（ワーカーが数えた値）: {summary.network_attempts}"
        )
    lines += ["", "## 出力の文面（質の確認用）", ""]
    for measurement in summary.summaries:
        lines += [
            f"### 要約（字幕 {measurement.line_count} 行）",
            "",
            f"【全体の概要】{measurement.overview}",
            "",
            "【話題ごとの要点】",
            *[f"- {item}" for item in measurement.key_points.splitlines()],
            "",
            "【決定事項】",
            *[f"- {item}" for item in measurement.decisions.splitlines()],
            "",
            "【宿題】",
            *[f"- {item}" for item in measurement.action_items.splitlines()],
            "",
        ]
    for question in summary.questions:
        lines += [f"### 質問（{question.scene}）", ""]
        for number, (english, japanese) in enumerate(question.pairs, start=1):
            lines += [f"{number}. {english}", f"   {japanese}"]
        lines.append("")
    lines += [
        "## 注意",
        "",
        "- 開発環境の値は参考値です。",
        "- 会議の長さが推定のときは、字幕に位置の情報が無いため、1 行 4.8 秒とみなしています。",
        "- 文章生成の速さは、CPU とメモリの空きに強く左右されます。"
        "同じ条件でも、回によって違います。",
    ]
    return "\n".join(lines) + "\n"


def render_block_comparison(
    results: Sequence[SummaryMeasurement], *, startup_seconds: float
) -> list[str]:
    """ブロックの大きさ（調整値）を変えた要約の結果を、大きさの小さい順に並べる。"""
    rows = []
    for measurement in sorted(results, key=lambda item: item.block_chars):
        block = spread(list(measurement.block_seconds))
        judgement = summary_judgement(measurement, startup_seconds)
        rows.append(
            [
                f"{measurement.block_chars} 文字",
                str(measurement.block_count),
                seconds_cell(None if block is None else block.median),
                seconds_cell(measurement.merge_seconds),
                f"{measurement.total_seconds:.1f}",
                f"{judgement.seconds_with_startup:.1f}",
                f"{judgement.target_seconds:.0f}",
                _verdict_text(judgement.within),
            ]
        )
    return table(
        [
            "ブロックの大きさ",
            "ブロック数",
            "ブロック 1 つあたりの中央値（秒）",
            "統合（秒）",
            "合計（秒）",
            "起動を含む（秒）",
            "目標（秒）",
            "判定",
        ],
        rows,
    )


# --- 通訳と生成を同時に動かした測定の報告 -----------------------------------------------


@dataclass(frozen=True, slots=True)
class QuestionTimeline:
    """質問の作成の時刻。音声を送り始めた時点（会議の開始）からの秒数。"""

    # 質問を依頼した時刻（生成ワーカーの起動を始めた時刻）。
    requested_at: float
    # 生成ワーカーの準備完了（モデルの読み込みが済んだ）時刻。
    ready_at: float
    # 質問ができた時刻。
    finished_at: float
    # 生成ワーカーを止め終えた時刻。
    stopped_at: float | None = None

    @property
    def startup_seconds(self) -> float:
        return self.ready_at - self.requested_at

    @property
    def generation_seconds(self) -> float:
        return self.finished_at - self.ready_at

    @property
    def total_seconds(self) -> float:
        return self.finished_at - self.requested_at


SCENARIO_QUESTION: Final = "question"
SCENARIO_OTHER_SUMMARY: Final = "other_summary"

_SCENARIO_TITLES: Final = {
    SCENARIO_QUESTION: "会議中に質問を作る場面",
    SCENARIO_OTHER_SUMMARY: "ほかの会議の要約が区切りまで動いている間に、会議を始める場面",
}


@dataclass(frozen=True, slots=True)
class ConcurrentRunSummary:
    """通訳と生成を同時に動かした測定 1 回の結果。時刻は、会議の開始（音声を送った時点）から。"""

    scenario: str
    audio_path: str
    audio_seconds: float
    records: list[SubtitleRecord]
    # 質問を作った場面の時刻。作らなかったとき None。
    question: QuestionTimeline | None
    # ほかの会議の要約の場面: 会議の開始から、要約が区切りで止まるまで。止まらなかったとき None。
    summary_interrupted_at: float | None
    # ほかの会議の要約の場面: 会議の開始の何秒前から、要約が動いていたか。
    summary_warmup_seconds: float | None
    memory: MemoryPeaks
    settings_text: str
    # 会議中の、生成ワーカーのスレッド数と nice 値。
    generation_threads: int
    generation_nice: int
    app_server_mb: float


def _delay_row(name: str, records: Sequence[SubtitleRecord], start: float, end: float) -> list[str]:
    """期間（受け取った時刻が [start, end)）の字幕の遅れの行。"""
    period = [r for r in records if start <= r.arrived_seconds < end]
    shown = spread([r.delay_seconds for r in period])
    over = count_over([r.delay_seconds for r in period], DELAY_TARGET_SECONDS)
    return [
        name,
        str(len(period)),
        seconds_cell(None if shown is None else shown.median),
        seconds_cell(None if shown is None else shown.p95),
        seconds_cell(None if shown is None else shown.maximum),
        str(over),
    ]


_DELAY_HEADER: Final = ["期間", "件数", "中央値", "95 パーセンタイル", "最大", "10 秒を超えた件数"]
_TIMELINE_WINDOW: Final = 10.0


def _timeline_rows(records: Sequence[SubtitleRecord], events: dict[float, str]) -> list[list[str]]:
    """10 秒ごとの、字幕の件数・最大の遅れ・出来事。字幕も出来事も無い区間は出さない。"""
    by_start = {row.start_seconds: row for row in delay_timeline(records, _TIMELINE_WINDOW)}
    event_starts: dict[float, list[str]] = {}
    for moment, name in events.items():
        start = (moment // _TIMELINE_WINDOW) * _TIMELINE_WINDOW
        event_starts.setdefault(start, []).append(name)
    rows = []
    for start in sorted(set(by_start) | set(event_starts)):
        found = by_start.get(start)
        rows.append(
            [
                f"{start:.0f}〜{start + _TIMELINE_WINDOW:.0f}",
                "0" if found is None else str(found.count),
                NO_VALUE if found is None else f"{found.max_delay_seconds:.2f}",
                "、".join(event_starts.get(start, [])),
            ]
        )
    return rows


def render_concurrent_report(summary: ConcurrentRunSummary) -> str:
    """通訳と生成を同時に動かした測定の結果を、Markdown の報告にする。"""
    records = summary.records
    question = summary.question
    end = float("inf")
    lines = [
        f"# 通訳と生成を同時に動かした測定（{_SCENARIO_TITLES[summary.scenario]}）",
        "",
        "開発環境の値は参考値です。目標に届いたかの判定は、実際に使う状態の測定"
        "（会議アプリと Edge が動く状態）で行います。",
        "",
        "## 条件",
        "",
        f"- 音声: {summary.audio_path}（{summary.audio_seconds:.1f} 秒）",
        f"- 会議中の生成ワーカーの割り当て: {summary.generation_threads} スレッド、"
        f"nice {summary.generation_nice}",
        f"- 調整値: {summary.settings_text}",
        f"- 字幕: {len(records)} 件",
    ]
    if records:
        first = min(records, key=lambda item: item.sent_seconds)
        lines += [
            "- 会議の開始（通訳ワーカーの起動を始めた時点）から、音声を送り始めるまで: "
            f"{first.sent_seconds - first.start_seconds:.1f} 秒（通訳ワーカーのモデルの読み込み）",
            "- 会議の開始から、最初の字幕を受け取るまで: "
            f"{min(item.arrived_seconds for item in records):.1f} 秒",
        ]
    lines.append("")
    events: dict[float, str] = {}
    if question is not None:
        within = question_within_target(question.total_seconds)
        lines += [
            "## 質問の作成時間（目標: 3 分 = 180 秒以内。モデルの読み込みを含む）",
            "",
            *table(
                [
                    "起動（依頼から準備完了まで、秒）",
                    "生成（準備完了から結果まで、秒）",
                    "合計（秒）",
                    "目標（秒）",
                    "判定",
                ],
                [
                    [
                        f"{question.startup_seconds:.1f}",
                        f"{question.generation_seconds:.1f}",
                        f"{question.total_seconds:.1f}",
                        f"{QUESTION_TARGET_SECONDS:.0f}",
                        _verdict_text(within),
                    ]
                ],
            ),
            "",
            "## 字幕の遅れ（目標: 10 秒以内）",
            "",
            *table(
                _DELAY_HEADER,
                [
                    _delay_row("質問の依頼の前", records, 0.0, question.requested_at),
                    _delay_row(
                        "依頼から完了まで", records, question.requested_at, question.finished_at
                    ),
                    _delay_row("完了のあと", records, question.finished_at, end),
                ],
            ),
            "",
        ]
        back = recovery_seconds(records, question.finished_at)
        lines.append(
            "- 完了から、遅れが 10 秒以内の字幕が届くまで: "
            + (
                "戻らなかった（測定の終わりまで、10 秒以内の字幕が届かなかった）"
                if back is None
                else f"{back:.1f} 秒"
            )
        )
        events = {
            question.requested_at: "質問の依頼",
            question.ready_at: "生成ワーカーの準備完了",
            question.finished_at: "質問の完了",
        }
    else:
        stopped = summary.summary_interrupted_at
        lines += ["## 字幕の遅れ（目標: 10 秒以内）", ""]
        if stopped is None:
            lines += [*table(_DELAY_HEADER, [_delay_row("測定の全体", records, 0.0, end)]), ""]
            lines.append("- 会議の開始から測定の終わりまで、要約は区切りで止まらなかった")
        else:
            lines += [
                *table(
                    _DELAY_HEADER,
                    [
                        _delay_row("要約が止まるまで", records, 0.0, stopped),
                        _delay_row("要約が止まったあと", records, stopped, end),
                    ],
                ),
                "",
                f"- 会議の開始から、要約が区切りで止まるまで: {stopped:.1f} 秒",
            ]
            back = recovery_seconds(records, stopped)
            lines.append(
                "- 要約が止まってから、遅れが 10 秒以内の字幕が届くまで: "
                + ("戻らなかった（測定の終わりまで）" if back is None else f"{back:.1f} 秒")
            )
            events = {0.0: "会議の開始", stopped: "要約が区切りで止まった"}
        if summary.summary_warmup_seconds is not None:
            lines.append(
                f"- 要約は、会議の開始の {summary.summary_warmup_seconds:.1f} 秒前から"
                "動いていました"
            )
    lines += [
        "",
        "## 字幕の遅れの推移（10 秒ごとの、字幕を受け取った時刻の区間）",
        "",
        *table(
            ["区間（秒）", "件数", "最大の遅れ（秒）", "出来事"], _timeline_rows(records, events)
        ),
        "",
        "## メモリ",
        "",
        *memory_lines(summary.memory),
        "",
        *table(
            ["場面", "配分の合計（MB）", "測った合計（MB）", "余裕（MB）", "判定"],
            [
                [
                    verdict.scenario,
                    f"{verdict.allocation_mb:,.0f}",
                    megabytes_cell(verdict.measured_mb),
                    f"{verdict.margin_mb:,.1f}",
                    "収まる" if verdict.fits else "**収まらない**",
                ]
                for verdict in memory_verdicts(
                    summary.memory.workers_simultaneous_mb, summary.app_server_mb
                )
            ],
        ),
        "",
        f"- 測った合計 = 通訳ワーカーと生成ワーカーの常駐メモリの合計の最大"
        f"（{megabytes_cell(summary.memory.workers_simultaneous_mb)} MB）"
        f" + アプリサーバー（既存の測定の値 {summary.app_server_mb:.1f} MB）。"
        "自動テスト時は、開発用コンテナ（1.6GB）とテスト用ブラウザー（0.5GB）の配分を足す",
        f"- 各ワーカーの最大の合計（同時とは限らない上限の見積もり）: "
        f"{megabytes_cell(summary.memory.workers_peak_sum_mb)} MB",
        f"- PC 全体の使えるメモリの最小: {megabytes_cell(summary.memory.min_available_mb)} MB",
        "",
        "## 注意",
        "",
        "- 会議開始時の待ち時間は含まれません。ハーネスは、通訳ワーカーのモデルの読み込みが"
        "終わってから、"
        "音声を送ります（アプリは、読み込みの間も音声をためます）。",
        "- 保存と通知（0.5 秒）は含まれません。アプリサーバーを通さないためです。",
        "- 開発環境の値は参考値です。"
        "同じ条件でも、PC の状態によって、回ごとに大きく違うことがあります。",
    ]
    return "\n".join(lines) + "\n"


def _question_period(result: ConcurrentRunSummary) -> list[SubtitleRecord]:
    """質問の依頼から完了までの間に受け取った字幕。質問を作らなかった測定では空。"""
    question = result.question
    if question is None:
        return []
    return [
        r
        for r in result.records
        if question.requested_at <= r.arrived_seconds < question.finished_at
    ]


def render_allocation_comparison(results: Sequence[ConcurrentRunSummary]) -> list[str]:
    """会議中の生成ワーカーの割り当て（スレッド数・nice 値）を変えた結果を、1 行ずつ並べる。"""
    rows = []
    for result in results:
        question = result.question
        during = [r.delay_seconds for r in _question_period(result)]
        shown = spread(during)
        if question is None:
            total, over, back_text = NO_VALUE, NO_VALUE, NO_VALUE
        else:
            total = f"{question.total_seconds:.1f}"
            over = str(count_over(during, DELAY_TARGET_SECONDS))
            back = recovery_seconds(result.records, question.finished_at)
            back_text = "戻らなかった" if back is None else f"{back:.1f}"
        rows.append(
            [
                f"{result.generation_threads} スレッド、nice {result.generation_nice}",
                total,
                seconds_cell(None if shown is None else shown.maximum),
                over,
                back_text,
                megabytes_cell(result.memory.workers_simultaneous_mb),
            ]
        )
    return table(
        [
            "割り当て（会議中の生成ワーカー）",
            "質問の作成時間の合計（秒）",
            "依頼から完了まで 最大の遅れ（秒）",
            "同 10 秒を超えた件数",
            "完了から戻るまで（秒）",
            "ワーカーの合計メモリ（MB）",
        ],
        rows,
    )
