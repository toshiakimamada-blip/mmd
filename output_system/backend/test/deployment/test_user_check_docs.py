"""利用者が実機で確かめる手順書（docs/check-*.md）と、測る手順書（docs/measure-*.md）のテスト。

確かめること
- 手順書が、コマンドの入力・コードのブロック・コンテナを操作させる語を持たず、画面の操作だけで
  書かれている（利用者はコマンドもコンテナの操作もしない）。
- 手順書の「」は、このアプリの画面の文言だけに使う。frontend/src の文字列リテラル全体、または
  JSX の文字全体との完全一致で照合する。文の一部としてしか画面に無い語は、「」で書けない
  （画面の文言をそのまま書くか、書き方を変える）。
  - 限界: 同じ文字列が画面のどこかにあれば通る。どの画面のどのボタンかまでは、見ない。
  - Edge・Windows・Docker Desktop の画面の語は、アプリの外にあり、確かめられない。『』で囲み、
    アプリの画面の文言と一致していないことだけを調べる。
- 画面のボタン名・項目名を変えた展開コピー（frontend/src の複製）で、手順書の照合が失敗する。
- 手順書ごとに決めた節があり、結果は利用者がチャットで伝え、開発を担う AI が check-results.md に
  記録する形になっている（手順書に、書き込む表を持たない）。
- 手順書に、内部の識別子（ID・Issue 番号・設計書の番号）が無い。
- 相対リンクの行き先が存在し、入口（docs/README.md）から手順書へたどれる。
  docs/check-*.md は、すべてここに登録されている。

手順書は、利用者が自分で読む。AI が確かめるのは、形と、画面の文言との一致までで、
Windows の Edge・Teams・PC の再起動での動きは、利用者が確かめる。
"""

import re
import shutil
import sys
from pathlib import Path

import pytest

OUTPUT_SYSTEM = Path(__file__).resolve().parents[3]
DOCS_DIR = OUTPUT_SYSTEM / "docs"
FRONTEND_SRC = OUTPUT_SYSTEM / "frontend" / "src"
DOCS_README = DOCS_DIR / "README.md"
RESULTS_DOC = DOCS_DIR / "check-results.md"

# 手順書ごとの、決まりごと。
#   headings: 手順書にあるべき見出し（「## 名前」の名前）
CHECK_DOCS: dict[str, dict] = {
    "check-real-audio.md": {
        "headings": ["確かめる項目", "結果の伝え方", "できなかったときの対処"],
    },
    "check-usability.md": {
        "headings": ["課題", "観察する項目", "合否の基準", "結果の伝え方"],
    },
    "check-autostart.md": {
        "headings": ["確かめる手順", "確かめる項目", "結果の伝え方", "立ち上がらないとき"],
    },
}

# 測る手順書（docs/measure-*.md）。check-*.md と同じ検査（画面の操作だけで書かれている・「」が画面の
# 文言と一致する、など）を受ける。
MEASURE_DOCS: dict[str, dict] = {
    "measure-real-use.md": {
        "headings": [
            "結論と、かかる時間",
            "測る目標",
            "手順",
            "質問を押す時機",
            "結果の伝え方",
            "うまくいかないとき",
            "開発を担う AI へ",
        ],
    },
}

# 利用者が読む手順書のすべて。形の検査は、この全部に行う。
USER_DOCS: dict[str, dict] = {**CHECK_DOCS, **MEASURE_DOCS}

# 画面のボタン名・項目名を変えた展開コピーで、照合が失敗することを確かめる 4 つ（変更前, 変更後）。
RENAMED_LABELS = {
    "会議を終了する": "会議を閉じる",
    "準備完了": "準備できました",
    "取り出す": "ダウンロード",
    "新しい会議を始める": "会議を作る",
}

