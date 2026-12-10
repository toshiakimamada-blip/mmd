"""メモリの使用量と、場面ごとの配分との比較（measure_report.memory）のテスト。

配分は、非機能要件設計書「メモリの配分」の利用時の表（仮置き）。1GB は 1,024MB。
"""

import pytest
from measure_report import log_reader, memory
from measure_report.memory import RESULT_NG, RESULT_OK, RESULT_UNMEASURED

from measure_log_fakes import MEETING, LogBuilder


def evaluate(rows: dict[str, float], trigger: str = "meeting_ended") -> memory.MemoryEvaluation:
    """1 つの時点のメモリの記録から、配分との比較を作る。"""
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.memory(MEETING, 100, trigger, rows)
    meeting = log_reader.read_logs(builder.lines()).meetings[MEETING]
    (item,) = memory.evaluate_memory(meeting)
    return item


class TestScenes:
    """動いていたプロセスの組から、場面と配分を決める。"""

    @pytest.mark.parametrize(
        ("rows", "scene", "budget_gb"),
        [
            ({"app_server": 30}, "会議をしていない", 0.5),
            ({"app_server": 30, "conversion_process": 100}, "翻訳モデルを変換している", 2.0),
            (
                {"app_server": 30, "generation_worker": 100, "conversion_process": 100},
                "翻訳モデルの変換中に、会議後の要約または質問を作っている",
                6.5,
            ),
            ({"app_server": 30, "interpreter_worker": 100}, "会議中", 2.5),
            (
                {"app_server": 30, "interpreter_worker": 100, "generation_worker": 100},
                "会議中に質問を作っている",
                7.0,
            ),
            (
                {"app_server": 30, "generation_worker": 100},
                "会議後に要約または質問を作っている",
                5.0,
            ),
        ],
    )
    def test_should_pick_the_scene_and_budget_from_the_running_processes(
        self, rows, scene, budget_gb
    ):
        """
        【テスト対象】evaluate_snapshot（場面と配分）
        【テスト内容】動いていたプロセスの組を 6 通り渡す
        【期待結果】設計書の表どおりの場面と配分（GB を 1,024MB に直した値）になること
        """
        item = evaluate(rows)

        assert item.scene == scene
        assert item.budget_mb == budget_gb * 1024

    def test_should_decide_the_scene_even_without_the_app_server_row(self):
        """
        【テスト対象】evaluate_snapshot（アプリサーバーの行が無い記録）
        【テスト内容】通訳ワーカーの行だけがある記録
        【期待結果】会議中の場面になること
        """
        assert evaluate({"interpreter_worker": 900}).scene == "会議中"

    def test_should_leave_an_unknown_combination_unmeasured(self):
        """
        【テスト対象】evaluate_snapshot（配分の表に無いプロセスの組）
        【テスト内容】通訳ワーカーと変換プロセスが同時に動いている記録
        【期待結果】場面が None、判定は「未測定」
        """
        item = evaluate({"app_server": 30, "interpreter_worker": 100, "conversion_process": 100})

        assert (item.scene, item.budget_mb, item.result) == (None, None, RESULT_UNMEASURED)


class TestComparison:
    """使用量と配分の比較。"""

    def test_should_sum_the_four_processes_without_the_container(self):
        """
        【テスト対象】evaluate_snapshot（合計）
        【テスト内容】アプリサーバー 30MB・通訳ワーカー 900MB・コンテナ全体 4,000MB の記録
        【期待結果】合計は 930MB（コンテナ全体を含めない）。最大値の合計は、2 つのプロセスの最大値
                    （各 +10MB）の和 950MB。使用量は配分 2,560MB（2.5GB）の約 36% で、届いた
        """
        item = evaluate({"app_server": 30, "interpreter_worker": 900, "container": 4000})

        assert item.total_mb == 930
        assert item.peak_total_mb == 950
        assert item.ratio == pytest.approx(930 / 2560)
        assert item.result == RESULT_OK

    def test_should_accept_a_total_exactly_at_the_budget_and_reject_one_over(self):
        """
        【テスト対象】evaluate_snapshot（配分ちょうど・超え）
        【テスト内容】会議中の配分 2,560MB ちょうどの合計と、0.5MB 超える合計
        【期待結果】ちょうどは「目標に届いた」、超えたら「目標に届かない」
        """
        exactly = evaluate({"app_server": 560, "interpreter_worker": 2000})
        over = evaluate({"app_server": 560.5, "interpreter_worker": 2000})

        assert exactly.result == RESULT_OK
        assert over.result == RESULT_NG

    def test_should_judge_the_question_during_meeting_against_seven_gigabytes(self):
        """
        【テスト対象】evaluate_snapshot（会議中に質問を作っている場面）
        【テスト内容】合計 4,437MB と 7,300MB の、2 つの記録
        【期待結果】配分 7,168MB（7.0GB）に対して、前者は届いた、後者は届かない
        """
        low = evaluate(
            {"app_server": 30, "interpreter_worker": 900, "generation_worker": 3507},
            "job_finished",
        )
        high = evaluate(
            {"app_server": 30, "interpreter_worker": 900, "generation_worker": 6370},
            "job_finished",
        )

        assert (low.total_mb, low.result) == (4437, RESULT_OK)
        assert (high.total_mb, high.result) == (7300, RESULT_NG)

    def test_should_say_unmeasured_without_any_resident_memory(self):
        """
        【テスト対象】evaluate_snapshot（常駐メモリの値が無い記録）
        【テスト内容】コンテナ全体の行だけの記録
        【期待結果】合計が None、判定は「未測定」
        """
        item = evaluate({"container": 4000})

        assert (item.total_mb, item.result) == (None, RESULT_UNMEASURED)
        assert item.ratio is None


