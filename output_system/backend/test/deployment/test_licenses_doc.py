"""ライセンスの一覧（docs/licenses.md・docs/licenses-components.md）と、帰属表示の同梱のテスト。

確かめること
- 全件の一覧が、ロックファイル（uv.lock・package-lock.json）の部品と版に合っている。
- 一覧に、非商用に限るライセンスの部品と、確認できなかった部品が無い。
- 3 つの AI モデルが、models.toml のとおりに、配布元・版・ライセンスつきで載っている。
- 利用者への確認事項と、確認結果を書く欄がある（法的な判断は AI が行わず、利用者の確認を待つため）。
- ライセンス文が要る部品（Python）に、同梱するライセンス文か、補う文がある。
- NOTICE・licenses/・Dockerfile・画面のビルドの設定が、帰属表示をイメージへ同梱する形になっている。

一覧の作り方は docs/licenses.md の「一覧の更新」にある。ネットワークと docker は使わない。
"""

import re
import sysconfig
import tomllib
from pathlib import Path

import pytest
from license_inventory_loader import tool

OUTPUT_SYSTEM = Path(__file__).resolve().parents[3]
COMPONENTS_DOC = OUTPUT_SYSTEM / "docs" / "licenses-components.md"
LICENSES_DOC = OUTPUT_SYSTEM / "docs" / "licenses.md"
NOTICE = OUTPUT_SYSTEM / "NOTICE"
SUPPLEMENT_DIR = OUTPUT_SYSTEM / "licenses" / "supplement"
UV_LOCK = OUTPUT_SYSTEM / "backend" / "uv.lock"
PACKAGE_LOCK = OUTPUT_SYSTEM / "frontend" / "package-lock.json"
MODELS_FILE = OUTPUT_SYSTEM / "config" / "models.toml"
# イメージに入る Python の依存グループ。Dockerfile の uv sync と check-vulnerabilities.sh と同じ。
SHIPPED_GROUPS = ["interpreter", "generation", "conversion"]


@pytest.fixture(scope="module")
def components() -> str:
    return COMPONENTS_DOC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def licenses() -> str:
    return LICENSES_DOC.read_text(encoding="utf-8")


def section_of(text: str, heading_line: str) -> str:
    """見出しの行（「## 名前」など）から、同じ階層以上の次の見出しの手前までを返す。"""
    lines = text.splitlines()
    start = lines.index(heading_line)
    level = len(heading_line) - len(heading_line.lstrip("#"))
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].lstrip("#")
        hashes = len(lines[index]) - len(stripped)
        if 0 < hashes <= level and stripped.startswith(" "):
            end = index
            break
    return "\n".join(lines[start:end])


def table_rows(text: str, heading_line: str) -> list[list[str]]:
    """見出しの節にある表の、データ行（見出し行と区切り行を除く）を、セルの並びで返す。"""
    rows = []
    for line in section_of(text, heading_line).splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if cells[0] in {"名前", "部品"} or set(cells[0]) <= {"-"}:
            continue
        rows.append(cells)
    return rows


def test_should_list_exactly_the_locked_python_packages(components: str):
    """
    【テスト対象】docs/licenses-components.md の Python の表と、「このイメージに入らない部品」の表
    【テスト内容】uv.lock の、イメージに入る依存グループと本体の依存
    【期待結果】2 つの表の (名前, 版) を合わせると、ロックファイルの部品と同じ。足りない部品も、
        余る部品も無い（依存を上げたのに一覧を作り直していない状態を見つける）
    """
    locked = {
        (tool.canonical_name(p["name"]), p["version"])
        for p in tool.lock_closure(UV_LOCK, SHIPPED_GROUPS)
    }
    listed = {
        (tool.canonical_name(row[0]), row[1])
        for heading in ("## Python（イメージの 2 つの環境）", "## このイメージに入らない部品")
        for row in table_rows(components, heading)
        if row[0] != "（なし）"
    }

    assert listed == locked, (
        f"一覧に無い部品: {sorted(locked - listed)}、ロックに無い部品: {sorted(listed - locked)}"
        "（docs/licenses.md の「一覧の更新」で作り直す）"
    )