# 手順書に書いてはいけないもの。画面の操作だけで済む手順書に、コマンドの入力を持ち込まない。
# Docker Desktop・WSL などの製品の名前は、書いてよい。禁じるのは、コマンドの形（小文字の docker と
# 副コマンド、curl など）と、コマンドを入力する画面の名前。大文字と小文字は区別する。
# コードのブロックも禁じる（コマンドを書き写させる形になる）。ただし、図（mermaid のブロック）は
# コマンドではないため、書いてよい。
FORBIDDEN_PATTERNS = {
    r"`docker\b": "コードの書き方の docker（コマンド）",
    r"\bdocker\s+(run|exec|compose|ps|stop|start|restart|logs|inspect|cp|build|up|down)\b": (
        "Docker のコマンド（コンテナの操作）"
    ),
    r"\bcurl\b": "curl コマンド",
    r"\bsudo\b": "管理者権限でのコマンド",
    r"\bwsl\s+-": "wsl のコマンド",
    r"コマンドプロンプト": "コマンドを入力する画面",
    r"ターミナル": "コマンドを入力する画面",
    r"PowerShell": "コマンドを入力する画面",
    # コンテナの開始・停止などは、開発を担う AI が行う。利用者に、コンテナを操作させない。
    # 利用者は、止まっているコンテナがあるかを見て、伝えるだけにする。
    r"開始のボタン": "コンテナを開始させる操作",
    r"三角形": "コンテナを開始させる操作（開始ボタンの形）",
    r"コンテナ(を|の)(開始|起動|再起動|停止|止め|削除|作り直)": "コンテナを操作させる語",
    r"(Start|Stop|Restart)\s*のボタン": "コンテナを操作させるボタン",
}

# 利用者向けの文書に、あってはいけない内部の識別子。内部の番号は、利用者に意味が通じない。
INTERNAL_IDENTIFIERS = {
    r"\bPBI\b": "PBI（開発の管理の単位）",
    r"確認事項": "設計書の確認事項の番号",
    r"\bADR\b": "設計判断の記録",
    r"\bTask\b": "Task（開発の作業の単位）",
    r"\bEpic\b": "Epic（開発の管理の単位）",
    r"#\d": "Issue・PR の番号",
    r"\bF-\d+": "機能設計書の機能番号",
    r"\bS-0\d": "画面設計書の画面番号",
}

# 文字列リテラル（' " `）。コメントを除いたソースに当てる。
STRING_LITERAL = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*)`")
# JSX の文字（> と < の間に、角かっこと波かっこが無い部分）。
JSX_TEXT = re.compile(r">([^<>{}]+)<")
# 手順書の「」（アプリの画面の文言）と、『』（アプリの外の画面の語）。
APP_LABEL = re.compile(r"「([^」\n]+)」")
EXTERNAL_LABEL = re.compile(r"『([^』\n]+)』")


def strip_comments(source: str) -> str:
    """TypeScript のソースから、ブロックコメントと、行の先頭の // のコメントを除く。

    コメントの中にだけある語を、画面の文言と取り違えないため。行の途中の // は除かない。
    """
    without_blocks = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return "\n".join(
        line for line in without_blocks.splitlines() if not line.lstrip().startswith("//")
    )


def _normalize(text: str) -> str:
    """エスケープを戻し、空白の連なりを 1 つにして、前後の空白を除く。"""
    unescaped = re.sub(r"\\(['\"`\\])", r"\1", text)
    return re.sub(r"\s+", " ", unescaped).strip()


def read_labels(src_dir: Path) -> set[str]:
    """画面のソースにある、文字列リテラル全体と、JSX の文字全体を集める。

    文の一部は含めない。「会議を終了する」を押す、のような文の中の語は、集めた文字列に
    ならない（その文が 1 つの文字列として入る）。
    """
    labels: set[str] = set()
    for path in sorted(src_dir.rglob("*")):
        if path.suffix not in {".ts", ".tsx"}:
            continue
        source = strip_comments(path.read_text(encoding="utf-8"))
        for match in STRING_LITERAL.finditer(source):
            value = next(group for group in match.groups() if group is not None)
            # テンプレートの式（${...}）で区切って、固定の部分を別々に集める
            labels.update(_normalize(piece) for piece in re.split(r"\$\{[^}]*\}", value))
        labels.update(_normalize(match.group(1)) for match in JSX_TEXT.finditer(source))
    labels.discard("")
    return labels


def unknown_app_labels(doc_text: str, app_labels: set[str]) -> list[str]:
    """手順書の「」のうち、画面の文言（完全一致）に無いものを返す。"""
    return sorted({label for label in APP_LABEL.findall(doc_text) if label not in app_labels})


