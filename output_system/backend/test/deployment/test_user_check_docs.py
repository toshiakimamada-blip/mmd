"""利用者が実機で確かめる手順書（docs/check-*.md）のテスト。

確かめること
- 手順書が、コマンドの入力やコンテナの操作を求めず、画面の操作だけで書かれている
  （PBI 8.2 の受入条件。利用者はコマンドを使わない）。
- 手順書の中の「」で囲んだ画面の文言が、実際の画面（frontend/src）にある。
  アプリの画面を直したのに、手順書が古い名前のまま残ることを防ぐ。
  Edge・Windows・Docker Desktop の画面の文言は、アプリの外にあるため、手順書ごとの許可リストに
  理由つきで置く。
- 確かめる項目の表（できた／できなかった）と、結果を書く欄（日付・PC・結果・気づいたこと）がある。
- 手順書ごとに決めた節（合否の基準、立ち上がらないときの案内など）がある。
- 手順書の中の相対リンクの行き先が存在し、入口（docs/README.md）から 3 つの手順書へたどれる。

手順書は、利用者が自分で読む。AI が確かめるのは、形と、画面の文言との一致までで、
Windows の Edge・Teams・PC の再起動での動きは、利用者が確かめる。
"""

import re
from pathlib import Path

import pytest

OUTPUT_SYSTEM = Path(__file__).resolve().parents[3]
DOCS_DIR = OUTPUT_SYSTEM / "docs"
FRONTEND_SRC = OUTPUT_SYSTEM / "frontend" / "src"
DOCS_README = DOCS_DIR / "README.md"

# 手順書ごとの、決まりごと。
#   headings: 手順書にあるべき見出し（「## 名前」の名前）
#   external_labels: 「」で囲んで書くが、アプリの画面にはない文言
#                    （ブラウザー・Windows・Docker の画面）。
#                    増やすときは、どの画面の文言かを、右に書く。
CHECK_DOCS: dict[str, dict] = {
    "check-real-audio.md": {
        "headings": ["確かめる項目", "できなかったときの伝え方", "確認の結果の記録"],
        "external_labels": {
            # Edge の画面の文言。版で変わるため、実際の Edge で確かめるまでは、仮の名前
            "共有を停止",  # 共有中の表示にある、共有を止めるボタン
            "設定",  # Edge の右上のメニューの項目
            "Microsoft Edge について",  # Edge の設定の左の一覧の項目（版の確認）
        },
    },
    "check-usability.md": {
        "headings": ["課題", "観察する項目", "合否の基準", "確認の結果の記録"],
        "external_labels": set(),
    },
    "check-autostart.md": {
        "headings": ["確かめる手順", "確かめる項目", "立ち上がらないとき", "確認の結果の記録"],
        "external_labels": {
            # Windows の画面の文言（Windows 10・11 の日本語表示）。利用者の PC では、未確認
            "スタート",
            "電源",
            "再起動",
            "シャットダウン",
            "設定",
            "スタートアップ",
            # Docker Desktop の画面の文言。公式の文書（Settings の General、Containers の
            # 一覧）で確かめた。利用者の PC では、未確認
            "Docker Desktop",
            "Containers",
            "General",
            "Start Docker Desktop when you sign in to your computer",
            # Edge の、ページが開かないときの表示。版で変わる。確かめていないため、
            # 手順書は「のような表示」と書いている
            "このページに到達できません",
            "接続が拒否されました",
        },
    },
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
}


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


def strip_comments(source: str) -> str:
    """TypeScript のソースから、ブロックコメントと、行の先頭の // のコメントを除く。

    コメントの中にだけある語を、画面の文言と取り違えないため。行の途中の // は除かない。
    """
    without_blocks = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return "\n".join(
        line for line in without_blocks.splitlines() if not line.lstrip().startswith("//")
    )


@pytest.fixture(scope="module")
def frontend_text() -> str:
    """画面のソース（frontend/src）の、コメントを除いた全文。画面の文言の置き場。"""
    return "\n".join(
        strip_comments(path.read_text(encoding="utf-8"))
        for path in sorted(FRONTEND_SRC.rglob("*"))
        if path.suffix in {".ts", ".tsx"}
    )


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


def table_headers(text: str) -> list[list[str]]:
    """文章の中の表の、見出し行（区切り行の直前の行）を、セルの並びで返す。"""
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines[1:], start=1):
        if re.match(r"\|[\s:|-]+\|$", line.strip()) and lines[index - 1].startswith("|"):
            found.append([c.strip() for c in lines[index - 1].strip().strip("|").split("|")])
    return found


@pytest.mark.parametrize("name", sorted(CHECK_DOCS))
def test_should_ask_for_screen_operations_only(name: str):
    """
    【テスト対象】手順書の本文
    【テスト内容】コードのブロック、docker・curl などのコマンド、コマンドを入力する画面の名前を探す
    【期待結果】どれも無い。利用者に、コマンドの入力やコンテナの操作を求めない
    """
    text = read_doc(name)

    assert code_blocks_other_than_diagrams(text) == [], f"{name} に、コードのブロックがあります"
    for pattern, meaning in FORBIDDEN_PATTERNS.items():
        assert re.search(pattern, text) is None, f"{name} に、{meaning}があります（{pattern}）"