def test_should_list_exactly_the_production_npm_packages(components: str):
    """
    【テスト対象】docs/licenses-components.md の「画面（npm の本番の依存）」の表
    【期待結果】package-lock.json の本番の依存（開発用でないもの）と、名前と版が同じ
    """
    locked = {(p["name"], p["version"]) for p in tool.collect_npm(PACKAGE_LOCK)}
    listed = {(row[0], row[1]) for row in table_rows(components, "## 画面（npm の本番の依存）")}

    assert listed == locked


def test_should_have_no_noncommercial_or_unconfirmed_license_in_the_full_list(components: str):
    """
    【テスト対象】docs/licenses-components.md
    【期待結果】見出しの件数が 0 件で、どの表の「非商用に限るか」の列にも「はい」「未確認」が無い
        （非商用に限るライセンスの部品を、使っていないこと）
    """
    assert "- 非商用に限るライセンスの部品: 0 件" in components
    assert "- ライセンスを確認できなかった部品: 0 件" in components
    # 「非商用に限るか」の列の位置（0 始まり）。表の列の並びは、一覧を作る道具が決める。
    for heading, column in (
        ("## Python（イメージの 2 つの環境）", 5),
        ("## 画面（npm の本番の依存）", 4),
        ("### Ubuntu 24.04 の部品の一覧", 5),
    ):
        verdicts = {row[column] for row in table_rows(components, heading)}
        assert verdicts == {"いいえ"}, (heading, verdicts)


def test_should_record_the_reading_of_every_noncommercial_phrase_in_os_copyrights(
    components: str, licenses: str
):
    """
    【テスト対象】licenses-components.md の「非商用に類する語がある部品」の表と、licenses.md
    【期待結果】語を含む部品は、licenses.md に名前があり、読んで確かめた結果が書かれている
        （新しい部品が語を含んだとき、読まずに通さない）
    """
    flagged = {
        row[0]
        for row in table_rows(components, "### copyright に「非商用」に類する語がある部品")
        if row[0] != "（なし）"
    }

    for name in flagged:
        assert f"`{name}`" in licenses, f"{name} の copyright の読み方が licenses.md にありません"


def test_should_list_every_model_in_models_toml_with_source_revision_and_license(licenses: str):
    """
    【テスト対象】docs/licenses.md の AI モデルの表
    【期待結果】config/models.toml の 3 つのモデルごとに、名前・配布元の URL・版（コミット）・
        ライセンス名が載っている（定義を変えたのに、一覧を直していない状態を見つける）
    """
    models = tomllib.loads(MODELS_FILE.read_text(encoding="utf-8"))["models"]

    assert len(models) == 3
    for model in models:
        for key in ("name", "repository_url", "revision", "license"):
            assert model[key] in licenses, f"{model['name']} の {key} が licenses.md にありません"


def test_should_cite_the_distribution_page_for_each_model_license(licenses: str):
    """
    【テスト対象】docs/licenses.md の AI モデルのライセンスの根拠
    【期待結果】FuguMT の「研究用を目的に公開」の記載（原文）と、その出典の URL がある。
        CC BY-SA 4.0 の条文（Share の定義・3 条 a 項・3 条 b 項）への URL もある
    """
    assert "本モデルは研究用を目的に公開しています。" in licenses
    assert "https://github.com/s-taka/fugumt" in licenses
    assert "https://creativecommons.org/licenses/by-sa/4.0/legalcode.en" in licenses


def test_should_ask_the_user_to_confirm_and_leave_result_fields_blank(licenses: str):
    """
    【テスト対象】docs/licenses.md「利用者に確認してほしいこと」
    【期待結果】確認事項があり、確認結果を書く欄が「（未記入）」で用意されている。
        AI が法的な判断をしていないことが、書かれている
    """
    assert "## 利用者に確認してほしいこと" in licenses
    assert "## 確認の結果" in licenses
    result = licenses.split("## 確認の結果", 1)[1]
    assert result.count("（未記入）") >= 3
    assert "AI は、法的な判断をしていません" in licenses


def test_should_keep_every_relative_link_in_the_license_docs_valid(licenses: str, components: str):
    """
    【テスト対象】docs/licenses.md・docs/licenses-components.md の、同じリポジトリ内へのリンク
    【期待結果】リンク先のファイルがある
    """
    for text in (licenses, components):
        for target in re.findall(r"\]\(((?!https?://|#)[^)#]+)", text):
            assert (OUTPUT_SYSTEM / "docs" / target).resolve().exists(), target