def rename_definition(src_dir: Path, before: str, after: str) -> int:
    """ボタン名・項目名の定義（文字列リテラル全体、または JSX の文字全体）だけを書き換える。

    文の一部は変えない。書き換えたファイルの数を返す。画面の文言を、定義の場所で変えた状態を作る。
    """
    changed = 0
    for path in sorted(src_dir.rglob("*")):
        if path.suffix not in {".ts", ".tsx"}:
            continue
        source = path.read_text(encoding="utf-8")
        renamed = re.sub(
            r"(['\"])" + re.escape(before) + r"\1",
            lambda m: m.group(1) + after + m.group(1),
            source,
        )
        renamed = re.sub(
            r">(\s*)" + re.escape(before) + r"(\s*)<",
            lambda m: ">" + m.group(1) + after + m.group(2) + "<",
            renamed,
        )
        if renamed != source:
            path.write_text(renamed, encoding="utf-8")
            changed += 1
    return changed


def code_blocks_other_than_diagrams(text: str) -> list[str]:
    """``` で囲まれたブロックのうち、図（mermaid）ではないものの、書き出しの行を返す。"""
    opened: str | None = None
    found: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("```"):
            continue
        if opened is None:
            opened = stripped
            if stripped != "```mermaid":
                found.append(stripped)
        else:
            opened = None
    return found


def read_doc(name: str) -> str:
    return (DOCS_DIR / name).read_text(encoding="utf-8")


def headings_of(text: str) -> list[str]:
    """「## 名前」「### 名前」の、名前の一覧。"""
    return [line.lstrip("#").strip() for line in text.splitlines() if re.match(r"#{2,4} ", line)]


def section_of(text: str, heading: str) -> str:
    """見出し（名前の先頭が一致するもの）から、同じ階層以上の次の見出しの手前までを返す。"""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"(#{2,4}) (.*)", line)
        if match and match.group(2).startswith(heading):
            level = len(match.group(1))
            end = len(lines)
            for later in range(index + 1, len(lines)):
                later_match = re.match(r"(#{1,4}) ", lines[later])
                if later_match and len(later_match.group(1)) <= level:
                    end = later
                    break
            return "\n".join(lines[index:end])
    raise AssertionError(f"見出し「{heading}」がありません")


# 開発を担う AI だけが読む小節の見出し。利用者向けの検査（未確認と書いてあるか、など）から除く。
AI_SECTION_HEADING = "開発を担う AI へ"


def users_part(section: str) -> str:
    """節の本文から、開発を担う AI だけが読む小節（見出しが「開発を担う AI へ」）を除く。"""
    lines = section.splitlines()
    kept: list[str] = []
    skipping_level: int | None = None
    for line in lines:
        match = re.match(r"(#{1,4}) (.*)", line)
        if match:
            level = len(match.group(1))
            if skipping_level is not None and level <= skipping_level:
                skipping_level = None
            if match.group(2).startswith(AI_SECTION_HEADING):
                skipping_level = level
                continue
        if skipping_level is None:
            kept.append(line)
    return "\n".join(kept)


def table_headers(text: str) -> list[list[str]]:
    """文章の中の表の、見出し行（区切り行の直前の行）を、セルの並びで返す。"""
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines[1:], start=1):
        if re.match(r"\|[\s:|-]+\|$", line.strip()) and lines[index - 1].startswith("|"):
            found.append([c.strip() for c in lines[index - 1].strip().strip("|").split("|")])
    return found


RESULT_COLUMNS = {"日付", "PC", "結果", "気づいたこと"}


@pytest.fixture(scope="module")
def app_labels() -> set[str]:
    """画面のソース（frontend/src）の、文字列リテラル全体と JSX の文字全体。"""
    return read_labels(FRONTEND_SRC)


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_ask_for_screen_operations_only(name: str):
    """
    【テスト対象】手順書の本文
    【テスト内容】コードのブロック、docker・curl などのコマンド、コマンドを入力する画面の名前、
                  コンテナを操作させる語（開始のボタンなど）を探す
    【期待結果】どれも無い。利用者に、コマンドの入力やコンテナの操作を求めない
    """
    text = read_doc(name)

    assert code_blocks_other_than_diagrams(text) == [], f"{name} に、コードのブロックがあります"
    for pattern, meaning in FORBIDDEN_PATTERNS.items():
        assert re.search(pattern, text) is None, f"{name} に、{meaning}があります（{pattern}）"


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_quote_only_labels_that_match_the_screen_exactly(name: str, app_labels: set[str]):
    """
    【テスト対象】手順書の「」で囲んだ文言
    【テスト内容】それぞれが、frontend/src の文字列リテラル全体、または JSX の文字全体と、完全に
                  一致するかを見る
    【期待結果】一致しない文言が無い。文の一部としてしか画面に無い語、Edge・Windows の語、
                節の番号などを、「」で囲んでいない（それらは、書き方を変えるか、『』で囲む）
    """
    text = read_doc(name)

    unknown = unknown_app_labels(text, app_labels)

    assert APP_LABEL.search(text), f"{name} に、「」で囲んだ画面の文言がありません"
    assert unknown == [], (
        f"{name} の「」に、画面の文言と完全には一致しないものがあります: {unknown}"
    )


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_not_wrap_screen_labels_in_the_outside_brackets(name: str, app_labels: set[str]):
    """
    【テスト対象】手順書の『』で囲んだ語（Edge・Windows・Docker Desktop の画面の語）
    【テスト内容】アプリの画面の文言と一致するものが無いかを見る
    【期待結果】一致するものが無い（一致するなら、アプリの文言のため、「」で書く）
    """
    external = set(EXTERNAL_LABEL.findall(read_doc(name)))

    assert sorted(external & app_labels) == []


