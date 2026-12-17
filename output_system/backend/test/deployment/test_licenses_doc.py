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
# uv.lock にあるが、Linux のイメージには入らない部品。どれも、uv.lock のマーカーで外れる。
# 増えたら、このテストが失敗する。理由を確かめて足す（マーカーなしで届く部品が抜けたまま通さない）。
#   colorama: Windows 用（click・tqdm の依存。sys_platform == 'win32'）
#   httpx2-jsfetch: ブラウザー内の Python 用の部品（httpx2 の依存）
#   torch 2.14.1: macOS 用の版（sys_platform == 'darwin'）。Linux は 2.14.1+cpu
EXPECTED_NOT_INSTALLED = {
    ("colorama", "0.4.6"),
    ("httpx2-jsfetch", "1.0"),
    ("torch", "2.14.1"),
}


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


def test_should_keep_the_packages_missing_from_the_image_to_the_known_set(components: str):
    """
    【テスト対象】docs/licenses-components.md の「このイメージに入らない部品」の表
    【期待結果】表の (名前, 版) が、理由を確かめて固定した集合（EXPECTED_NOT_INSTALLED）と同じ。
        部品が増えたら失敗する（依存を足したら、イメージに入らない部品が増えていないか確かめる。
        入るはずの部品が抜けたまま、一覧が通ることを防ぐ）。各行に、外れる理由のマーカーがある
    """
    rows = [
        row
        for row in table_rows(components, "## このイメージに入らない部品")
        if row[0] != "（なし）"
    ]

    assert {(tool.canonical_name(r[0]), r[1]) for r in rows} == EXPECTED_NOT_INSTALLED
    for row in rows:
        assert "sys_platform" in row[3] or "platform" in row[3], row


def test_should_find_no_package_missing_without_a_reason_in_the_dev_environment():
    """
    【テスト対象】開発環境（uv sync）に入っている部品と、uv.lock の出荷する依存グループ
    【期待結果】マーカーなしで届くのに入っていない部品が無く、マーカーで外れている部品は、固定した
        集合（EXPECTED_NOT_INSTALLED）と同じ。`collect-licenses.sh` が、イメージに対して行う検査と
        同じ規則（missing_packages）を、開発環境で確かめる
    """
    site = Path(sysconfig.get_paths()["purelib"])
    closure = tool.lock_closure(UV_LOCK, SHIPPED_GROUPS)

    expected, unexpected = tool.missing_packages(closure, tool.collect_python(site, "dev"))

    assert [(p["name"], p["version"]) for p in unexpected] == []
    assert {
        (tool.canonical_name(p["name"]), p["version"]) for p in expected
    } == EXPECTED_NOT_INSTALLED


def test_should_judge_every_shipped_python_package_in_the_dev_environment():
    """
    【テスト対象】開発環境に入っている、出荷する依存グループの Python の部品と、画面の本番の依存
    【期待結果】find_problems をかけて、「非商用に限る」「未確認」が 1 件も出ない。
        一覧のファイル（docs）を読まず、部品のメタデータから直接判定するため、一覧を作り直す前でも、
        新しい部品の判定できないライセンスを見つけられる
    """
    site = Path(sysconfig.get_paths()["purelib"])
    shipped = {tool.canonical_name(p["name"]) for p in tool.lock_closure(UV_LOCK, SHIPPED_GROUPS)}
    python = [
        p for p in tool.collect_python(site, "dev") if tool.canonical_name(p["name"]) in shipped
    ]

    problems = tool.find_problems(
        {"python": python, "npm": tool.collect_npm(PACKAGE_LOCK), "os": []}
    )

    assert len(python) >= 30
    assert problems == [], problems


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
    assert (
        "- 要確認の部品（本文に非商用に類する語があり、行を読んだ記録が無いもの）: 0 件"
        in components
    )
    # 「非商用に限るか」の列の位置（0 始まり）。表の列の並びは、一覧を作る道具が決める。
    for heading, column in (
        ("## Python（イメージの 2 つの環境）", 5),
        ("## 画面（npm の本番の依存）", 4),
        ("### Ubuntu 24.04 の部品の一覧", 5),
    ):
        verdicts = {row[column] for row in table_rows(components, heading)}
        assert verdicts == {"いいえ"}, (heading, verdicts)


def test_should_quote_the_basis_counts_of_the_full_list_in_licenses_md(
    components: str, licenses: str
):
    """
    【テスト対象】docs/licenses.md の結論と「部品のライセンス」の件数
    【期待結果】全件の一覧の見出しにある、判定の根拠ごとの件数（名前で判定・main を根拠・判定して
        いない共有ライブラリ）が、licenses.md に同じ文で引用されている。Ubuntu の内訳の数も合う
        （一覧を作り直したのに、結論の件数が古いまま残らない。1 つの数字にまとめない）
    """
    prefixes = (
        "- 名前で判定した部品:",
        "- 配布の区分 main を根拠にした部品:",
        "- 判定していないもの（同梱された共有ライブラリ）:",
    )
    lines = [line[2:] for line in components.splitlines() if line.startswith(prefixes)]

    assert len(lines) == 3, lines
    for line in lines:
        assert line in licenses, f"licenses.md の件数が、一覧と違います: {line}"
    by_name = int(re.search(r"Ubuntu (\d+)", lines[0]).group(1))
    by_main = int(re.search(r"Ubuntu (\d+)", lines[1]).group(1))
    assert f"名前で判定: {by_name}。配布の区分 main を根拠: {by_main}。" in licenses
    assert by_name + by_main == 108


