"""測定ハーネスの、ワーカーのプロセスを動かす部分。

3 つの測定コマンド（measure_interpreter.py・measure_generation.py・measure_concurrent.py）が使う。
画面・アプリサーバー・会議管理部を通さずに、通訳ワーカーと生成ワーカーを、クライアント
（InterpreterClient・GenerationClient）で直接動かす。集計と表の組み立ては harness_stats.py にある。

- stream_audio: 音声を、実時間の速さか最速で通訳ワーカーへ流し、字幕と、待つ音声の長さを集める
- MemorySampler: 0.5 秒ごとに、ワーカーの常駐メモリ（/proc）と、PC 全体の使えるメモリを控える
- EventLog・request_summary・request_questions: 生成ワーカーへ依頼し、結果と時刻を集める
- build_*: 調整値・AI モデルの定義から、ワーカーの開始のメッセージを作る

時間は、すべて単調増加時計（time.monotonic）で測る。この環境（WSL2）は、壁時計が毎分約 2 秒、
単調増加時計とずれることがあるため。
"""

import dataclasses
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

# アプリのコード（src/）と、テストの共通の道具（test/）を読めるようにする。pytest は src/ を
# pythonpath に持つが、コマンドとして動かすときは、ここで足す。
_BACKEND = Path(__file__).resolve().parents[2]
for _path in (_BACKEND / "src", _BACKEND / "test"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from harness_stats import (  # noqa: E402
    MemoryPeaks,
    MemorySample,
    QuestionTimeline,
    SubtitleRecord,
    summarize_memory,
)

from meeting_interpreter.generation.client import GenerationClient  # noqa: E402
from meeting_interpreter.generation.inputs import QuestionScene, build_question_input  # noqa: E402
from meeting_interpreter.generation.locations import generation_model_path  # noqa: E402
from meeting_interpreter.generation.protocol import (  # noqa: E402
    CpuMode,
    Interrupted,
    Memo,
    Questions,
    Summary,
)
from meeting_interpreter.generation.protocol import Start as GenerationStart  # noqa: E402
from meeting_interpreter.generation.protocol import WorkerError as GenerationError  # noqa: E402
from meeting_interpreter.generation.settings import GenerationSettings  # noqa: E402
from meeting_interpreter.interpreter.client import InterpreterClient  # noqa: E402
from meeting_interpreter.interpreter.locations import model_paths  # noqa: E402
from meeting_interpreter.interpreter.protocol import (  # noqa: E402
    Backlog,
    Stopped,
    Subtitle,
)
from meeting_interpreter.interpreter.protocol import Start as InterpreterStart  # noqa: E402
from meeting_interpreter.interpreter.protocol import WorkerError as InterpreterError  # noqa: E402
from meeting_interpreter.interpreter.settings import InterpreterSettings  # noqa: E402
from meeting_interpreter.models.definition import (  # noqa: E402
    MODELS_FILE_NAME,
    ModelCatalog,
    load_model_catalog,
)
from meeting_interpreter.models.store import ModelStore  # noqa: E402
from meeting_interpreter.process_memory import (  # noqa: E402
    ROLE_APP_SERVER,
    ROLE_GENERATION,
    ROLE_INTERPRETER,
    MemoryProbe,
    ProcessMemoryProbe,
)
from meeting_interpreter.tuning import TUNING_FILE_NAME, Tuning, load_tuning  # noqa: E402
from meeting_interpreter.worker_client import WorkerExited  # noqa: E402

CONFIG_DIR: Final = _BACKEND.parent / "config"

# 音声は、16kHz・モノラル・16 ビット。1 秒 = 32,000 バイト。
BYTES_PER_SECOND: Final = 32000
# 音声を送る単位（秒）。アプリのブラウザーは約 0.1 秒だが、測定は 0.5 秒にして、送る回数を減らす。
CHUNK_SECONDS: Final = 0.5
# 音声の「届いた日時」に使う、仮の開始の日時。字幕がどの音声から作られたかを、日時で突き合わせる。
BASE_TIME: Final = datetime(2026, 10, 27, 12, 0, 0, tzinfo=UTC)
# ワーカーの起動（モデルの読み込みを含む）を待つ上限（秒）。
START_TIMEOUT_SECONDS: Final = 300.0

# メモリの控えの役割の名前（process_memory の役割を、ハーネスの言葉へ）。
_MEMORY_ROLES: Final = {
    ROLE_APP_SERVER: "harness",
    ROLE_INTERPRETER: "interpreter",
    ROLE_GENERATION: "generation",
}


class HarnessError(RuntimeError):
    """測定を続けられない失敗（ワーカーの失敗・終了・時間切れ）。"""


# 見本の音声の取得と変換の手順の場所。音声は、公開のリポジトリに置かず、手順だけを置いている。
SAMPLES_README: Final = "output_system/samples/README.md"


def require_audio(path: Path) -> None:
    """音声のファイルがあることを確かめる。無ければ、取得と変換の手順を案内して止まる。

    見本の音声（NASA のポッドキャストの一部）は、リポジトリに置いていない。各自が、
    output_system/samples/README.md の手順で取得し、切り出して作る。

    Raises:
        SystemExit: ファイルが無いとき。
    """
    if not path.is_file():
        raise SystemExit(
            f"音声のファイル {path} がありません。見本の音声は、リポジトリに置いていません。"
            f"{SAMPLES_README} の「見本の作り方」の手順で、取得と切り出しをしてください"
        )


# --- メモリ --------------------------------------------------------------------------


def read_available_mb() -> float | None:
    """PC 全体の、新しく使えるメモリ（MemAvailable。MB）。読めなければ None。"""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


class MemorySampler:
    """0.5 秒ごとに、ハーネスと 2 つのワーカーの常駐メモリと、PC 全体の使えるメモリを控える。

    ワーカーは、ハーネスの子のプロセスで、起動の引数 `-m <モジュール名>` から見つける
    （アプリが処理ログへ出すメモリの使用量と同じ部品 ProcessMemoryProbe）。動いていないワーカーは
    控えに出ない。
    """

    def __init__(
        self,
        *,
        probe: MemoryProbe | None = None,
        available: Callable[[], float | None] = read_available_mb,
        interval_seconds: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """
        Args:
            probe: メモリを読む部品。省略すると、このプロセスと子のワーカーを /proc から読む。
                cgroup は読まない（この開発用コンテナ全体の値で、ワーカーの値と混ざるため）。
            available: PC 全体の使えるメモリを返す関数。
            interval_seconds: 控える間隔。
            clock: 時計。控えた時刻（time_seconds）に使う。
        """
        self._probe = probe or ProcessMemoryProbe(cgroup_root=Path("/nonexistent"))
        self._available = available
        self._interval = interval_seconds
        self._clock = clock
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.samples: list[MemorySample] = []

    def sample_once(self) -> MemorySample:
        """いまの値を 1 回控える。"""
        resident: dict[str, float] = {}
        peak: dict[str, float] = {}
        for usage in self._probe.snapshot():
            role = _MEMORY_ROLES.get(usage.role)
            if role is None:
                continue
            # 同じ役割が重なる（起動し直しの途中）ときは、大きいほうを残す。
            resident[role] = max(resident.get(role, 0.0), usage.resident_mb)
            if usage.peak_mb is not None:
                peak[role] = max(peak.get(role, 0.0), usage.peak_mb)
        sample = MemorySample(self._clock(), resident, peak, self._available())
        self.samples.append(sample)
        return sample

    def _run(self) -> None:
        while not self._stop.is_set():
            self.sample_once()
            self._stop.wait(self._interval)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """控えを止める。最後に 1 回、控える。"""
        self._stop.set()
        self._thread.join(timeout=10)
        self.sample_once()

    def __enter__(self) -> "MemorySampler":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    def summary(self) -> MemoryPeaks:
        return summarize_memory(self.samples)


# --- 通訳ワーカーへ音声を流す -----------------------------------------------------------


@dataclass(slots=True)
class StreamOutcome:
    """音声を流した結果。"""

    records: list[SubtitleRecord]
    # 処理を待つ音声の長さの最大（秒）。ワーカーが 1 秒ごとに知らせる値。
    backlog_peak_seconds: float
    # 停止完了。受け取れなかったとき None。
    stopped: Stopped | None
    # 音声を送り始めた時刻（単調増加時計）。字幕の時刻（sent_seconds など）の原点。
    origin_seconds: float
    # 音声を送り始めてから、停止完了を受け取るまで（秒）。
    elapsed_seconds: float
    # ワーカーが返したエラーの数（文字起こしの失敗など。回復できるものを含む）。
    error_count: int = 0
    # 音声を送り終えた時刻（原点からの秒数）。
    sent_until_seconds: float = 0.0


def stream_audio(
    client: InterpreterClient,
    audio: bytes,
    *,
    speed: float | None,
    on_tick: Callable[[float], None] | None = None,
    on_subtitle: Callable[[Subtitle], None] | None = None,
    deadline_seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> StreamOutcome:
    """音声を、0.5 秒ずつ通訳ワーカーへ送り、字幕を集める。終了処理を頼み、停止完了まで待つ。

    ワーカーは、起動して準備完了になっていること（client.start 済み）。

    Args:
        client: 準備完了の通訳ワーカー。
        audio: 16kHz・モノラル・16 ビットの PCM。
        speed: 流す速さ。1.0 は実時間（1 秒の音声を 1 秒かけて送る）、2.0 は 2 倍。
            None は最速（待たずに送る。処理が追いつかない場面を作れる）。
        on_tick: 0.5 秒分を送るたびに、原点からの秒数を渡して呼ぶ。別の測定を、決めた時刻に
            始めるために使う。
        on_subtitle: 字幕を受け取るたびに、その字幕を渡して呼ぶ。質問の入力に、いまの字幕を
            使うために使う（メインのスレッドから呼ぶ）。
        deadline_seconds: 音声を送り始めてから、停止完了を待つ上限（秒）。省略すると、
            実時間なら音声の長さ（÷ 速さ）+ 300 秒、最速なら音声の長さの 4 倍と 600 秒の大きいほう。
        clock: 時計（単調増加時計）。

    Raises:
        HarnessError: 上限までに停止完了が来なかったとき。
    """
    total_seconds = len(audio) / BYTES_PER_SECOND
    if deadline_seconds is None:
        deadline_seconds = (
            max(600.0, total_seconds * 4) if speed is None else total_seconds / speed + 300.0
        )
    sent_at: dict[datetime, float] = {}
    arrivals: list[tuple[Subtitle, float]] = []
    state = {"backlog": 0.0, "errors": 0}
    stopped: list[Stopped] = []

    def drain(timeout: float) -> bool:
        """届いているメッセージを取り込む。停止完了が来たら True。"""
        while (item := client.get(timeout=timeout)) is not None:
            timeout = 0.0
            if isinstance(item, Subtitle):
                arrivals.append((item, clock()))
                if on_subtitle is not None:
                    on_subtitle(item)
            elif isinstance(item, Backlog):
                state["backlog"] = max(state["backlog"], item.pending_audio_seconds)
            elif isinstance(item, Stopped):
                stopped.append(item)
                return True
            elif isinstance(item, InterpreterError):
                state["errors"] += 1
            elif isinstance(item, WorkerExited):
                raise HarnessError("通訳ワーカーが、停止完了の前に終わりました")
        return False

    chunk_bytes = int(CHUNK_SECONDS * BYTES_PER_SECOND)
    origin = clock()
    for index, offset in enumerate(range(0, len(audio), chunk_bytes)):
        moment = BASE_TIME + timedelta(seconds=index * CHUNK_SECONDS)
        sent_at[moment] = clock()
        client.send_audio(audio[offset : offset + chunk_bytes], moment)
        if on_tick is not None:
            on_tick(clock() - origin)
        wait = 0.0 if speed is None else origin + (index + 1) * CHUNK_SECONDS / speed - clock()
        drain(max(wait, 0.0))
    sent_until = clock() - origin
    client.finish()
    while not drain(1.0):
        if clock() - origin > deadline_seconds:
            raise HarnessError(f"停止完了が、{deadline_seconds:.0f} 秒たっても来ません")
    elapsed = clock() - origin

    records = [
        SubtitleRecord(
            index=number,
            start_seconds=(subtitle.received_at - BASE_TIME).total_seconds(),
            audio_seconds=subtitle.audio_seconds,
            english=subtitle.english,
            japanese=subtitle.japanese,
            wait_seconds=subtitle.timings.wait_seconds,
            transcribe_seconds=subtitle.timings.transcribe_seconds,
            translate_seconds=subtitle.timings.translate_seconds,
            sent_seconds=sent_at[subtitle.received_at] - origin,
            arrived_seconds=arrived - origin,
        )
        for number, (subtitle, arrived) in enumerate(arrivals)
    ]
    return StreamOutcome(
        records=records,
        backlog_peak_seconds=state["backlog"],
        stopped=stopped[0] if stopped else None,
        origin_seconds=origin,
        elapsed_seconds=elapsed,
        error_count=state["errors"],
        sent_until_seconds=sent_until,
    )


# --- 生成ワーカーへ依頼する -------------------------------------------------------------


class EventLog:
    """生成ワーカーのメッセージを、受け取った時刻つきで集める。別のスレッドで読む。

    会議の音声を流しながら質問を作る測定では、メインのスレッドが音声を送るため、生成ワーカーの
    結果は、別のスレッドで受け取る。要約と質問の測定も、同じ部品で時刻を取る。

    client.stop() を呼ぶ前に、stop() で読むスレッドを止める（同じ待ち行列を、2 つで読まないため）。
    """

    def __init__(
        self, client: GenerationClient, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._clock = clock
        self._condition = threading.Condition()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.events: list[tuple[float, object]] = []

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.is_set():
            item = self._client.get(timeout=0.5)
            if item is None:
                continue
            with self._condition:
                self.events.append((self._clock(), item))
                self._condition.notify_all()

    def mark(self) -> int:
        """いまの件数。これ以降のメッセージだけを待つときの、開始位置。"""
        with self._condition:
            return len(self.events)

    def snapshot(self, since: int = 0) -> list[tuple[float, object]]:
        """since 件目以降のメッセージの写し。"""
        with self._condition:
            return list(self.events[since:])

    def wait_for(
        self, kinds: tuple[type, ...], *, since: int, timeout_seconds: float
    ) -> tuple[float, object]:
        """kinds のどれかのメッセージが来るまで待ち、(受け取った時刻, メッセージ) を返す。

        Raises:
            HarnessError: ワーカーがエラーを返した・終わった・時間切れのとき。
        """
        deadline = self._clock() + timeout_seconds
        position = since
        with self._condition:
            while True:
                while position < len(self.events):
                    moment, message = self.events[position]
                    position += 1
                    if isinstance(message, kinds):
                        return moment, message
                    if isinstance(message, GenerationError | WorkerExited):
                        raise HarnessError(f"生成ワーカーが失敗しました: {message}")
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise HarnessError(
                        f"生成ワーカーの結果が、{timeout_seconds:.0f} 秒たっても来ません"
                    )
                self._condition.wait(min(remaining, 1.0))


@dataclass(frozen=True, slots=True)
class SummaryRun:
    """要約の作成 1 回の結果。時刻は単調増加時計。"""

    requested_at: float
    finished_at: float
    # ブロックごとの中間メモの作成時間（秒）。1 ブロックは直接要約するため、空。
    block_seconds: tuple[float, ...]
    # 中間メモを統合して要約にした時間（秒）。1 ブロックのときは None。
    merge_seconds: float | None
    summary: Summary

    @property
    def seconds(self) -> float:
        return self.finished_at - self.requested_at


@dataclass(frozen=True, slots=True)
class QuestionRun:
    """質問の作成 1 回の結果。時刻は単調増加時計。"""

    requested_at: float
    finished_at: float
    questions: Questions

    @property
    def seconds(self) -> float:
        return self.finished_at - self.requested_at


def request_summary(
    client: GenerationClient,
    log: EventLog,
    blocks: Sequence[str],
    *,
    timeout_seconds: float,
    clock: Callable[[], float] = time.monotonic,
) -> SummaryRun:
    """要約の作成を依頼し、できるまで待って、ブロックごとの時間と合計を返す。"""
    since = log.mark()
    requested = clock()
    client.summarize(tuple(blocks))
    finished, message = log.wait_for((Summary,), since=since, timeout_seconds=timeout_seconds)
    assert isinstance(message, Summary)
    memo_times = [
        moment
        for moment, item in log.snapshot(since)
        if isinstance(item, Memo) and moment <= finished
    ]
    previous = requested
    block_seconds: list[float] = []
    for moment in memo_times:
        block_seconds.append(moment - previous)
        previous = moment
    return SummaryRun(
        requested_at=requested,
        finished_at=finished,
        block_seconds=tuple(block_seconds),
        merge_seconds=(finished - memo_times[-1]) if memo_times else None,
        summary=message,
    )


def request_questions(
    client: GenerationClient,
    log: EventLog,
    question_input: object,
    *,
    timeout_seconds: float,
    clock: Callable[[], float] = time.monotonic,
) -> QuestionRun:
    """質問の作成を依頼し、できるまで待つ。question_input は inputs.build_question_input の結果。"""
    since = log.mark()
    requested = clock()
    client.create_questions(question_input)  # type: ignore[arg-type]
    finished, message = log.wait_for((Questions,), since=since, timeout_seconds=timeout_seconds)
    assert isinstance(message, Questions)
    return QuestionRun(requested_at=requested, finished_at=finished, questions=message)


# --- 設定と、開始のメッセージ -----------------------------------------------------------


@dataclass(slots=True)
class Config:
    """調整値と AI モデルの定義。"""

    tuning: Tuning
    catalog: ModelCatalog
    # 調整値を、このコマンドの引数で変えた項目の一覧（報告に出す）。
    overrides: dict[str, object] = field(default_factory=dict)


def load_config(config_dir: Path = CONFIG_DIR) -> Config:
    """アプリに同梱の調整値と AI モデルの定義を読む。誤りがあれば HarnessError。"""
    problems: list[str] = []
    tuning = load_tuning(config_dir / TUNING_FILE_NAME, {}, problems)
    catalog = load_model_catalog(config_dir / MODELS_FILE_NAME, problems)
    if problems or tuning is None or catalog is None:
        raise HarnessError(f"設定を読めません: {problems}")
    return Config(tuning=tuning, catalog=catalog)


def interpreter_settings(config: Config, **overrides: object) -> InterpreterSettings:
    """通訳ワーカーの調整値。overrides の None でない項目だけを、調整値の代わりに使う。"""
    changes = {key: value for key, value in overrides.items() if value is not None}
    config.overrides.update(changes)
    return dataclasses.replace(InterpreterSettings.from_tuning(config.tuning), **changes)


def generation_settings(config: Config, **overrides: object) -> GenerationSettings:
    """生成ワーカーの調整値。overrides の None でない項目だけを、調整値の代わりに使う。"""
    changes = {key: value for key, value in overrides.items() if value is not None}
    config.overrides.update(changes)
    return dataclasses.replace(GenerationSettings.from_tuning(config.tuning), **changes)


def build_interpreter_start(
    config: Config, settings: InterpreterSettings, models_dir: Path
) -> InterpreterStart:
    """本物のモデルで動かす、通訳ワーカーの開始のメッセージ。"""
    return InterpreterStart(
        trace_id="measure",
        engine="real",
        settings=settings,
        models=model_paths(config.catalog, ModelStore(models_dir)),
    )


def build_generation_start(
    config: Config, settings: GenerationSettings, models_dir: Path, cpu_mode: CpuMode
) -> GenerationStart:
    """本物のモデルで動かす、生成ワーカーの開始のメッセージ。"""
    return GenerationStart(
        trace_id="measure",
        engine="real",
        settings=settings,
        cpu_mode=cpu_mode,
        model_path=generation_model_path(config.catalog, ModelStore(models_dir)),
    )


def settings_text(settings: object) -> str:
    """調整値の dataclass を、「名前=値」の並びの 1 行にする（報告の条件に書く）。"""
    return ", ".join(
        f"{item.name}={getattr(settings, item.name)}"
        for item in dataclasses.fields(settings)  # type: ignore[arg-type]
    )


# --- 通訳と生成を同時に動かす -----------------------------------------------------------

SCENARIO_QUESTION: Final = "question"
SCENARIO_OTHER_SUMMARY: Final = "other_summary"


@dataclass(frozen=True, slots=True)
class ConcurrentPlan:
    """通訳と生成を同時に動かす測定の計画。"""

    # SCENARIO_QUESTION（会議中に質問を作る）か、SCENARIO_OTHER_SUMMARY（ほかの会議の要約が
    # 動いている間に、会議を始める）。
    scenario: str
    # 流す音声（16kHz・モノラル・16 ビットの PCM）と、流す速さ（1.0 は実時間、None は最速）。
    audio: bytes
    speed: float | None = 1.0
    # 質問の場面: 音声を送り始めてから、何秒後に質問を依頼するか。
    question_at_seconds: float = 60.0
    # 質問の場面: 質問の入力の先頭に足す、会議のそれまでの字幕（長い会議の途中を真似る）。
    seed_lines: tuple[str, ...] = ()
    # 質問の入力の上限（文字数）。調整値 generation_input_max_chars。
    question_max_chars: int = 4000
    # ほかの会議の要約の場面: 要約のブロックと、会議の開始の何秒前から要約を動かしておくか。
    summary_blocks: tuple[str, ...] = ()
    summary_warmup_seconds: float = 20.0
    # 質問・要約を待つ上限（秒）。
    generation_timeout_seconds: float = 1800.0
    # 音声を送り始めてから、通訳ワーカーの停止完了を待つ上限（秒）。省略すると、既定。
    # 質問の作成中は字幕の処理が遅れ、音声を送り終えたあとも、たまった音声の処理が続くため、
    # 実際の測定では、長めに指定する。
    stream_deadline_seconds: float | None = None


@dataclass(slots=True)
class ConcurrentOutcome:
    """通訳と生成を同時に動かした結果。時刻は、会議の開始（通訳ワーカーの起動を始めた時点）から。"""

    records: list[SubtitleRecord]
    stream: StreamOutcome
    question: QuestionTimeline | None = None
    question_pairs: tuple[tuple[str, str], ...] = ()
    summary_interrupted_at: float | None = None
    summary_warmup_seconds: float | None = None
    # 会議の開始から、音声を送り始めるまで（通訳ワーカーの起動の時間）。
    interpreter_startup_seconds: float = 0.0
    interpreter_load_seconds: float = 0.0
    generation_load_seconds: float = 0.0
    # 測定の途中の失敗（質問が時間内に終わらなかったなど）。空なら、最後まで終わった。
    errors: list[str] = field(default_factory=list)


def run_concurrent(
    plan: ConcurrentPlan,
    *,
    interpreter: InterpreterClient,
    interpreter_start: InterpreterStart,
    make_generation_client: Callable[[], GenerationClient],
    generation_start: GenerationStart,
    clock: Callable[[], float] = time.monotonic,
) -> ConcurrentOutcome:
    """通訳ワーカーに音声を流しながら、同じ時間に、生成ワーカーで質問か要約を動かす。

    質問の場面: 音声を送り始めて question_at_seconds 秒後に、生成ワーカーを会議中の割り当てで
    起動し（モデルの読み込みを含む）、いまの字幕（と seed_lines）から質問を作らせる。質問ができたら
    ワーカーを止める（作成ジョブ管理部と同じ）。音声は、質問が終わるまで流し続ける必要はない。
    音声が終わっても質問が終わらなければ、終わるまで待つ（そのあとの字幕の遅れは測れない）。

    ほかの会議の要約の場面: 先に生成ワーカーを通常の割り当てで起動し、要約を依頼して、
    summary_warmup_seconds 秒たってから（ブロックの途中で）会議を始める。会議の開始と同時に、
    割り当てを会議中へ切り替え、要約に区切りで止まるよう求める（作成ジョブ管理部と同じ）。
    止まったら、ワーカーを止める。

    Args:
        plan: 測定の計画。
        interpreter: 通訳ワーカーのクライアント（まだ起動していないもの）。
        interpreter_start: 通訳ワーカーの開始のメッセージ。
        make_generation_client: 生成ワーカーのクライアントを作る関数。
        generation_start: 生成ワーカーの開始のメッセージ（会議中の割り当て）。ほかの会議の要約の
            場面の最初の起動は、同じ設定で、割り当てだけを通常にして行う。

    Raises:
        HarnessError: 要約が、止まる前に終わったとき（場面を作れない）。ワーカーの起動の失敗。
    """
    if plan.scenario not in (SCENARIO_QUESTION, SCENARIO_OTHER_SUMMARY):
        raise ValueError(f"知らない場面です: {plan.scenario}")
    errors: list[str] = []
    live_lines: list[str] = []
    lines_lock = threading.Lock()
    state: dict[str, object] = {}
    cleanup: list[Callable[[], None]] = []

    # --- ほかの会議の要約の場面: 会議の前から、要約を動かしておく -------------------------
    summary_since = 0
    summary_log: EventLog | None = None
    summary_client: GenerationClient | None = None
    summary_ready_seconds = 0.0
    if plan.scenario == SCENARIO_OTHER_SUMMARY:
        if not plan.summary_blocks:
            raise ValueError("ほかの会議の要約の場面には、要約のブロックが要ります")
        summary_client = make_generation_client()
        normal_start = dataclasses.replace(generation_start, cpu_mode=CpuMode.NORMAL)
        ready = summary_client.start(normal_start, timeout_seconds=START_TIMEOUT_SECONDS)
        summary_ready_seconds = ready.load_seconds
        summary_log = EventLog(summary_client, clock=clock)
        summary_log.start()
        cleanup.append(summary_log.stop)
        cleanup.append(lambda: summary_client.stop(timeout_seconds=10))  # type: ignore[union-attr]
        summary_since = summary_log.mark()
        summary_client.summarize(tuple(plan.summary_blocks))
        time.sleep(plan.summary_warmup_seconds)

    # --- 会議の開始 ---------------------------------------------------------------------
    meeting_start = clock()
    if summary_client is not None:
        # 会議が始まったとき、作成ジョブ管理部は、割り当てを会議中へ切り替え、要約を区切りで止める。
        summary_client.set_cpu(CpuMode.MEETING)
        summary_client.interrupt()
    started = clock()
    ready_interpreter = interpreter.start(interpreter_start, timeout_seconds=START_TIMEOUT_SECONDS)
    startup = clock() - started

    def watch_summary() -> None:
        """要約が区切りで止まったら、時刻を控えて、生成ワーカーを止める（メモリを空ける）。"""
        assert summary_log is not None and summary_client is not None
        try:
            moment, message = summary_log.wait_for(
                (Interrupted, Summary),
                since=summary_since,
                timeout_seconds=plan.generation_timeout_seconds,
            )
            if isinstance(message, Interrupted):
                state["interrupted_at"] = moment
            else:
                errors.append(
                    "要約が、区切りで止まる前に終わりました。要約のブロックを増やしてください"
                )
            summary_log.stop()
            summary_client.stop(timeout_seconds=30)
        except HarnessError as error:
            errors.append(str(error))

    watcher = threading.Thread(target=watch_summary, daemon=True)
    if summary_client is not None:
        watcher.start()

    # --- 質問の場面: 決めた時刻に、質問を依頼する -----------------------------------------
    asker: threading.Thread | None = None
    stream_origin: list[float] = []

    def ask() -> None:
        client = make_generation_client()
        log: EventLog | None = None
        try:
            requested = clock()
            ready = client.start(generation_start, timeout_seconds=START_TIMEOUT_SECONDS)
            ready_at = clock()
            state["generation_load_seconds"] = ready.load_seconds
            log = EventLog(client, clock=clock)
            log.start()
            with lines_lock:
                lines = [*plan.seed_lines, *live_lines]
            question_input = build_question_input(
                QuestionScene.DURING_MEETING, lines, None, plan.question_max_chars
            )
            result = request_questions(
                client,
                log,
                question_input,
                timeout_seconds=plan.generation_timeout_seconds,
                clock=clock,
            )
            log.stop()
            log = None
            client.stop(timeout_seconds=30)
            state["question"] = (requested, ready_at, result.finished_at, clock())
            state["pairs"] = tuple((pair.english, pair.japanese) for pair in result.questions.pairs)
        except Exception as error:  # noqa: BLE001 (別のスレッドの失敗は、結果へ記録する)
            errors.append(f"質問の作成に失敗しました: {error}")
            if log is not None:
                log.stop()
            client.stop(timeout_seconds=5)

    def on_tick(offset: float) -> None:
        nonlocal asker
        if not stream_origin:
            stream_origin.append(clock() - offset)
        if (
            plan.scenario == SCENARIO_QUESTION
            and asker is None
            and offset >= plan.question_at_seconds
        ):
            asker = threading.Thread(target=ask, daemon=True)
            asker.start()

    def on_subtitle(subtitle: Subtitle) -> None:
        with lines_lock:
            live_lines.append(subtitle.english)

    try:
        outcome = stream_audio(
            interpreter,
            plan.audio,
            speed=plan.speed,
            on_tick=on_tick,
            on_subtitle=on_subtitle,
            deadline_seconds=plan.stream_deadline_seconds,
            clock=clock,
        )
    finally:
        # 音声が終わっても、質問の作成と、要約の中断は、終わるまで待つ。
        if asker is not None:
            asker.join(timeout=plan.generation_timeout_seconds)
        if summary_client is not None:
            watcher.join(timeout=plan.generation_timeout_seconds)
        for action in reversed(cleanup):
            try:
                action()
            except Exception:  # noqa: BLE001, S110 (後始末の失敗は、測定の結果に影響しない)
                pass

    # 時刻の原点を、会議の開始（通訳ワーカーの起動を始めた時点）にそろえる。
    shift = outcome.origin_seconds - meeting_start
    records = [
        dataclasses.replace(
            record,
            sent_seconds=record.sent_seconds + shift,
            arrived_seconds=record.arrived_seconds + shift,
        )
        for record in outcome.records
    ]
    question = None
    if "question" in state:
        requested, ready_at, finished_at, stopped_at = state["question"]  # type: ignore[misc]
        question = QuestionTimeline(
            requested - meeting_start,
            ready_at - meeting_start,
            finished_at - meeting_start,
            stopped_at - meeting_start,
        )
    elif plan.scenario == SCENARIO_QUESTION:
        errors.append(
            "質問ができませんでした（音声が終わるまでに、依頼の時刻に届かなかった可能性）"
        )
    interrupted = state.get("interrupted_at")
    return ConcurrentOutcome(
        records=records,
        stream=outcome,
        question=question,
        question_pairs=state.get("pairs", ()),  # type: ignore[arg-type]
        summary_interrupted_at=(
            None if interrupted is None else float(interrupted) - meeting_start  # type: ignore[arg-type]
        ),
        summary_warmup_seconds=(
            plan.summary_warmup_seconds if plan.scenario == SCENARIO_OTHER_SUMMARY else None
        ),
        interpreter_startup_seconds=startup,
        interpreter_load_seconds=ready_interpreter.load_seconds,
        generation_load_seconds=float(
            state.get("generation_load_seconds", summary_ready_seconds)  # type: ignore[arg-type]
        ),
        errors=errors,
    )