@pytest.mark.parametrize(("before", "after"), sorted(RENAMED_LABELS.items()))
def test_should_fail_when_a_button_name_is_changed_in_the_app(before: str, after: str, tmp_path):
    """
    【テスト対象】手順書の「」と画面の文言の照合
    【テスト内容】frontend/src を複製し、ボタン名・項目名の定義だけを変えて（会議を終了する→
                  会議を閉じる、準備完了→準備できました、取り出す→ダウンロード、
                  新しい会議を始める→会議を作る）、手順書を照合し直す
    【期待結果】変える前は一致している。変えたあとは、その文言を「」で書いた手順書が不一致になる
                （文の一部に同じ語が残っていても、見逃さない）
    """
    copy = tmp_path / "src"
    shutil.copytree(FRONTEND_SRC, copy)
    quoting = [name for name in USER_DOCS if before in APP_LABEL.findall(read_doc(name))]

    assert before in read_labels(FRONTEND_SRC), f"変える前の画面に「{before}」がありません"
    assert quoting, f"「{before}」を書いた手順書がありません（このテストの前提が崩れています）"
    assert rename_definition(copy, before, after) >= 1
    renamed_labels = read_labels(copy)

    assert before not in renamed_labels
    for name in quoting:
        assert before in unknown_app_labels(read_doc(name), renamed_labels), name


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_not_carry_internal_identifiers(name: str):
    """
    【テスト対象】手順書と、結果の記録の雛形（check-results.md）の本文
    【テスト内容】PBI・確認事項・Issue 番号などの、内部の識別子を探す
    【期待結果】無い。利用者に、意味が通じない番号を見せない
    """
    for target in (name, RESULTS_DOC.name):
        text = read_doc(target)
        for pattern, meaning in INTERNAL_IDENTIFIERS.items():
            assert re.search(pattern, text) is None, f"{target} に、{meaning}があります"


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_explain_the_word_container_when_it_first_appears(name: str):
    """
    【テスト対象】手順書の「コンテナ」という語
    【テスト内容】最初に出る「コンテナ」の直後に、説明の丸かっこがあるかを見る
    【期待結果】コンテナを使う手順書は、初出で説明している（使わない手順書は対象外）
    """
    text = read_doc(name)
    first = text.find("コンテナ")

    if first >= 0:
        assert text[first : first + 5] == "コンテナ（", (
            f"{name} の初出の「コンテナ」に説明がありません"
        )


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_have_the_required_sections(name: str):
    """
    【テスト対象】手順書の見出し
    【テスト内容】手順書ごとに決めた見出しがあるかを見る
    【期待結果】見出しがすべてある
    """
    names = headings_of(read_doc(name))

    for heading in USER_DOCS[name]["headings"]:
        assert any(item.startswith(heading) for item in names), (
            f"{name} に見出し「{heading}」がありません"
        )


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_tell_the_user_to_report_results_in_chat_instead_of_writing_them(name: str):
    """
    【テスト対象】手順書の「結果の伝え方」の節と、手順書の表
    【テスト内容】結果の伝え方に、チャットで伝える例と、記録の雛形へのリンクがあるかを見る。
                  手順書に、日付・PC・結果の列を持つ、書き込むための表が残っていないかを見る
    【期待結果】伝える例（引用）と check-results.md へのリンクがある。書き込む表は無い
                （手順書は読むもので、利用者が書き換えない。記録は AI が別のファイルに書く）
    """
    text = read_doc(name)

    section = section_of(text, "結果の伝え方")
    assert any(line.startswith(">") for line in section.splitlines()), (
        f"{name} に伝える例がありません"
    )
    assert "check-results.md" in section
    assert not any(RESULT_COLUMNS <= set(row) for row in table_headers(text))


