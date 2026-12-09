"""測定結果の報告書（measure_report.report と、集計コマンドの出力）のテスト。

報告書の作りは、結論（要対応か）→ 目標と測った値 → 測った値の内訳（事実）→ 原因の推測と
候補の手立て（意見）の順。目標の全項目に、測った値か「未測定」が入ること、事実と意見が別の
見出しに分かれること、除く区間ごとの最大の遅れと戻るまでの時間が別の列になることを、
合成ログで確かめる。
"""

import re

import pytest
from measure_report import log_reader, report

from measure_log_fakes import MEETING, OTHER_MEETING, LogBuilder

END = 7200.0
ITEM_NAMES = (
    "字幕の遅れ",
    "2 時間連続の動作",
    "質問の作成時間",
    "要約の作成時間",
    "会議開始時の待ち時間",
    "メモリ",
)


def render(builder: LogBuilder, **options) -> str:
    """合成ログから報告書を作る。"""
    return report.render_report(log_reader.read_logs(builder.lines()), **options)


def good_meeting(gap: tuple[float, float] | None = None) -> LogBuilder:
    """2 時間の、問題の無い会議。質問を 1 回、会議中に押し、要約はできる。

    gap（始まり, 終わり）を渡すと、その間（秒）は字幕が出ない。
    """
    builder = LogBuilder()
    builder.meeting_started(MEETING, 0)
    builder.subtitle(MEETING, sent=18, delay=6.0, first_subtitle_ms=18000)
    builder.steady_subtitles(MEETING, start=25, stop=1795, every=5, delay=4.0)
    builder.job(
        "questions", MEETING, "q1", accepted=1800, started=1810, finished=1950, startup=20, load=10
    )
    builder.memory(
        MEETING,
        1950.1,
        "job_finished",
        {"app_server": 40, "interpreter_worker": 900, "generation_worker": 3500},
        trace_id="q1",
        job_type="questions",
    )
    for sent, delay in ((1900, 60), (1960, 8)):
        builder.subtitle(MEETING, sent=sent, delay=delay)
    if gap is None:
        builder.steady_subtitles(MEETING, start=1965, stop=7195, every=5, delay=4.0)
    else:
        builder.steady_subtitles(MEETING, start=1965, stop=gap[0], every=5, delay=4.0)
        builder.steady_subtitles(MEETING, start=gap[1], stop=7195, every=5, delay=4.0)
    builder.memory(MEETING, END, "meeting_ended", {"app_server": 40, "interpreter_worker": 1100})
    builder.meeting_ended(MEETING, END)
    builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + 600)
    builder.memory(
        MEETING,
        END + 600.1,
        "job_finished",
        {"app_server": 40, "generation_worker": 3600},
        trace_id="s1",
        job_type="summary",
    )
    return builder


def section_of(text: str, heading: str) -> str:
    """見出し（先頭が一致するもの）から、次の同じ階層以上の見出しの手前までの本文。"""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"(#{1,6}) (.*)", line)
        if match and match.group(2).startswith(heading):
            level = len(match.group(1))
            end = len(lines)
            for later in range(index + 1, len(lines)):
                later_match = re.match(r"(#{1,6}) ", lines[later])
                if later_match and len(later_match.group(1)) <= level:
                    end = later
                    break
            return "\n".join(lines[index:end])
    raise AssertionError(f"見出し「{heading}」がありません")


def table_rows(text: str, first_header_cell: str) -> list[list[str]]:
    """最初の見出しの欄が一致する表の、データ行（セルの並び）。"""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("| ") and line.strip("| ").split(" | ")[0] == first_header_cell:
            rows = []
            for row in lines[index + 2 :]:
                if not row.startswith("|"):
                    break
                rows.append([cell.strip() for cell in row.strip().strip("|").split(" | ")])
            return rows
    raise AssertionError(f"見出しの最初の欄が「{first_header_cell}」の表がありません")


