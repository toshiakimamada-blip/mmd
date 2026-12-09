"""プロセスごとのメモリの使用量を、場面ごとの配分と比べる。

配分は、基本設計書の非機能要件設計書「メモリの配分」の、利用時の表（すべて仮置きの上限）。
アプリが使えるメモリは約 8GB。1GB は 1,024MB として数える（ログの MB は 1,048,576 バイト）。

| 場面 | 動いているプロセス | 配分 |
|---|---|---|
| 会議をしていない | アプリサーバー | 0.5GB |
| 翻訳モデルを変換している | アプリサーバー・変換プロセス | 2.0GB |
| 翻訳モデルの変換中に、会議後の要約または質問を作っている | 上の 2 つと生成ワーカー | 6.5GB |
| 会議中 | アプリサーバー・通訳ワーカー | 2.5GB |
| 会議中に質問を作っている | 上の 2 つと生成ワーカー | 7.0GB |
| 会議後に要約または質問を作っている | アプリサーバー・生成ワーカー | 5.0GB |

使用量は、処理ログ（process_memory）の、4 つのプロセスの常駐メモリの合計。コンテナ全体
（cgroup）は、ファイルのキャッシュを含むため、比べない。場面は、動いていたプロセスの組で決める
（アプリサーバーの行が無くても、ほかのプロセスの組で決める）。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from .constants import RESULT_NG, RESULT_OK, RESULT_PARTIAL, RESULT_UNMEASURED
from .log_reader import MeetingStats, MemorySnapshot

MEGABYTES_PER_GIGABYTE: Final = 1024.0

# アプリサーバーを除く、動いていたプロセスの組 → (場面, 配分 GB)。
SCENES: Final = {
    frozenset(): ("会議をしていない", 0.5),
    frozenset({"conversion_process"}): ("翻訳モデルを変換している", 2.0),
    frozenset({"generation_worker", "conversion_process"}): (
        "翻訳モデルの変換中に、会議後の要約または質問を作っている",
        6.5,
    ),
    frozenset({"interpreter_worker"}): ("会議中", 2.5),
    frozenset({"interpreter_worker", "generation_worker"}): ("会議中に質問を作っている", 7.0),
    frozenset({"generation_worker"}): ("会議後に要約または質問を作っている", 5.0),
}


@dataclass(frozen=True)
class MemoryEvaluation:
    """メモリの使用量のまとまり 1 つの、配分との比較。"""

    snapshot: MemorySnapshot
    # 場面の名前。配分の表に無いプロセスの組のときは None。
    scene: str | None
    # 配分（MB）。場面が決まらなければ None。
    budget_mb: float | None
    # 4 つのプロセスの常駐メモリの合計（MB）。
    total_mb: float | None
    # 4 つのプロセスの、これまでの最大の合計（MB。同時の値ではない）。
    peak_total_mb: float | None
    result: str

    @property
    def ratio(self) -> float | None:
        """配分に対する使用量の割合。"""
        if self.total_mb is None or not self.budget_mb:
            return None
        return self.total_mb / self.budget_mb


def evaluate_snapshot(snapshot: MemorySnapshot) -> MemoryEvaluation:
    """使用量のまとまり 1 つを、場面の配分と比べる。"""
    roles = snapshot.roles() - {"app_server"}
    scene = SCENES.get(roles)
    total = snapshot.total_resident_mb()
    peaks = [
        row.peak_mb
        for row in snapshot.rows
        if row.role in snapshot.roles() and row.peak_mb is not None
    ]
    budget = None if scene is None else scene[1] * MEGABYTES_PER_GIGABYTE
    if total is None or budget is None:
        result = RESULT_UNMEASURED
    else:
        result = RESULT_OK if total <= budget else RESULT_NG
    return MemoryEvaluation(
        snapshot=snapshot,
        scene=None if scene is None else scene[0],
        budget_mb=budget,
        total_mb=total,
        peak_total_mb=sum(peaks) if peaks else None,
        result=result,
    )


def evaluate_memory(meeting: MeetingStats) -> list[MemoryEvaluation]:
    """会議の、メモリの使用量のまとまりを、すべて配分と比べる。"""
    return [evaluate_snapshot(snapshot) for snapshot in meeting.snapshots]


# 実際に使う状態の測定で、起きる順（手順の順）に並べた、観測するはずの 3 つの場面。
EXPECTED_SCENES: Final = (
    "会議中",
    "会議中に質問を作っている",
    "会議後に要約または質問を作っている",
)
# 配分に最も余裕が無い場面（利用時の配分 7.0GB。アプリが使えるメモリは約 8GB で、余裕は 1.0GB）。
# この場面を観測できていないと、メモリの配分に収まったとは言えない。
STRICTEST_SCENE: Final = "会議中に質問を作っている"


@dataclass(frozen=True)
class SceneCoverage:
    """観測するはずの場面 1 つについて、観測できたかと、最も高かった使用率。"""

    scene: str
    # 配分（MB）。
    budget_mb: float
    # 配分と比べられた記録の数。0 なら、観測できなかった。
    observed_count: int
    # 配分に対する使用量の割合の最大。観測できなかったときは None。
    worst_ratio: float | None
    # 配分に最も余裕が無い場面か。
    strictest: bool


def scene_coverage(evaluations: Iterable[MemoryEvaluation]) -> list[SceneCoverage]:
    """観測するはずの 3 つの場面を、手順の順に並べ、観測できたかと、最も高かった使用率を返す。

    配分と比べられなかった記録（合計が無い・場面が決まらない）は、観測に数えない。
    """
    items = list(evaluations)
    coverage = []
    for scene in EXPECTED_SCENES:
        ratios = [
            item.ratio
            for item in items
            if item.scene == scene and item.ratio is not None and item.total_mb is not None
        ]
        coverage.append(
            SceneCoverage(
                scene=scene,
                budget_mb=_budget_mb(scene),
                observed_count=len(ratios),
                worst_ratio=max(ratios) if ratios else None,
                strictest=scene == STRICTEST_SCENE,
            )
        )
    return coverage


def _budget_mb(scene: str) -> float:
    """場面の配分（MB）。"""
    return next(gb for name, gb in SCENES.values() if name == scene) * MEGABYTES_PER_GIGABYTE


def overall_result(evaluations: Iterable[MemoryEvaluation]) -> str:
    """全体の判定。

    - 1 つでも配分を超えれば、届かない（観測できなかった場面があっても）
    - 配分と比べられた記録が 1 つも無ければ、未測定
    - 観測するはずの 3 つの場面のうち、観測できなかった場面があれば、一部だけ測定（最も厳しい場面を
      観測できていないときも含む）
    - 3 つの場面がそろって収まれば、届いた
    """
    items = list(evaluations)
    results = [item.result for item in items]
    if RESULT_NG in results:
        return RESULT_NG
    if RESULT_OK not in results:
        return RESULT_UNMEASURED
    if any(entry.observed_count == 0 for entry in scene_coverage(items)):
        return RESULT_PARTIAL
    return RESULT_OK