def test_should_have_a_result_table_per_manual_in_the_results_file():
    """
    【テスト対象】check-results.md（結果の記録の雛形。開発を担う AI が書く）
    【テスト内容】手順書ごとの節と、日付・PC・結果・気づいたことの列を持つ表があるかを見る
    【期待結果】すべての手順書に、節と表がある
    """
    text = RESULTS_DOC.read_text(encoding="utf-8")

    for name in USER_DOCS:
        headers = table_headers(section_of(text, name))
        assert any(RESULT_COLUMNS <= set(row) for row in headers), (
            f"check-results.md の「{name}」の節に、"
            "日付・PC・結果・気づいたことの列を持つ表がありません"
        )


@pytest.mark.parametrize("name", sorted(USER_DOCS))
def test_should_link_only_to_files_that_exist(name: str):
    """
    【テスト対象】手順書の中の相対リンク
    【テスト内容】リンクの行き先のファイルが、手順書と同じ場所から見て存在するかを見る
    【期待結果】存在しない行き先が無い（ほかの文書の名前を変えたとき、リンク切れに気づく）
    """
    text = read_doc(name)
    targets = re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text)

    missing = [t for t in targets if not t.startswith("http") and not (DOCS_DIR / t).exists()]

    assert missing == [], f"{name} のリンク先がありません: {missing}"


def test_should_register_every_check_doc_in_this_test():
    """
    【テスト対象】docs/check-*.md と、このテストの CHECK_DOCS
    【テスト内容】docs の check-*.md の一覧（結果の雛形を除く）と、CHECK_DOCS を突き合わせる
    【期待結果】一致する。手順書を足したのに、このテストへ登録しないと、失敗する
                （登録していない手順書は、どの検査も受けないため）
    """
    on_disk = {path.name for path in DOCS_DIR.glob("check-*.md")} - {RESULTS_DOC.name}

    assert on_disk == set(CHECK_DOCS)


def test_should_register_every_measure_doc_in_this_test():
    """
    【テスト対象】docs/measure-*.md と、このテストの MEASURE_DOCS
    【テスト内容】docs の measure-*.md の一覧と、MEASURE_DOCS を突き合わせる
    【期待結果】一致する。測る手順書を足したのに、このテストへ登録しないと、失敗する
                （登録していない手順書は、どの検査も受けないため）
    """
    on_disk = {path.name for path in DOCS_DIR.glob("measure-*.md")}

    assert on_disk == set(MEASURE_DOCS)


def test_should_reach_every_check_doc_from_the_docs_entrance():
    """
    【テスト対象】入口の docs/README.md
    【テスト内容】README のリンクの行き先と、並びを見る
    【期待結果】すべての手順書へのリンクがある。説明書なしの確認（check-usability.md）が、
                実際の音声の確認（check-real-audio.md）より先に並ぶ（先に行うため）
    """
    text = DOCS_README.read_text(encoding="utf-8")
    targets = re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text)

    for name in USER_DOCS:
        assert name in targets, f"docs/README.md から {name} へのリンクがありません"
    assert targets.index("check-usability.md") < targets.index("check-real-audio.md")


def test_should_not_teach_the_operation_in_the_task_card():
    """
    【テスト対象】check-usability.md の「課題」の節（操作する人に渡す課題カード）
    【テスト内容】課題の節に、「」で囲んだ画面の文言（ボタンの名前など）があるかを探す
    【期待結果】無い。課題は、やりたいことだけを書く。ボタンの名前を書くと、説明書になり、
                説明書なしで操作できるかを確かめられなくなる
    """
    card = section_of(read_doc("check-usability.md"), "課題")

    assert APP_LABEL.search(card) is None, "課題の節に、画面の文言があります"