class TestStructure:
    """報告書の作り。"""

    def test_should_put_the_conclusion_before_the_evidence(self):
        """
        【テスト対象】render_report（見出しの順）
        【テスト内容】問題の無い 2 時間の会議の報告書を作る
        【期待結果】見出しが、結論（要対応か）→ 会議 → 目標と、測った値 → 測った値の内訳（事実）→
                    原因の推測と、候補の手立て（意見）→ 測定の条件 → 付録の順に並ぶこと
        """
        text = render(good_meeting())

        headings = [line.lstrip("#").strip() for line in text.splitlines() if line.startswith("#")]
        wanted = [
            "結論（要対応か）",
            f"会議 `{MEETING}`",
            "目標と、測った値",
            "測った値の内訳（事実）",
            "原因の推測と、候補の手立て（意見）",
            "測定の条件",
            "付録",
        ]
        positions = [headings.index(name) for name in wanted]
        assert positions == sorted(positions)

    def test_should_keep_guesses_out_of_the_facts(self):
        """
        【テスト対象】render_report（事実と意見の分離）
        【テスト内容】質問の作成が長くかかった会議の報告書を作る
        【期待結果】「推測」と書いた文は、「原因の推測と、候補の手立て（意見）」の節にだけあり、
                    「測った値の内訳（事実）」の節には無いこと
        """
        builder = good_meeting()
        builder.job(
            "questions", MEETING, "q2", accepted=7300, started=7900, finished=8800, wait=600
        )

        text = render(builder)

        assert "（推測）" in section_of(text, "原因の推測と、候補の手立て（意見）")
        assert "推測" not in section_of(text, "測った値の内訳（事実）")

    def test_should_put_every_target_in_the_table_with_a_value_or_unmeasured(self):
        """
        【テスト対象】render_report（目標と測った値の対応表）
        【テスト内容】質問も要約もメモリの記録も無い、字幕だけの会議の報告書を作る
        【期待結果】6 つの目標の行がすべてあり、測った値の欄が空でなく、測れなかった項目の判定が
                    「未測定」になること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=10, delay=4.0)
        builder.meeting_ended(MEETING, 100)

        rows = table_rows(render(builder), "項目")

        assert [row[0] for row in rows] == list(ITEM_NAMES)
        assert all(row[2] and row[2] != "—" for row in rows)
        by_name = {row[0]: row for row in rows}
        assert by_name["質問の作成時間"][3] == "**未測定**"
        assert by_name["要約の作成時間"][3] == "**未測定**"
        assert by_name["メモリ"][3] == "**未測定**"

    def test_should_write_provisional_targets_as_provisional(self):
        """
        【テスト対象】render_report（仮置きの目標）
        【テスト内容】対応表の目標の欄を見る
        【期待結果】仮置きの 5 項目（2 時間連続・質問・要約・開始待ち・メモリ）の目標に「仮置き」と
                    あり、利用者が決めた字幕の遅れの目標には、仮置きとは書かないこと
        """
        rows = {row[0]: row for row in table_rows(render(good_meeting()), "項目")}

        for name in ITEM_NAMES[1:]:
            assert "仮置き" in rows[name][1], name
        assert "仮置き" not in rows["字幕の遅れ"][1]

    def test_should_place_the_development_reference_in_its_own_column(self):
        """
        【テスト対象】render_report（開発環境の参考値）
        【テスト内容】対応表の「測った値」と「開発環境の参考値」の欄を見る
        【期待結果】開発環境の値（字幕の遅れの中央値 12.27 秒）は、参考値の欄にだけあり、
                    測った値の欄には無いこと。6 項目すべてに参考値があること
        """
        rows = {row[0]: row for row in table_rows(render(good_meeting()), "項目")}

        assert "12.27 秒" in rows["字幕の遅れ"][4]
        assert "12.27" not in rows["字幕の遅れ"][2]
        assert all(rows[name][4] != "—" for name in ITEM_NAMES)

    def test_should_make_every_table_row_as_wide_as_its_header(self):
        """
        【テスト対象】render_report（表の形）
        【テスト内容】問題がある会議・無い会議の報告書のすべての表の、行ごとの欄の数を数える
        【期待結果】どの表も、行の欄の数が見出し行と同じ（Markdown で崩れない）
        """
        builder = good_meeting()
        builder.job("questions", OTHER_MEETING, "x", accepted=100, started=110, finished=200)
        text = render(builder)

        block: list[str] = []
        for line in [*text.splitlines(), ""]:
            if line.startswith("|"):
                block.append(line)
                continue
            if block:
                counts = {len(re.findall(r"(?<!\\)\|", row)) for row in block}
                assert len(counts) == 1, f"欄の数が違う表があります: {block[0][:60]}"
                block = []

    def test_should_say_when_there_is_no_meeting(self):
        """
        【テスト対象】render_report（会議の記録が無いログ）
        【テスト内容】会議の記録が 1 件も無いログから報告書を作る
        【期待結果】結論に、会議の記録が見つからなかったことだけが書かれること
        """
        text = report.render_report(log_reader.read_logs(["INFO: なし"]))

        assert "会議の記録が見つかりませんでした" in section_of(text, "結論（要対応か）")

    def test_should_show_the_time_the_report_was_made_in_japan_time(self):
        """
        【テスト対象】render_report（作成日時）
        【テスト内容】作成日時（UTC 2026-12-07 05:00:00）を渡して報告書を作る
        【期待結果】日本時間の「2026-12-07 14:00:00（JST）」が書かれること。渡さなければ書かないこと
        """
        epoch_value = 1796619600.0  # 2026-12-07 05:00:00 UTC

        with_time = render(good_meeting(), generated_at=epoch_value)
        without = render(good_meeting())

        assert "作成: 2026-12-07 14:00:00（JST）" in with_time
        assert "作成:" not in without


class TestConclusion:
    """結論（要対応か）。"""

    def test_should_say_no_action_is_needed_when_everything_reached_the_goal(self):
        """
        【テスト対象】render_report（すべて届いた会議の結論）
        【テスト内容】問題の無い 2 時間の会議の報告書を作る
        【期待結果】結論に「要対応の項目はありません」とあり、6 項目すべてが「目標に届いた」
        """
        text = render(good_meeting())

        assert "要対応の項目はありません" in section_of(text, "結論（要対応か）")
        rows = table_rows(text, "項目")
        assert [row[3] for row in rows] == ["**目標に届いた**"] * 6

    def test_should_say_action_is_needed_and_name_the_items_that_missed(self):
        """
        【テスト対象】render_report（目標に届かない会議の結論）
        【テスト内容】2 時間の会議で、区間の外に遅れ 15 秒の字幕があり、会議中の質問の作成が
                    5 分かかった
        【期待結果】結論が「要対応です」で、届かない項目に、字幕の遅れ・質問の作成時間が挙がり、
                    2 時間連続の動作も挙がること。要約の作成時間・開始待ち・メモリは挙がらない
        """
        builder = good_meeting()
        builder.subtitle(MEETING, sent=5000.5, delay=15.0)
        builder.job("questions", MEETING, "q9", accepted=3000, started=3010, finished=3300)

        conclusion = section_of(render(builder), "結論（要対応か）")

        assert "要対応です" in conclusion
        assert (
            "目標に届かない項目は、字幕の遅れ・2 時間連続の動作・質問の作成時間です" in conclusion
        )

    def test_should_say_redo_is_needed_and_not_action_for_an_interrupted_meeting(self):
        """
        【テスト対象】render_report（利用者の操作で中断した会議の結論）
        【テスト内容】会議が、画面との接続が切れて中断した
        【期待結果】結論に「要対応です」とは書かず、測り直しが要る項目（字幕の遅れ・2 時間連続の
                    動作）が挙がること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.meeting_interrupted(MEETING, 510)

        conclusion = section_of(render(builder), "結論（要対応か）")

        assert "要対応です" not in conclusion
        assert "測り直しが要る項目は、字幕の遅れ・2 時間連続の動作です" in conclusion

    def test_should_list_meetings_in_a_table_when_there_are_several(self):
        """
        【テスト対象】render_report（会議が複数あるログ）
        【テスト内容】2 件の会議があるログから報告書を作る
        【期待結果】結論に、会議ごとの判定の一覧の表があり、会議ごとの節が 2 つあること
        """
        builder = good_meeting()
        builder.meeting_started(OTHER_MEETING, 20000)
        builder.subtitle(OTHER_MEETING, sent=20010, delay=4.0)
        builder.meeting_ended(OTHER_MEETING, 20100)

        text = render(builder)

        rows = table_rows(section_of(text, "結論（要対応か）"), "会議")
        assert [row[0] for row in rows] == [f"`{MEETING}`", f"`{OTHER_MEETING}`"]
        assert f"## 会議 `{OTHER_MEETING}`" in text

    def test_should_point_to_the_decisions_the_user_has_to_make(self):
        """
        【テスト対象】render_report（利用者に決めてほしいこと）
        【テスト内容】戻った除く区間がある会議の報告書を作る
        【期待結果】結論から、決めてほしいことの節を指し、その節に、戻った区間の長さを受け入れるかが
                    書かれること
        """
        text = render(good_meeting())

        assert "利用者に決めてほしいことと、候補の手立ては" in section_of(text, "結論（要対応か）")
        opinions = section_of(text, "原因の推測と、候補の手立て（意見）")
        assert "会議の終了までに戻った区間の長さには、上限を置いていません" in opinions
        assert "質問の作成（最大の遅れ 60.00 秒、戻るまで 10.0 秒）" in opinions