SCENE_ROWS = {
    "meeting": {"app_server": 30, "interpreter_worker": 900},
    "question": {"app_server": 30, "interpreter_worker": 900, "generation_worker": 3500},
    "after": {"app_server": 30, "generation_worker": 3500},
}


def three_scenes() -> list[memory.MemoryEvaluation]:
    """会議中・会議中に質問を作っている・会議後に作っている、3 つの場面の記録（どれも収まる）。"""
    return [
        evaluate(SCENE_ROWS["meeting"]),
        evaluate(SCENE_ROWS["question"], "job_finished"),
        evaluate(SCENE_ROWS["after"], "job_finished"),
    ]


class TestOverall:
    """全体の判定。"""

    def test_should_fail_when_any_scene_exceeds_the_budget(self):
        """
        【テスト対象】overall_result
        【テスト内容】配分に収まる記録と、超える記録、未測定の記録を渡す
        【期待結果】超える記録があれば、ほかの場面が観測できていなくても「目標に届かない」。
                    比べられた記録が無ければ「未測定」
        """
        ok = evaluate({"app_server": 30, "interpreter_worker": 900})
        ng = evaluate({"app_server": 30, "interpreter_worker": 5000})
        unknown = evaluate({"container": 100})

        assert memory.overall_result([ok, ng, unknown]) == RESULT_NG
        assert memory.overall_result([unknown]) == RESULT_UNMEASURED
        assert memory.overall_result([]) == RESULT_UNMEASURED

    def test_should_say_only_partly_measured_when_the_strictest_scene_was_not_seen(self):
        """
        【テスト対象】overall_result（配分が最も厳しい場面を観測できていない）
        【テスト内容】会議中と、会議後に作っている場面だけが、配分に収まった。会議中に質問を作っている
                    場面（配分 7.0GB。最も厳しい）の記録が無い
        【期待結果】「目標に届いた」とは言わず、「一部だけ測定」になること
        """
        evaluations = [
            evaluate(SCENE_ROWS["meeting"]),
            evaluate(SCENE_ROWS["after"], "job_finished"),
        ]

        assert memory.overall_result(evaluations) == "一部だけ測定"

    def test_should_say_reached_when_all_three_scenes_were_seen_and_fit(self):
        """
        【テスト対象】overall_result（3 つの場面がそろって収まった）
        【テスト内容】会議中・会議中に質問を作っている・会議後に作っている、の 3 つの場面が収まった
        【期待結果】「目標に届いた」
        """
        assert memory.overall_result(three_scenes()) == RESULT_OK

    def test_should_say_partly_measured_when_a_scene_other_than_the_strictest_is_missing(self):
        """
        【テスト対象】overall_result（会議中の場面を観測できていない）
        【テスト内容】会議中に質問を作っている場面と、会議後の場面だけが収まった
        【期待結果】観測していない場面があるため、「一部だけ測定」
        """
        evaluations = [
            evaluate(SCENE_ROWS["question"], "job_finished"),
            evaluate(SCENE_ROWS["after"]),
        ]

        assert memory.overall_result(evaluations) == "一部だけ測定"


class TestSceneCoverage:
    """観測できた場面と、観測できなかった場面。"""

    def test_should_list_each_expected_scene_with_the_worst_ratio(self):
        """
        【テスト対象】scene_coverage
        【テスト内容】会議中が 2 回（合計 930MB と 1,430MB）と、会議後の場面が観測できた。
                    会議中に質問を作っている場面は、観測できなかった
        【期待結果】場面は、配分の大きい順ではなく、手順で起きる順（会議中・会議中に質問を作っている・
                    会議後）で 3 つ並び、観測できた場面は最も高い使用率、観測できなかった場面は
                    観測なしになること。最も厳しい場面が観測できていないことが分かる
        """
        evaluations = [
            evaluate({"app_server": 30, "interpreter_worker": 900}),
            evaluate({"app_server": 30, "interpreter_worker": 1400}),
            evaluate(SCENE_ROWS["after"], "job_finished"),
        ]

        coverage = memory.scene_coverage(evaluations)

        assert [(c.scene, c.observed_count) for c in coverage] == [
            ("会議中", 2),
            ("会議中に質問を作っている", 0),
            ("会議後に要約または質問を作っている", 1),
        ]
        assert coverage[0].worst_ratio == pytest.approx(1430 / 2560)
        assert coverage[1].worst_ratio is None
        assert [c.strictest for c in coverage] == [False, True, False]

    def test_should_ignore_snapshots_that_do_not_belong_to_a_scene(self):
        """
        【テスト対象】scene_coverage（配分の表に無い組み合わせ）
        【テスト内容】通訳ワーカーと変換プロセスが同時に動く記録だけがある
        【期待結果】3 つの場面は、どれも観測なし
        """
        coverage = memory.scene_coverage(
            [evaluate({"app_server": 30, "interpreter_worker": 100, "conversion_process": 100})]
        )

        assert [c.observed_count for c in coverage] == [0, 0, 0]