def test_should_decide_pass_or_fail_by_whether_the_user_finished_alone():
    """
    【テスト対象】check-usability.md の「合否の基準」の節
    【テスト内容】合格の条件と、助けとみなすことが書かれているかを見る
    【期待結果】会議の開始から要約の表示までを、自分で最後までできたことを合格とし、助けの意味が
                書かれている。記録の取り出しは、合否に含めない任意の課題と書かれている
                （要件の判定は、会議の開始から要約の表示まで）
    """
    criteria = section_of(read_doc("check-usability.md"), "合否の基準")

    assert "自分で最後まで" in criteria
    assert "助け" in criteria
    assert "会議の開始から要約の表示まで" in criteria
    assert "取り出し" in criteria
    assert "合否に含めません" in criteria


def test_should_say_that_the_docker_setting_is_not_confirmed_on_the_users_pc():
    """
    【テスト対象】check-autostart.md の「立ち上がらないとき」の節の、利用者向けの部分
    【テスト内容】利用者の PC で未確認であることと、開発を担う AI に頼む道が、利用者向けの部分に
                  書かれているかを見る（開発を担う AI へ、の小節は除く）
    【期待結果】未確認の旨と、開発を担う AI に頼む記述がある
                （Docker の自動起動が有効かは、利用者の PC で確かめていないため）
    """
    section = section_of(read_doc("check-autostart.md"), "立ち上がらないとき")
    guide = users_part(section)

    assert "未確認" in guide
    assert "開発を担う AI" in guide


def test_should_leave_out_the_ai_part_when_checking_the_users_part():
    """
    【テスト対象】users_part（節から、開発を担う AI だけが読む小節を除く関数）
    【テスト内容】未確認という語が、開発を担う AI へ、の小節にだけある節を渡す
    【期待結果】除いたあとに、その語が残らない。ほかの小節は残る
                （AI 向けの小節の記述で、利用者向けの部分の検査が通ってしまうことを防ぐ）
    """
    section = (
        "## 立ち上がらないとき\n利用者向けの本文。\n### 手順 1\n手順 1 の本文。\n"
        "### 開発を担う AI へ\n未確認です。\n#### 細かい話\n未確認の細かい話。\n"
        "### 手順 2\n手順 2 の本文。\n"
    )

    guide = users_part(section)

    assert "未確認" not in guide
    assert "手順 1 の本文" in guide
    assert "手順 2 の本文" in guide


def _tools_cutoff_minutes() -> float:
    """集計コマンドの、打ち切りの基準時刻の既定（会議の終了の何分前か）。"""
    tools = str(OUTPUT_SYSTEM / "tools")
    if tools not in sys.path:
        sys.path.append(tools)
    from measure_report.delay_judgement import DEFAULT_CUTOFF_MINUTES

    return DEFAULT_CUTOFF_MINUTES


def test_should_tell_the_last_time_to_press_the_question_button_from_the_tools_cutoff():
    """
    【テスト対象】measure-real-use.md の「質問を押す時機」の節と、集計コマンドの打ち切りの基準時刻
    【テスト内容】手順書が示す、会議中に押してよい最後の時機（会議の開始から ○ 時間 ○ 分）と、
                  「会議の終了の ○ 分前」を取り出し、集計コマンドの既定の値と比べる
    【期待結果】手順書の「○ 分前」が集計コマンドの既定と同じ。最後の時機が、2 時間から基準時刻を
                引いた時刻以前（押した質問が、戻るかを確かめられる）
    """
    section = section_of(read_doc("measure-real-use.md"), "質問を押す時機")
    cutoff = _tools_cutoff_minutes()

    last = re.search(r"開始から\s*(\d+) 時間 (\d+) 分まで", section)
    before = re.search(r"会議の終了の\s*(\d+) 分前", section)

    assert before is not None and last is not None
    assert float(before.group(1)) == cutoff
    last_minutes = int(last.group(1)) * 60 + int(last.group(2))
    assert last_minutes <= 120 - cutoff


def test_should_name_all_four_times_to_press_the_question_button():
    """
    【テスト対象】measure-real-use.md の「質問を押す時機」の表
    【テスト内容】表の行を数え、押す場所を見る
    【期待結果】4 回（会議中に 2 回、要約の作成中に 1 回、要約ができたあとに 1 回）が書かれ、
                会議中の 2 回は「会議中」の画面、あとの 2 回は「会議の記録」の画面にある
    """
    section = section_of(read_doc("measure-real-use.md"), "質問を押す時機")

    rows = [line for line in section.splitlines() if re.match(r"\| \d 回目 \|", line)]

    assert len(rows) == 4
    assert [row.count("「会議中」の画面") for row in rows] == [1, 1, 0, 0]
    assert [row.count("「会議の記録」の画面") for row in rows] == [0, 0, 1, 1]