class TestSectionTable:
    """除く区間ごとの、最大の遅れと、戻るまでの時間。"""

    def test_should_report_the_maximum_delay_and_the_time_to_return_in_separate_columns(self):
        """
        【テスト対象】render_report（除く区間の表）
        【テスト内容】質問の作成による区間（1,800 秒に受け付け、1,950 秒に終了、1,960 秒に戻る。
                    区間の中の遅れの最大は 60 秒）がある会議の報告書を作る
        【期待結果】質問の作成の行で、最大の遅れが 60.00 秒、戻るまでの時間が 10.0 秒と、別の列に
                    入り、始まりが 0:30:00、原因が終わった時点が 0:32:30、
                    終わりが 0:32:40 になること
        """
        rows = table_rows(render(good_meeting()), "区間の種類")

        question = next(row for row in rows if row[0] == "質問の作成")
        assert question[1:] == [
            "0:30:00",
            "0:32:30",
            "0:32:40",
            "60.00 秒",
            "10.0 秒",
            "2",
            "戻った",
        ]

    def test_should_say_not_returned_and_fail_the_delay_when_a_section_never_returns(self):
        """
        【テスト対象】render_report（戻らなかった区間）
        【テスト内容】質問の作成が終わったあと、会議の終了まで、字幕の遅れが 30 秒のままの会議
        【期待結果】質問の作成の行の「戻るまでの時間」が「戻らなかった」。字幕の遅れは「目標に届かない」。
                    理由に、会議の終了までに戻らなかったことが書かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=1795, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=1800, started=1810, finished=1950)
        builder.steady_subtitles(MEETING, start=1800, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)

        text = render(builder)

        question = next(row for row in table_rows(text, "区間の種類") if row[0] == "質問の作成")
        assert question[4:] == ["30.00 秒", "戻らなかった", question[6], "戻らなかった"]
        delay = section_of(text, "字幕の遅れ")
        assert "判定: **目標に届かない**" in delay
        assert "会議の終了までに戻りませんでした" in delay

    def test_should_show_the_time_from_the_job_end_to_the_meeting_end_when_cut(self):
        """
        【テスト対象】render_report（会議の終了で打ち切りの区間）
        【テスト内容】打ち切りの基準時刻（6,600 秒）より後の 6,700 秒に質問を受け付け、6,900 秒に
                    終了し、会議の終了まで戻らない
        【期待結果】「戻るまでの時間」が「会議の終了で打ち切り（作成ジョブの終了から会議の終了まで
                    5 分）」。結末は「会議の終了で打ち切り」で、字幕の遅れは届いたまま
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=6695, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=6700, started=6710, finished=6900)
        builder.steady_subtitles(MEETING, start=6700, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)

        text = render(builder)

        question = next(row for row in table_rows(text, "区間の種類") if row[0] == "質問の作成")
        assert question[5] == "会議の終了で打ち切り（作成ジョブの終了から会議の終了まで 5 分）"
        assert question[7] == "会議の終了で打ち切り"
        assert "判定: **目標に届いた**" in section_of(text, "字幕の遅れ")

    def test_should_name_every_kind_in_a_merged_section(self):
        """
        【テスト対象】render_report（重なってまとまった区間）
        【テスト内容】会議の開始直後に質問を受け付け、AI モデルの読み込みによる区間と重なる
        【期待結果】区間の種類の欄が「AI モデルの読み込み＋質問の作成」のように、含まれる種類を
                    並べること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=40, delay=30.0, first_subtitle_ms=40000)
        builder.job("questions", MEETING, "q1", accepted=10, started=20, finished=60)
        builder.subtitle(MEETING, sent=70, delay=5.0)
        builder.steady_subtitles(MEETING, start=75, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)

        rows = table_rows(render(builder), "区間の種類")

        assert [row[0] for row in rows] == ["AI モデルの読み込み＋質問の作成"]


class TestStaleJobBeforeRestart:
    """アプリが起動し直される前の作成ジョブを、いまの会議の区間に数えないこと。"""

    def test_should_not_name_the_other_meeting_summary_for_a_job_left_by_a_restart(self):
        """
        【テスト対象】render_report（起動し直しの前の要約）
        【テスト内容】docker logs に、前の起動で作り始めたまま終わりの記録が無い要約と、アプリの
                    起動し直しがあり、そのあとに、問題の無い会議が始まる
        【期待結果】除く区間の種類に「ほかの会議の要約」が出ず、AI モデルの読み込みだけになること
        """
        builder = good_meeting()
        builder.job("summary", OTHER_MEETING, "old", accepted=-5000, started=-4900)
        builder.runtime("Started server process [1]", -1000)

        rows = table_rows(render(builder), "区間の種類")

        assert "ほかの会議の要約" not in "".join(row[0] for row in rows)


class TestTrend:
    """字幕の遅れの推移。"""

    def test_should_split_the_subtitles_into_ten_minute_rows(self):
        """
        【テスト対象】render_report（字幕の遅れの推移）
        【テスト内容】2 時間の会議の報告書を作る
        【期待結果】0〜10 分から 110〜120 分まで 12 行になり、字幕の件数の合計が、会議の字幕の
                    件数と同じになること。質問の区間を含む行の、遅れの最大が 60 秒になること
        """
        builder = good_meeting()
        text = render(builder)

        rows = table_rows(text, "経過時間")

        assert [row[0] for row in rows][0] == "0〜10 分"
        assert [row[0] for row in rows][-1] == "110〜120 分"
        assert len(rows) == 12
        assert (
            sum(int(row[1]) for row in rows)
            == log_reader.read_logs(builder.lines()).meetings[MEETING].subtitle_count
        )
        assert rows[3][4] == "60.00 秒"


class TestCreationAndMemory:
    """作成時間・メモリ・開始待ち。"""

    def test_should_separate_the_wait_from_the_creation_time(self):
        """
        【テスト対象】render_report（作成時間と順番を待った時間）
        【テスト内容】要約の作成中に押した質問（受け付けから 20 分、そのうち 18 分は順番待ち）がある
                    会議の報告書を作る
        【期待結果】作成時間・順番を待った時間・待ちを除く時間が、別の列に入ること
        """
        builder = good_meeting()
        builder.job(
            "questions", MEETING, "q2", accepted=7300, started=8400, finished=8500, wait=1080
        )

        rows = table_rows(render(builder), "場面")

        during = next(row for row in rows if row[0] == "要約の作成中に押した質問")
        assert during[1:4] == ["20 分", "18 分", "2 分"]
        assert during[6] == "目標に届かない"

    def test_should_compare_the_memory_with_the_budget_of_each_scene(self):
        """
        【テスト対象】render_report（メモリの使用量）
        【テスト内容】会議中に質問を作っている場面と、会議中の場面のメモリの記録がある会議
        【期待結果】場面ごとに、4 プロセスの合計・配分・割合・判定が出ること
        """
        rows = table_rows(render(good_meeting()), "時点")

        in_question = next(row for row in rows if row[1] == "会議中に質問を作っている")
        assert in_question[3:6] == ["4440.0", "7168.0", "62%"]
        assert in_question[7] == "目標に届いた"
        assert any(row[1] == "会議中" and row[5] == "45%" for row in rows)

    def test_should_report_the_startup_wait_against_two_minutes(self):
        """
        【テスト対象】render_report（会議開始時の待ち時間）
        【テスト内容】最初の字幕まで 18 秒の会議と、150 秒の会議の報告書を作る
        【期待結果】18 秒は「目標に届いた」、150 秒（2 分 30 秒）は「目標に届かない」
        """
        slow = LogBuilder()
        slow.meeting_started(MEETING, 0)
        slow.subtitle(MEETING, sent=150, delay=4.0, first_subtitle_ms=150000)
        slow.meeting_ended(MEETING, 200)

        fast_rows = {row[0]: row for row in table_rows(render(good_meeting()), "項目")}
        slow_rows = {row[0]: row for row in table_rows(render(slow), "項目")}

        assert fast_rows["会議開始時の待ち時間"][2:4] == ["18.0 秒", "**目標に届いた**"]
        assert slow_rows["会議開始時の待ち時間"][2:4] == ["2 分 30 秒", "**目標に届かない**"]


class TestContinuity:
    """2 時間連続の動作。"""

    def test_should_tell_the_user_when_the_app_side_cause_may_be_the_pc(self):
        """
        【テスト対象】render_report（アプリが止まった中断）
        【テスト内容】会議の途中でアプリが止まり（Shutting down）、会議が中断した
        【期待結果】2 時間連続の動作は「目標に届かない」。中断の原因を示し、PC の停止やスリープが
                    原因ではなかったかを確かめる、と書かれること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=500, every=5, delay=4.0)
        builder.runtime("Shutting down", 509)
        builder.meeting_interrupted(MEETING, 510)

        text = render(builder)

        rows = {row[0]: row for row in table_rows(text, "項目")}
        assert rows["2 時間連続の動作"][3] == "**目標に届かない**"
        assert rows["字幕の遅れ"][3] == "**測り直し**"
        continuity = section_of(text, "2 時間連続の動作")
        assert "アプリが止まったため、会議が中断しました" in continuity
        assert "PC の停止やスリープが原因ではなかったかを、利用者に確かめます" in continuity

    def test_should_say_the_meeting_is_too_short_for_two_hours(self):
        """
        【テスト対象】render_report（2 時間に満たない会議）
        【テスト内容】1 時間の会議の報告書を作る
        【期待結果】2 時間連続の動作が「測り直し」で、理由に 2 時間に満たないことが書かれ、
                    字幕の遅れの判定は、ふつうに「目標に届いた」になること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=3590, every=5, delay=4.0)
        builder.meeting_ended(MEETING, 3600)

        text = render(builder)

        rows = {row[0]: row for row in table_rows(text, "項目")}
        assert rows["2 時間連続の動作"][3] == "**測り直し**"
        assert rows["字幕の遅れ"][3] == "**目標に届いた**"
        assert "2 時間に満たない" in section_of(text, "2 時間連続の動作")

    def test_should_list_the_stalls_longer_than_the_limit(self):
        """
        【テスト対象】render_report（音声がたまっていたのに、字幕が基準を超えて出なかった箇所）
        【テスト内容】3,000 秒の字幕のあと、3,400 秒の字幕まで空く。3,400 秒の字幕の先頭の音声は、
                    2,990 秒に届いていた。基準は 180 秒
        【期待結果】間隔の表に、種類「音声がたまっていた（不合格）」、始まり 0:50:00・
                    終わり 0:56:40・
                    間隔 6 分 40 秒が出ること
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=3000, every=5, delay=4.0)
        builder.subtitle(MEETING, sent=3400, delay=410.0)
        builder.steady_subtitles(MEETING, start=3405, stop=7190, every=5, delay=4.0)
        builder.meeting_ended(MEETING, END)

        rows = table_rows(render(builder, gap_limit_s=180.0), "間隔の種類")

        assert rows == [["音声がたまっていた（不合格）", "0:50:00", "0:56:40", "6 分 40 秒"]]

    def test_should_list_a_quiet_gap_as_something_to_check_and_not_as_action_needed(self):
        """
        【テスト対象】render_report（無音の疑いの箇所）
        【テスト内容】3,000〜3,400 秒に字幕が出ないが、そのあとの字幕の先頭の音声は、
                    3,396 秒に届いた
                    （その間、音声は届いていない）。ほかに問題は無い 2 時間の会議
        【期待結果】間隔の表に、種類「無音の疑い（要確認）」が出る。結論は「要対応です」にならず、
                    「要確認」を、判定を変えていないと添えて書く。2 時間連続の動作は「目標に届いた」
        """
        text = render(good_meeting(gap=(3000, 3400)))

        rows = table_rows(text, "間隔の種類")
        assert rows == [["無音の疑い（要確認）", "0:50:00", "0:56:40", "6 分 40 秒"]]
        conclusion = section_of(text, "結論（要対応か）")
        assert "要対応です" not in conclusion
        assert "要確認" in conclusion
        assert "判定は変えていません" in conclusion
        assert {r[0]: r for r in table_rows(text, "項目")}["2 時間連続の動作"][3] == (
            "**目標に届いた**"
        )

    def test_should_show_the_error_codes_and_counts_of_the_meeting(self):
        """
        【テスト対象】render_report（会議ごとのエラーコードと件数）
        【テスト内容】文字起こしの失敗 2 件、翻訳の失敗 1 件（字幕を落とさない）、ほかの会議の
                    文字起こしの失敗 1 件
        【期待結果】2 時間連続の動作の内訳に、この会議のエラーコードと件数の表が出る。文字起こしの
                    失敗は「字幕が途切れないの判定に使う」、翻訳の失敗は「使わない」。ほかの会議の
                    分は入らない。2 時間連続の動作は「目標に届かない」
        """
        builder = good_meeting()
        builder.error("SUBTITLE_TRANSCRIPTION_FAILED", 3000, MEETING)
        builder.error("SUBTITLE_TRANSCRIPTION_FAILED", 3100, MEETING)
        builder.error("SUBTITLE_TRANSLATION_FAILED", 3200, MEETING)
        builder.error("SUBTITLE_TRANSCRIPTION_FAILED", 3300, OTHER_MEETING)

        text = render(builder)

        rows = table_rows(section_of(text, "2 時間連続の動作"), "エラーコード")
        assert rows == [
            ["SUBTITLE_TRANSCRIPTION_FAILED", "2", "使う（目標に届かない）"],
            ["SUBTITLE_TRANSLATION_FAILED", "1", "使わない"],
        ]
        assert {r[0]: r for r in table_rows(text, "項目")}["2 時間連続の動作"][3] == (
            "**目標に届かない**"
        )

    def test_should_say_that_there_is_no_error_when_none_was_logged(self):
        """
        【テスト対象】render_report（エラーログが無い会議）
        【テスト内容】エラーログが 1 件も無い会議
        【期待結果】2 時間連続の動作の内訳に、エラーログが無いことが書かれる
        """
        text = render(good_meeting())

        assert "この会議のエラーログは、ありません" in section_of(text, "2 時間連続の動作")


