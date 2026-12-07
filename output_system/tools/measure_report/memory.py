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

from .log_reader import MeetingStats, MemorySnapshot

MEGABYTES_PER_GIGABYTE: Final = 1024.0

RESULT_OK: Final = "目標に届いた"
RESULT_NG: Final = "目標に届かない"
RESULT_UNMEASURED: Final = "未測定"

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


def overall_result(evaluations: Iterable[MemoryEvaluation]) -> str:
    """全体の判定。1 つでも配分を超えれば届かない。配分と比べられたものが 1 つも無ければ未測定。"""
    results = [item.result for item in evaluations]
    if RESULT_NG in results:
        return RESULT_NG
    if RESULT_OK in results:
        return RESULT_OK
    return RESULT_UNMEASURED