def test_should_have_license_text_or_supplement_for_every_installed_package():
    """
    【テスト対象】開発環境（uv sync）に入っている、出荷する依存グループの Python の部品
    【期待結果】どの部品も、自分のライセンス文を持つか、licenses/supplement/ に補う文がある。
        依存を足したときに、ライセンス文の無い部品を出荷しない（Dockerfile の --strict と同じ条件）
    """
    site = Path(sysconfig.get_paths()["purelib"])
    shipped = {tool.canonical_name(p["name"]) for p in tool.lock_closure(UV_LOCK, SHIPPED_GROUPS)}
    packages = [
        p for p in tool.collect_python(site, "dev") if tool.canonical_name(p["name"]) in shipped
    ]

    assert len(packages) >= 30, (
        "出荷する部品が開発環境に入っていません（uv sync を実行してください）"
    )
    lacking = [
        p["name"]
        for p in packages
        if not p["license_files"] and not (SUPPLEMENT_DIR / tool.canonical_name(p["name"])).is_dir()
    ]
    assert lacking == [], f"ライセンス文も補う文も無い部品: {lacking}"


def test_should_record_the_source_of_every_supplement_text():
    """
    【テスト対象】licenses/supplement/<部品の名前>/
    【期待結果】どの補う文にも、出どころ（取得元の URL・取得日・SHA-256）を書いた SOURCE.txt がある
        補う文は、配布元から取得した原文で、書き換えていない（SHA-256 が合う）
    """
    import hashlib

    folders = [p for p in SUPPLEMENT_DIR.iterdir() if p.is_dir()]
    assert len(folders) >= 5
    for folder in folders:
        source = (folder / "SOURCE.txt").read_text(encoding="utf-8")
        assert "取得元: https://" in source and "取得日: " in source, folder.name
        hashes = re.findall(r"SHA-256（([^）]+)）: ([0-9a-f]{64})", source)
        assert hashes, folder.name
        for filename, digest in hashes:
            actual = hashlib.sha256((folder / filename).read_bytes()).hexdigest()
            assert actual == digest, f"{folder.name}/{filename} が、取得したときの内容と違います"


def test_should_state_attribution_for_each_model_in_notice():
    """
    【テスト対象】NOTICE
    【期待結果】3 つのモデルごとに、配布元の URL・版・ライセンスの名前が書かれている。
        FuguMT の作者の出典の依頼（Blog の URL）と、変更した事実（CTranslate2 への変換）がある
    """
    text = NOTICE.read_text(encoding="utf-8")
    models = tomllib.loads(MODELS_FILE.read_text(encoding="utf-8"))["models"]

    for model in models:
        assert model["repository_url"] in text, model["name"]
        assert model["revision"] in text, model["name"]
    assert "CC BY-SA 4.0" in text and "Apache License 2.0" in text and "MIT License" in text
    assert "https://staka.jp/wordpress/" in text
    assert "CTranslate2 の形式へ" in text
    assert "Copyright (c) 2022 OpenAI" in text
    assert "Copyright (c) 2020-present Silero Team" in text


def test_should_ship_notice_and_license_texts_in_the_image():
    """
    【テスト対象】Dockerfile と frontend/vite.config.ts
    【期待結果】イメージが、NOTICE・モデルのライセンス文・Python の部品のライセンス文・画面の部品の
        ライセンス文を、アプリサーバーが配る場所（/app/static/licenses）に同梱する。
        Python の部品のライセンス文が無ければ、ビルドを失敗させる（--strict）
    """
    dockerfile = (OUTPUT_SYSTEM / "Dockerfile").read_text(encoding="utf-8")
    vite = (OUTPUT_SYSTEM / "frontend" / "vite.config.ts").read_text(encoding="utf-8")

    assert "license_inventory.py bundle --strict" in dockerfile.replace("\\\n", " ").replace(
        "  ", " "
    )
    assert "COPY NOTICE /app/static/licenses/NOTICE.txt" in dockerfile
    assert "COPY licenses/README.txt /app/static/licenses/README.txt" in dockerfile
    assert "COPY licenses/models /app/static/licenses/models" in dockerfile
    assert "COPY --from=backend-build /licenses/python /app/static/licenses/python" in dockerfile
    assert "license: { fileName: 'licenses/frontend.txt' }" in vite