class TestMemoryScenes:
    """メモリの場面の網羅。観測できた場面と、できなかった場面。"""

    def test_should_list_observed_and_unobserved_scenes_and_say_only_partly_measured(self):
        """
        【テスト対象】render_report（配分が最も厳しい場面を観測できていない会議）
        【テスト内容】会議中の場面と、会議後に要約を作っている場面のメモリだけが記録された
                    （会議中に質問を作っている場面の記録が無い）
        【期待結果】メモリの判定が「一部だけ測定」（「目標に届いた」ではない）。場面の表に、
                    3 つの場面が並び、会議中に質問を作っている場面は「観測なし」。結論は「測れて
                    いない項目」に、メモリを一部だけ測れた項目として挙げる
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=10, delay=4.0, first_subtitle_ms=10000)
        builder.memory(MEETING, 100, "meeting_ended", {"app_server": 40, "interpreter_worker": 900})
        builder.meeting_ended(MEETING, 100)
        builder.memory(MEETING, 400, "job_finished", {"app_server": 40, "generation_worker": 3600})

        text = render(builder)

        rows = table_rows(text, "メモリの場面")
        assert [(r[0], r[2]) for r in rows] == [
            ("会議中", "観測できた（1 回）"),
            ("会議中に質問を作っている", "観測なし"),
            ("会議後に要約または質問を作っている", "観測できた（1 回）"),
        ]
        assert {r[0]: r for r in table_rows(text, "項目")}["メモリ"][3] == "**一部だけ測定**"
        conclusion = section_of(text, "結論（要対応か）")
        assert "一部だけ測れた項目は、メモリです" in conclusion

    def test_should_say_reached_when_all_three_scenes_were_observed(self):
        """
        【テスト対象】render_report（3 つの場面がそろった会議）
        【テスト内容】問題の無い 2 時間の会議（3 つの場面のメモリが記録されている）
        【期待結果】メモリの判定が「目標に届いた」。場面の表に「観測なし」が無い
        """
        text = render(good_meeting())

        rows = table_rows(text, "メモリの場面")
        assert all(r[2].startswith("観測できた") for r in rows)
        assert {r[0]: r for r in table_rows(text, "項目")}["メモリ"][3] == "**目標に届いた**"

    def test_should_say_the_peak_is_not_a_same_moment_value(self):
        """
        【テスト対象】render_report（最大値の合計の扱い）
        【テスト内容】メモリの節の文面と、表の見出しを見る
        【期待結果】最大値の合計は、各プロセスのこれまでの最大の和で、同じ時点の値ではないことが
                    書かれ、表の見出しにも出ること
        """
        text = render(good_meeting())

        memory = section_of(text, "メモリの使用量")
        assert "同じ時点の値ではありません" in memory
        assert "最大値の合計（MB。同じ時点の値ではない）" in memory


class TestNotes:
    """手順の抜けの注記。判定は変えない。"""

    def test_should_note_the_missing_in_meeting_question_without_changing_the_judgement(self):
        """
        【テスト対象】render_report（会議中の質問が無い会議）
        【テスト内容】会議中に質問を作らない、問題の無い 2 時間の会議
        【期待結果】字幕の遅れと 2 時間連続の動作が「目標に届いた」のままで、対応表の測った値の欄に
                    「手順の抜け（会議中の質問が無い）」と、判断待ちである旨が書かれる。
                    結論は「要対応です」にならない
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.subtitle(MEETING, sent=18, delay=6.0, first_subtitle_ms=18000)
        builder.steady_subtitles(MEETING, start=25, stop=7195, every=5, delay=4.0)
        builder.memory(
            MEETING, END, "meeting_ended", {"app_server": 40, "interpreter_worker": 1100}
        )
        builder.meeting_ended(MEETING, END)
        builder.job("summary", MEETING, "s1", accepted=END, started=END + 1, finished=END + 600)

        text = render(builder)

        rows = {r[0]: r for r in table_rows(text, "項目")}
        for name in ("字幕の遅れ", "2 時間連続の動作"):
            assert "手順の抜け（会議中の質問が無い）" in rows[name][2], name
        assert rows["字幕の遅れ"][3] == "**目標に届いた**"
        assert rows["2 時間連続の動作"][3] == "**目標に届いた**"
        conclusion = section_of(text, "結論（要対応か）")
        assert "要対応です" not in conclusion
        assert "判断待ち" in conclusion

    def test_should_not_note_when_a_question_was_made_during_the_meeting(self):
        """
        【テスト対象】render_report（会議中の質問がある会議）
        【テスト内容】基準時刻より前に、会議中の質問を作った、問題の無い会議
        【期待結果】「手順の抜け」の注記が無い
        """
        assert "手順の抜け" not in render(good_meeting())