def test_should_record_the_reading_of_every_noncommercial_phrase_in_os_copyrights(
    components: str, licenses: str
):
    """
    【テスト対象】licenses-components.md の「非商用に類する語がある部品」の表と、licenses.md、
        道具の読んだ行の記録（REVIEWED_NONCOMMERCIAL_LINES）
    【期待結果】語を含む部品の集合が、道具に記録した（読んだ）部品の集合と同じ。どの部品も、
        licenses.md の「部品のライセンス」の節に、名前と読んだ結果がある
        （新しい部品が語を含んだとき、読まずに通さない。記録が古くなったときも見つける）
    """
    flagged = {
        row[0]
        for row in table_rows(components, "### copyright に「非商用」に類する語がある部品")
        if row[0] != "（なし）"
    }
    reviewed = {name for name, _ in tool.REVIEWED_NONCOMMERCIAL_LINES}
    section = section_of(licenses, "## 部品のライセンス")

    assert flagged == reviewed
    for name in flagged:
        assert f"`{name}`" in section, (
            f"{name} の copyright の読み方が、licenses.md の該当の節にありません"
        )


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


def test_should_have_a_result_row_for_every_confirmation_item(licenses: str):
    """
    【テスト対象】docs/licenses.md「利用者に確認してほしいこと」と「確認の結果」の表
    【期待結果】確認事項の番号（「**1. 」など）と、確認の結果の表の番号が、1 から順に同じ。
        Intel oneMKL と CUDA の実行時ライブラリの確認事項（6・7）を含む
        （確認事項を足したのに、結果を書く欄が無い状態を見つける）
    """
    asked = re.findall(
        r"^\*\*(\d+)\. ", section_of(licenses, "## 利用者に確認してほしいこと"), re.MULTILINE
    )
    rows = [row[0] for row in table_rows(licenses, "## 確認の結果") if row[0].isdigit()]

    assert asked == rows == [str(n) for n in range(1, len(asked) + 1)]
    assert len(asked) >= 7


def test_should_state_the_terms_inside_compiled_packages_with_their_sources(licenses: str):
    """
    【テスト対象】docs/licenses.md「注意の要る部品」と NOTICE
    【期待結果】道具の一覧に出ない、部品の中に取り込まれたものの条件が、出典の URL つきで
        書かれている。
        - ctranslate2 と torch の中の Intel oneMKL（Intel Simplified Software License）
        - ctranslate2 の中の NVIDIA の CUDA の実行時ライブラリ（CUDA の利用許諾）
        - av の FFmpeg の「LGPL version 3 or later」の表示を生んだ pyav-ffmpeg のパッチ
    """
    notice = NOTICE.read_text(encoding="utf-8")
    section = section_of(licenses, "## 注意の要る部品")

    assert "Intel Simplified Software License" in section
    assert "Intel Simplified Software License" in notice
    for url in (
        "https://www.intel.com/content/dam/develop/external/us/en/documents/pdf/"
        "intel-simplified-software-license.pdf",
        "https://docs.nvidia.com/cuda/eula/index.html",
        "https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-4/patches/ffmpeg.patch",
    ):
        assert url in section, url
        assert url in notice, url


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


def test_should_pin_the_source_of_every_model_license_text_to_a_commit():
    """
    【テスト対象】licenses/models/SOURCES.txt と、同じフォルダーのライセンス文
    【期待結果】3 つのライセンス文の取得元は、どれもコミット（40 桁）で固定した URL。
        どのライセンス文も、SOURCES.txt に書いた SHA-256 と一致する
        （supplement/ の SOURCE.txt と同じ形。
        書き換えていない原文であること）
    """
    import hashlib

    folder = OUTPUT_SYSTEM / "licenses" / "models"
    sources = (folder / "SOURCES.txt").read_text(encoding="utf-8")

    urls = re.findall(r"取得元: (https://\S+)", sources)
    assert len(urls) == 3
    for url in urls:
        # ブランチ名（main・master）ではなく、コミット（40 桁）が、URL の中に入っている。
        assert re.search(r"/[0-9a-f]{40}/LICENSE$", url), url
    hashes = re.findall(r"SHA-256（([^）]+)）: ([0-9a-f]{64})", sources)
    assert {name for name, _ in hashes} == {p.name for p in folder.glob("*-LICENSE.txt")}, (
        "SOURCES.txt に無いライセンス文があります"
    )
    for name, digest in hashes:
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest, name


def test_should_not_connect_the_named_volumes_in_collect_licenses_script():
    """
    【テスト対象】scripts/collect-licenses.sh の `docker compose run`
    【期待結果】docker-compose.yml の名前付きボリューム（記録・モデル）の置き場ごとに、
        中身が空の匿名ボリュームを重ねる引数（-v <置き場>）がある。この道具は、部品のメタデータを
        読むだけで、本物の記録とモデルをつながない。
        uv.lock との照合（--uv-lock）も、check に渡している
    """
    compose = (OUTPUT_SYSTEM / "docker-compose.yml").read_text(encoding="utf-8")
    script = (OUTPUT_SYSTEM / "scripts" / "collect-licenses.sh").read_text(encoding="utf-8")
    targets = re.findall(r"^\s+- mmd-[a-z]+:(/\S+)$", compose, flags=re.MULTILINE)

    assert len(targets) == 2, targets
    for target in targets:
        assert f"-v {target} " in script or f"-v {target}\n" in script, target
    assert '--uv-lock "${root}/backend/uv.lock"' in script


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