def test_should_tell_the_ai_to_check_the_question_button_on_the_record_screen():
    """
    【テスト対象】measure-real-use.md の「開発を担う AI へ」の節
    【テスト内容】測定の前に確かめるボタンの場所と、「会議中」の画面の扱いが書かれているかを見る
    【期待結果】「会議の記録」の画面に「質問を作る」があることを確かめる旨と、「会議中」の画面には
                まだボタンが無く、判断が出るまで会議中の質問を飛ばす旨が書かれている。
                どちらの画面にもボタンが無いという古い書き方（暫定版）は残らない
    """
    section = section_of(read_doc("measure-real-use.md"), "開発を担う AI へ")

    assert "「会議の記録」の画面に「質問を作る」があることを確かめます" in section
    assert "「会議中」の画面には、まだ質問を作るボタンがありません" in section
    assert "判断が出るまで、手順 11 は飛ばします" in section
    assert "暫定版" not in section


def test_should_keep_the_ai_part_out_of_the_users_part_of_the_measure_doc():
    """
    【テスト対象】measure-real-use.md の、利用者向けの部分（開発を担う AI へ、の節を除く）
    【テスト内容】利用者向けの部分に、ログ・集計コマンド・出力先の作業フォルダの語があるかを探す
    【期待結果】無い。利用者に、AI の作業の手順を読ませない
                （AI が行うことは、「測定のあとに、AI が行うこと」の節で、結果だけを伝える）
    """
    users = users_part(read_doc("measure-real-use.md"))

    for word in ("集計コマンド", "出力先の作業フォルダ", "ログを取り出し"):
        assert word not in users, word


def test_should_tell_the_user_where_to_make_questions_after_the_meeting():
    """
    【テスト対象】measure-real-use.md の利用者向けの冒頭（結論と、かかる時間）
    【テスト内容】会議のあとの質問を作る場所と、会議中の質問の扱いが、冒頭にあるかを見る
    【期待結果】会議のあとの質問は「会議の記録」の画面の「質問を作る」で作ると書かれ、
                会議中の質問は判断が出るまで行わないと書かれている。ボタンがまだ無いとは書かれない
                （「会議の記録」の画面には、ボタンがあるため）
    """
    section = section_of(read_doc("measure-real-use.md"), "結論と、かかる時間")

    assert "「会議の記録」の画面の「質問を作る」で作ります" in section
    assert "判断が出るまで、行いません" in section
    assert "加わってから使います" not in section


def test_should_keep_the_in_meeting_questions_until_the_decision_is_made():
    """
    【テスト対象】measure-real-use.md の「質問を押す時機」の表と、「手順」の質問の手順
    【テスト内容】会議中の質問（1 回目・2 回目）と、会議のあとの質問（3 回目・4 回目）の、
                  いまの扱いを見る
    【期待結果】会議中の質問は、判断が出るまで行わないと書かれ、会議のあとの質問には、そう書かれない。
                手順にも、会議中の質問は判断が出るまで行わないことと、会議のあとの質問が別に書かれる
                （会議中に質問を作るかは、利用者の判断待ちのため）
    """
    text = read_doc("measure-real-use.md")
    rows = [
        line
        for line in section_of(text, "質問を押す時機").splitlines()
        if re.match(r"\| \d 回目 \|", line)
    ]
    steps = section_of(text, "手順")

    assert len(rows) == 4
    assert all("判断が出るまで行いません" in row for row in rows[:2])
    assert not any("判断が出るまで" in row for row in rows[2:])
    assert "会議中の質問は、判断が出るまで行いません" in steps
    assert "会議のあとの質問" in steps


def test_should_say_that_the_time_until_the_audio_starts_counts_in_the_startup_wait():
    """
    【テスト対象】measure-real-use.md の「手順」（会議開始時の待ち時間）
    【テスト内容】「会議中」の画面に移ってから、音声を流し始めるまでの時間が、開始待ちに入る旨を探す
    【期待結果】書かれている。利用者が、「会議中」の画面に移ったら、すぐに音声を流すため
    """
    steps = section_of(read_doc("measure-real-use.md"), "手順")

    assert "音声を流し始めるまでの時間も、会議開始時の待ち時間に入ります" in steps