class TestUnreadableLines:
    """読めない字幕の行。"""

    def test_should_show_the_count_and_ask_for_a_redo(self):
        """
        【テスト対象】render_report（日時が読めない字幕の行）
        【テスト内容】遅れが大きいのに、画面へ送った日時が壊れた字幕の行が 2 件ある 2 時間の会議
        【期待結果】字幕の遅れが「測り直し」。対応表と内訳に、読めない行が 2 件と書かれる。
                    結論は、測り直しが要る項目に字幕の遅れを挙げる
        """
        builder = good_meeting()
        for sent in (3000, 3010):
            builder.processing(
                "subtitle_sent", sent, MEETING, duration_ms=60000, sent_at="壊れた日時"
            )

        text = render(builder)

        rows = {r[0]: r for r in table_rows(text, "項目")}
        assert rows["字幕の遅れ"][3] == "**測り直し**"
        assert "日時が読めない字幕の行が 2 件" in rows["字幕の遅れ"][2]
        assert "日時が読めない字幕の行が 2 件" in section_of(text, "字幕の遅れ")
        assert "測り直しが要る項目は、字幕の遅れ" in section_of(text, "結論（要対応か）")


class TestStartupNote:
    """会議開始時の待ち時間に入る時間。"""

    def test_should_say_that_the_time_until_the_audio_starts_is_included(self):
        """
        【テスト対象】render_report（会議開始時の待ち時間の注意）
        【テスト内容】会議開始時の待ち時間の節と、対応表の目標の欄を見る
        【期待結果】会議を作ってから、利用者が音声を流し始めるまでの時間も入ることが書かれる
        """
        text = render(good_meeting())

        assert "利用者が音声を流し始めるまでの時間も入ります" in section_of(
            text, "会議開始時の待ち時間"
        )
        rows = {r[0]: r for r in table_rows(text, "項目")}
        assert "音声を流し始めるまでの時間を含む" in rows["会議開始時の待ち時間"][1]