@pytest.mark.parametrize("name", sorted(CHECK_DOCS))
def test_should_quote_only_labels_that_exist_on_the_screen(name: str, frontend_text: str):
    """
    【テスト対象】手順書の「」で囲んだ文言
    【テスト内容】それぞれが、frontend/src の文言にあるか、許可リスト（アプリの外の画面の文言）に
                  あるかを見る
    【期待結果】どちらにも無い文言が無い。画面の文言を直したときに、手順書の直し忘れで失敗する
    """
    text = read_doc(name)
    quoted = set(re.findall(r"「([^」\n]+)」", text))
    allowed = CHECK_DOCS[name]["external_labels"]

    unknown = sorted(
        label for label in quoted if label not in frontend_text and label not in allowed
    )

    assert quoted, f"{name} に、「」で囲んだ画面の文言がありません"
    assert unknown == [], f"{name} の「」の文言が、画面にも許可リストにもありません: {unknown}"


@pytest.mark.parametrize("name", sorted(CHECK_DOCS))
def test_should_not_keep_unused_external_labels(name: str):
    """
    【テスト対象】手順書ごとの許可リスト
    【テスト内容】許可リストの文言が、手順書の中で、実際に「」で使われているかを見る
    【期待結果】使われていない文言が無い（使わなくなった文言を残すと、リストが膨らんで検査が緩むため）
    """
    text = read_doc(name)
    quoted = set(re.findall(r"「([^」\n]+)」", text))

    unused = sorted(CHECK_DOCS[name]["external_labels"] - quoted)

    assert unused == [], f"{name} で使っていない許可リストの文言があります: {unused}"


@pytest.mark.parametrize("name", sorted(CHECK_DOCS))
def test_should_keep_only_labels_outside_the_app_in_the_allow_list(name: str, frontend_text: str):
    """
    【テスト対象】手順書ごとの許可リスト
    【テスト内容】許可リストの文言が、画面のソースにもあるかを見る
    【期待結果】画面にある文言は、許可リストに無い（あれば、画面と照合する側に任せる。
                リストに残すと、画面の文言を直しても、手順書の直し忘れを見つけられなくなるため）
    """
    labels = CHECK_DOCS[name]["external_labels"]
    in_app = sorted(label for label in labels if label in frontend_text)

    assert in_app == [], f"{name} の許可リストに、画面にある文言があります: {in_app}"


@pytest.mark.parametrize("name", sorted(CHECK_DOCS))
def test_should_have_the_required_sections_and_a_result_record(name: str):
    """
    【テスト対象】手順書の見出しと、結果を書く欄
    【テスト内容】手順書ごとに決めた見出しがあるかと、結果を書く表の見出し行を見る
    【期待結果】見出しがすべてある。結果の表に「日付」「PC」「結果」「気づいたこと」の列がある
    """
    text = read_doc(name)

    names = headings_of(text)
    for heading in CHECK_DOCS[name]["headings"]:
        assert any(item.startswith(heading) for item in names), (
            f"{name} に見出し「{heading}」がありません"
        )

    record = section_of(text, "確認の結果の記録")
    headers = table_headers(record)
    assert any({"日付", "PC", "結果", "気づいたこと"} <= set(row) for row in headers), (
        f"{name} の「確認の結果の記録」に、日付・PC・結果・気づいたことの列を持つ表がありません: "
        f"{headers}"
    )


@pytest.mark.parametrize("name", sorted(CHECK_DOCS))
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


def test_should_reach_every_check_doc_from_the_docs_entrance():
    """
    【テスト対象】入口の docs/README.md
    【テスト内容】README のリンクの行き先を集める
    【期待結果】すべての手順書へのリンクがある（利用者が、README から手順書へたどれる）
    """
    text = DOCS_README.read_text(encoding="utf-8")
    targets = set(re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text))

    for name in CHECK_DOCS:
        assert name in targets, f"docs/README.md から {name} へのリンクがありません"


def test_should_not_teach_the_operation_in_the_task_card():
    """
    【テスト対象】check-usability.md の「課題」の節（操作する人に渡す課題カード）
    【テスト内容】課題の節に、「」で囲んだ画面の文言（ボタンの名前など）があるかを探す
    【期待結果】無い。課題は、やりたいことだけを書く。ボタンの名前を書くと、説明書になり、
                説明書なしで操作できるかを確かめられなくなる
    """
    card = section_of(read_doc("check-usability.md"), "課題")

    assert re.search(r"「[^」\n]+」", card) is None, "課題の節に、画面の文言があります"


def test_should_decide_pass_or_fail_by_whether_the_user_finished_alone():
    """
    【テスト対象】check-usability.md の「合否の基準」の節
    【テスト内容】合格の条件と、助けとみなすことが書かれているかを見る
    【期待結果】利用者が自分で最後までできたことを合格とし、助けの意味が書かれている
    """
    criteria = section_of(read_doc("check-usability.md"), "合否の基準")

    assert "自分で最後まで" in criteria
    assert "助け" in criteria


def test_should_say_that_the_docker_setting_is_not_confirmed_on_the_users_pc():
    """
    【テスト対象】check-autostart.md の「立ち上がらないとき」の節
    【テスト内容】利用者の PC で未確認であることと、開発を担う AI に頼む道が書かれているかを見る
    【期待結果】未確認の旨がある。画面で行える範囲を超えるときは、開発を担う AI に頼む形になっている
                （Docker の自動起動が有効かは、利用者の PC で確かめていないため）
    """
    guide = section_of(read_doc("check-autostart.md"), "立ち上がらないとき")

    assert "未確認" in guide
    assert "開発を担う AI" in guide