class TestTrendAndDefaults:
    """推移表の件数と、既定値。"""

    def test_should_count_the_trend_over_limit_by_the_same_rule_as_the_judgement(self):
        """
        【テスト対象】render_report（推移表の「区間の外で 10 秒超」）
        【テスト内容】会議の開始から 2 時間を超えて届いた発話の字幕（遅れ 30 秒）が、
                    区間の外にある。
                    判定は、2 時間を超えた発話を数えない
        【期待結果】推移表の「区間の外で 10 秒超」の合計が、判定の件数（0 件）と同じ 0 になる
        """
        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=7190, every=5, delay=4.0)
        builder.subtitle(MEETING, sent=7231, delay=30.0, received=7201)
        builder.meeting_ended(MEETING, 7320)

        text = render(builder)

        rows = table_rows(text, "経過時間")
        assert sum(int(row[6]) for row in rows) == 0
        assert "10 秒を超えた字幕 0 件" in section_of(text, "字幕の遅れ")

    def test_should_use_the_one_default_gap_limit_everywhere(self):
        """
        【テスト対象】render_report と build_meeting_report の、字幕の間隔の基準の既定
        【テスト内容】2 つの関数の、引数の既定値を、定数 DEFAULT_GAP_SECONDS と比べる
        【期待結果】どちらも同じ（180.0 を、あちこちに直書きしない）
        """
        from measure_report.constants import DEFAULT_GAP_SECONDS

        assert report.render_report.__kwdefaults__["gap_limit_s"] == DEFAULT_GAP_SECONDS
        assert report.build_meeting_report.__kwdefaults__["gap_limit_s"] == DEFAULT_GAP_SECONDS


class TestCommand:
    """集計コマンドの入口。"""

    def test_should_write_the_report_to_a_file(self, tmp_path, capsys):
        """
        【テスト対象】summarize_processing_log.main（--output）
        【テスト内容】ログのファイルを渡し、--output で報告書の出力先を指定して実行する
        【期待結果】終了コード 0。標準出力には何も出さず、指定したファイルに UTF-8 の報告書が
                    書かれること
        """
        import summarize_processing_log as command

        log = tmp_path / "app.log"
        log.write_text("\n".join(good_meeting().lines()) + "\n", encoding="utf-8")
        out = tmp_path / "report.md"

        code = command.main([str(log), "-o", str(out)])

        assert code == 0
        assert capsys.readouterr().out == ""
        assert out.read_text(encoding="utf-8").startswith("# 実際に使う状態での性能の測定結果")

    def test_should_use_the_options_for_the_limit_the_cutoff_and_the_gap(self, tmp_path, capsys):
        """
        【テスト対象】summarize_processing_log.main（--limit-seconds・--cutoff-minutes・--gap-seconds）
        【テスト内容】遅れ 4 秒の字幕の会議を、目標 3 秒で判定する。質問が 20 分前に押された会議を、
                    基準時刻 30 分で判定する
        【期待結果】目標 3 秒では、字幕の遅れが「目標に届かない」。基準時刻 30 分では、20 分前に
                    受け付けた質問の区間が「会議の終了で打ち切り」になること
        """
        import summarize_processing_log as command

        builder = LogBuilder()
        builder.meeting_started(MEETING, 0)
        builder.steady_subtitles(MEETING, start=20, stop=6000, every=5, delay=4.0)
        builder.job("questions", MEETING, "q1", accepted=6000, started=6010, finished=6100)
        builder.steady_subtitles(MEETING, start=6000, stop=7190, every=10, delay=30.0)
        builder.meeting_ended(MEETING, END)
        log = tmp_path / "app.log"
        log.write_text("\n".join(builder.lines()) + "\n", encoding="utf-8")

        command.main([str(log), "--limit-seconds", "3"])
        strict = capsys.readouterr().out
        command.main([str(log), "--cutoff-minutes", "30", "--gap-seconds", "9999"])
        wide = capsys.readouterr().out

        assert {row[0]: row for row in table_rows(strict, "項目")}["字幕の遅れ"][3] == (
            "**目標に届かない**"
        )
        assert "会議の終了で打ち切り" in section_of(wide, "除く区間ごとの")
        assert "9999 秒（仮置き）" in wide

    def test_should_return_one_and_say_so_when_no_meeting_is_found(self, tmp_path, capsys):
        """
        【テスト対象】summarize_processing_log.main（会議の記録が無いログ）
        【テスト内容】JSON でない行だけのログを渡す
        【期待結果】終了コード 1。標準エラー出力と報告書の結論に、会議の記録が見つからなかったことが
                    書かれること
        """
        import summarize_processing_log as command

        log = tmp_path / "app.log"
        log.write_text("INFO: a\n{壊れた\n", encoding="utf-8")

        code = command.main([str(log)])

        captured = capsys.readouterr()
        assert code == 1
        assert "会議の記録が見つかりませんでした" in captured.err
        assert "会議の記録が見つかりませんでした" in captured.out


class TestNoMeetingContent:
    """会議の内容が出ないこと。"""

    @pytest.mark.parametrize("word", ["original_text", "translated_text", "title", "summary_text"])
    def test_should_not_carry_content_field_names_or_values(self, word):
        """
        【テスト対象】render_report（会議の内容）
        【テスト内容】会議の内容を入れた項目（字幕の原文・訳・タイトル・要約）が、処理ログの行に
                    紛れ込んだログから、報告書を作る
        【期待結果】報告書に、その項目の値（合言葉）が出ないこと
                    （集計コマンドは、決めた項目の値しか読まない）
        """
        secret = "ひみつの合言葉"
        builder = good_meeting()
        builder.processing("subtitle_sent", 3000, MEETING, duration_ms=3000, **{word: secret})

        assert secret not in render(builder)
