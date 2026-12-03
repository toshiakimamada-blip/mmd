"""ライセンスの一覧を作る道具（output_system/scripts/license_inventory.py）のテスト。

道具は、標準ライブラリだけで動く 1 つのファイルで、アプリのパッケージの外にある。
偽の site-packages・dpkg の状態・ロックファイルを一時フォルダーに作って、集め方と、
「非商用に限るか」の判定と、同梱するライセンス文の集め方と、終了コードを確かめる。
ネットワークと docker は使わない（イメージの中で集める手順は、collect-licenses.sh が行う）。
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

TOOL_PATH = Path(__file__).resolve().parents[3] / "scripts" / "license_inventory.py"


def load_tool():
    """道具のファイルを、モジュールとして読み込む。"""
    spec = importlib.util.spec_from_file_location("license_inventory", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = load_tool()


def make_dist(
    site: Path,
    name: str,
    version: str,
    metadata: list[str],
    files: dict[str, str] | None = None,
) -> None:
    """偽の導入済みの部品（dist-info と、RECORD に載るファイル）を作る。

    Args:
        site: site-packages の代わりのフォルダー。
        name: 部品の名前。
        version: 版。
        metadata: METADATA に足す行（`License: MIT` など）。
        files: site からの相対パス → 内容。RECORD に載せる。
    """
    dist_info = site / f"{name.replace('-', '_')}-{version}.dist-info"
    dist_info.mkdir(parents=True)
    header = f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n"
    (dist_info / "METADATA").write_text(header + "\n".join(metadata) + "\n", encoding="utf-8")
    record = [f"{dist_info.name}/METADATA,,"]
    for relative, content in (files or {}).items():
        path = site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        record.append(f"{relative},,")
    (dist_info / "RECORD").write_text("\n".join(record) + "\n", encoding="utf-8")


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """偽の site-packages。4 つの部品を持つ。"""
    root = tmp_path / "site-packages"
    root.mkdir()
    # 1. SPDX の式と、dist-info の中のライセンス文を持つ。
    make_dist(
        root,
        "alpha-lib",
        "1.0.0",
        ["License-Expression: MIT", "License-File: LICENSE"],
        {"alpha_lib-1.0.0.dist-info/licenses/LICENSE": "MIT License\nCopyright (c) A\n"},
    )
    # 2. 古い書き方（License と分類）で、ライセンス文を持たない。
    make_dist(
        root,
        "Beta_Lib",
        "2.1",
        ["License: Apache 2.0", "Classifier: License :: OSI Approved :: Apache Software License"],
        {"beta_lib/__init__.py": ""},
    )
    # 3. パッケージのフォルダー直下のライセンス文と、同梱の共有ライブラリを持つ。
    make_dist(
        root,
        "gamma",
        "3.0",
        ["License-Expression: BSD-3-Clause"],
        {
            "gamma/LICENSE": "BSD\n",
            "gamma/tests/LICENSE": "テストの中は数えない\n",
            "gamma.libs/libfoo-1234.so.1": "",
            "gamma.libs/libbar-5678.so.2": "",
        },
    )
    # 4. License に、ライセンス文の全文が入っている（長い複数行）。分類から読む。
    make_dist(
        root,
        "delta",
        "0.1",
        [
            # METADATA の複数行の値は、2 行目以降を字下げで続ける。
            "License: Permission is hereby granted, free of charge, to any person\n"
            "        obtaining a copy of this software and associated documentation files.",
            "Classifier: License :: OSI Approved :: MIT License",
        ],
    )
    return root


class TestCanonicalName:
    def test_should_normalize_separators_and_case(self):
        """
        【テスト対象】canonical_name
        【テスト内容】区切り（- _ .）と大文字小文字が違う名前
        【期待結果】PEP 503 の正規化で、同じ名前になる
        """
        assert tool.canonical_name("Jinja2") == "jinja2"
        assert tool.canonical_name("llama_cpp_python") == "llama-cpp-python"
        assert tool.canonical_name("ruamel.yaml") == "ruamel-yaml"
        assert tool.canonical_name("A__B--C") == "a-b-c"


class TestCollectPython:
    def test_should_read_name_version_and_license_expression(self, site: Path):
        """
        【テスト対象】collect_python
        【テスト内容】License-Expression を持つ部品
        【期待結果】名前・版・ライセンスの式・環境の名前が読める
        """
        packages = {p["name"]: p for p in tool.collect_python(site, "サーバー")}
        alpha = packages["alpha-lib"]
        assert alpha["version"] == "1.0.0"
        assert alpha["license"] == "MIT"
        assert alpha["environment"] == "サーバー"

    def test_should_fall_back_to_license_field_for_old_metadata(self, site: Path):
        """
        【テスト対象】collect_python
        【テスト内容】License-Expression が無く、短い License を持つ部品
        【期待結果】License の値を表示する。名前は、メタデータの書き方のまま（Beta_Lib）
        """
        packages = {tool.canonical_name(p["name"]): p for p in tool.collect_python(site, "x")}
        assert packages["beta-lib"]["license"] == "Apache 2.0"

    def test_should_use_classifier_when_license_field_is_a_long_text(self, site: Path):
        """
        【テスト対象】collect_python
        【テスト内容】License に全文が入っている部品
        【期待結果】全文は使わず、分類（License :: ... :: MIT License）の名前を使う
        """
        packages = {p["name"]: p for p in tool.collect_python(site, "x")}
        assert packages["delta"]["license"] == "MIT License"

    def test_should_find_license_files_in_dist_info_and_package_root(self, site: Path):
        """
        【テスト対象】collect_python
        【テスト内容】dist-info の中と、パッケージのフォルダー直下にライセンス文がある部品
        【期待結果】両方を見つける。パッケージの中のテストのフォルダーのものは数えない
        """
        packages = {p["name"]: p for p in tool.collect_python(site, "x")}
        assert packages["alpha-lib"]["license_files"] == [
            "alpha_lib-1.0.0.dist-info/licenses/LICENSE"
        ]
        assert packages["gamma"]["license_files"] == ["gamma/LICENSE"]

    def test_should_report_no_license_files_when_none_exist(self, site: Path):
        """
        【テスト対象】collect_python
        【テスト内容】ライセンス文のファイルが 1 つも無い部品
        【期待結果】license_files が空（同梱が足りないことを、あとの検査が見つけられる）
        """
        packages = {tool.canonical_name(p["name"]): p for p in tool.collect_python(site, "x")}
        assert packages["beta-lib"]["license_files"] == []

    def test_should_list_bundled_shared_libraries(self, site: Path):
        """
        【テスト対象】collect_python
        【テスト内容】wheel が、共有ライブラリを `<名前>.libs/` に同梱している部品
        【期待結果】共有ライブラリのファイル名を、並べて返す
        """
        packages = {p["name"]: p for p in tool.collect_python(site, "x")}
        assert packages["gamma"]["bundled_libraries"] == ["libbar-5678.so.2", "libfoo-1234.so.1"]
        assert packages["alpha-lib"]["bundled_libraries"] == []


class TestJudgeLicense:
    @pytest.mark.parametrize(
        "text",
        [
            "MIT",
            "MIT License",
            "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0",
            "Apache-2.0 OR BSD-2-Clause",
            "Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSL-1.0",
            "Apache 2.0",
            "Apache Software License",
            "3-Clause BSD License",
            "PSF-2.0",
            "MPL-2.0 AND MIT",
            "GPL-2+",
            "LGPL-2.1+",
            "Expat",
            "public-domain",
        ],
    )
    def test_should_judge_known_free_licenses_as_not_noncommercial(self, text: str):
        """
        【テスト対象】judge_license
        【テスト内容】業務で使える既知のライセンス名
        【期待結果】「非商用に限るか」は「いいえ」
        """
        assert tool.judge_license(text).commercial_limit == "いいえ"

    @pytest.mark.parametrize(
        "text",
        [
            "CC-BY-NC-4.0",
            "CC BY-NC 4.0",
            "Creative Commons Attribution-NonCommercial 4.0",
            "Non-Commercial Use Only",
            "Research use only",
            "MIT AND CC-BY-NC-SA-4.0",
        ],
    )
    def test_should_judge_noncommercial_licenses_as_limited(self, text: str):
        """
        【テスト対象】judge_license
        【テスト内容】非商用に限る語（NC・Non-Commercial・research only）を含むライセンス名
        【期待結果】「はい」。式の一部にあっても見逃さない
        """
        assert tool.judge_license(text).commercial_limit == "はい"

    @pytest.mark.parametrize(
        "text", ["", "Frobnicate License 9", "Proprietary", "NVIDIA Proprietary"]
    )
    def test_should_judge_unknown_licenses_as_unconfirmed(self, text: str):
        """
        【テスト対象】judge_license
        【テスト内容】空・知らない名前・独自のライセンス
        【期待結果】「未確認」。「いいえ」と言い切らない
        """
        assert tool.judge_license(text).commercial_limit == "未確認"

    def test_should_mark_copyleft_kinds_as_attention(self):
        """
        【テスト対象】judge_license
        【テスト内容】GPL・LGPL・MPL を含むライセンス名と、含まない名前
        【期待結果】注意の欄に、コピーレフトの強さを書く。MIT には書かない
        """
        assert "強いコピーレフト" in tool.judge_license("GPL-3.0-or-later").attention
        assert "弱いコピーレフト" in tool.judge_license("LGPL-2.1+").attention
        assert "弱いコピーレフト" in tool.judge_license("MPL-2.0 AND MIT").attention
        assert "継承" in tool.judge_license("CC-BY-SA-4.0").attention
        assert tool.judge_license("MIT").attention == ""


class TestJudgeOsPackage:
    def test_should_trust_main_component_even_when_license_names_are_unusual(self):
        """
        【テスト対象】find_problems（OS の部品）
        【テスト内容】配布の区分が main で、Debian 独自のライセンス名（BSLA・Kazlib など）の部品
        【期待結果】問題にしない。main は、自由に再配布できる自由なソフトウェアだけの区分のため
        """
        package = {
            "name": "bsdutils", "version": "1", "component": "main", "has_copyright_file": True,
            "licenses": ["GPL-2+", "BSLA", "Kazlib"], "noncommercial_lines": [],
        }  # fmt: skip

        assert tool.find_problems({"python": [], "npm": [], "os": [package]}) == []

    def test_should_flag_noncommercial_names_even_in_main(self):
        """
        【テスト対象】find_problems（OS の部品）
        【テスト内容】配布の区分が main でも、ライセンス名に非商用に限る語がある部品
        【期待結果】「非商用に限る」として見つける（main の区分を理由に見逃さない）
        """
        package = {
            "name": "odd", "version": "1", "component": "main", "has_copyright_file": True,
            "licenses": ["CC-BY-NC-4.0"], "noncommercial_lines": [],
        }  # fmt: skip

        problems = tool.find_problems({"python": [], "npm": [], "os": [package]})

        assert [p.kind for p in problems] == ["非商用に限る"]

    def test_should_flag_a_main_package_without_a_copyright_file(self):
        """
        【テスト対象】find_problems（OS の部品）
        【テスト内容】配布の区分が main でも、copyright のファイルが無い部品
        【期待結果】「未確認」として見つける（表示の義務の文書が、イメージに無いことを見逃さない）
        """
        package = {
            "name": "bare", "version": "1", "component": "main", "has_copyright_file": False,
            "licenses": [], "noncommercial_lines": [],
        }  # fmt: skip

        problems = tool.find_problems({"python": [], "npm": [], "os": [package]})

        assert [p.kind for p in problems] == ["未確認"]

    def test_should_show_only_identifier_like_license_names(self, tmp_path: Path):
        """
        【テスト対象】render_components（OS の表）
        【テスト内容】License: の値に、式と、説明の文が混ざった部品
        【期待結果】表のライセンスの列には、名前らしいもの（空白の無い短いもの）だけを、重ねずに出す
        """
        package = {
            "name": "pyx", "version": "1", "component": "main", "has_copyright_file": True,
            "licenses": [
                "GPL-2+ or BSD-3-clause",
                "Permission is hereby granted, free of charge",
                "GPL-2+",
            ],
            "noncommercial_lines": [],
        }  # fmt: skip
        inventory = {"python": [], "npm": [], "os": [package]}

        text = tool.render_components(inventory, closure=None, collected_at="d", image="i")

        assert "| pyx | 1 | GPL-2+、BSD-3-clause | main |" in text


class TestCollectNpm:
    def test_should_return_only_production_packages(self, tmp_path: Path):
        """
        【テスト対象】collect_npm
        【テスト内容】開発用（dev: true）と本番の依存が混ざった package-lock.json
        【期待結果】本番の依存だけを、名前・版・ライセンス・配布元つきで返す。入れ子の名前も読む
        """
        lock = {
            "lockfileVersion": 3,
            "packages": {
                "": {"name": "app", "version": "0.1.0"},
                "node_modules/react": {
                    "version": "19.3.0",
                    "resolved": "https://registry.npmjs.org/react/-/react-19.3.0.tgz",
                    "license": "MIT",
                },
                "node_modules/react/node_modules/@scope/inner": {
                    "version": "1.2.3",
                    "resolved": "https://registry.npmjs.org/@scope/inner/-/inner-1.2.3.tgz",
                    "license": "ISC",
                },
                "node_modules/eslint": {"version": "10.0.0", "dev": True, "license": "MIT"},
            },
        }
        path = tmp_path / "package-lock.json"
        path.write_text(json.dumps(lock), encoding="utf-8")

        packages = tool.collect_npm(path)

        assert [(p["name"], p["version"], p["license"]) for p in packages] == [
            ("@scope/inner", "1.2.3", "ISC"),
            ("react", "19.3.0", "MIT"),
        ]
        assert packages[1]["source"] == "https://www.npmjs.com/package/react/v/19.3.0"


class TestCollectOs:
    def test_should_read_versions_and_dep5_license_names(self, tmp_path: Path):
        """
        【テスト対象】collect_os
        【テスト内容】dpkg の状態と、DEP-5 形式の copyright ファイル
        【期待結果】導入済みの部品だけを、版とライセンス名つきで返す。重複する名前は 1 つにまとめる
        """
        status = tmp_path / "status"
        status.write_text(
            "Package: libfoo1\nStatus: install ok installed\nSection: libs\nVersion: 1.2-3\n\n"
            "Package: removed-pkg\nStatus: deinstall ok config-files\nVersion: 9\n\n"
            "Package: extra\nStatus: install ok installed\nSection: universe/utils\nVersion: 5\n\n"
            "Package: nodoc\nStatus: install ok installed\nVersion: 2\n",
            encoding="utf-8",
        )
        doc = tmp_path / "doc"
        (doc / "libfoo1").mkdir(parents=True)
        (doc / "libfoo1" / "copyright").write_text(
            "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n\n"
            "Files: *\nCopyright: 2020 Foo\nLicense: LGPL-2.1+\n\n"
            "Files: debian/*\nLicense: GPL-2+\n\n"
            "Files: x/*\nLicense: LGPL-2.1+\n\n"
            "License: LGPL-2.1+\n This library is free software.\n"
            " Use is allowed only for non-commercial distribution of the source offer.\n",
            encoding="utf-8",
        )

        packages = {p["name"]: p for p in tool.collect_os(status, doc)}

        assert set(packages) == {"libfoo1", "nodoc", "extra"}
        assert packages["libfoo1"]["version"] == "1.2-3"
        assert packages["libfoo1"]["licenses"] == ["LGPL-2.1+", "GPL-2+"]
        assert packages["libfoo1"]["has_copyright_file"] is True
        # Section の「/」の左側が、配布の区分。付いていなければ main。Section が無ければ不明（空）。
        assert packages["libfoo1"]["component"] == "main"
        assert packages["extra"]["component"] == "universe"
        assert packages["nodoc"]["component"] == ""
        # 非商用に限る語を含む行は、読んで確かめるための手がかりとして残す。
        assert packages["libfoo1"]["noncommercial_lines"] == [
            "Use is allowed only for non-commercial distribution of the source offer."
        ]
        # copyright ファイルが無い部品は、無いことを記録する（ライセンスは分からない）。
        assert packages["nodoc"]["has_copyright_file"] is False
        assert packages["nodoc"]["licenses"] == []


UV_LOCK = """
version = 1

[[package]]
name = "app"
version = "0.1.0"
source = { virtual = "." }
dependencies = [{ name = "web" }]

[package.dev-dependencies]
dev = [{ name = "pytest" }]
worker = [
    { name = "numpy" },
    { name = "torch", version = "2.1+cpu", marker = "sys_platform != 'darwin'" },
    { name = "torch", version = "2.1", marker = "sys_platform == 'darwin'" },
]

[[package]]
name = "web"
version = "1.0"
source = { registry = "https://pypi.org/simple" }
dependencies = [{ name = "numpy" }]

[[package]]
name = "numpy"
version = "2.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "torch"
version = "2.1+cpu"
source = { registry = "https://download.pytorch.org/whl/cpu" }
dependencies = [{ name = "numpy" }]

[[package]]
name = "torch"
version = "2.1"
source = { registry = "https://download.pytorch.org/whl/cpu" }

[[package]]
name = "pytest"
version = "9.0"
source = { registry = "https://pypi.org/simple" }
"""


class TestLockClosure:
    def test_should_follow_dependencies_of_selected_groups_only(self, tmp_path: Path):
        """
        【テスト対象】lock_closure
        【テスト内容】本体の依存と worker グループを選び、dev グループは選ばない
        【期待結果】本体の依存・worker の依存・それらの先だけを返す。dev の pytest は含めない。
            同じ名前で版が違う部品（torch の 2 つ）は、版を指定した行のとおり両方を返す
        """
        lock = tmp_path / "uv.lock"
        lock.write_text(UV_LOCK, encoding="utf-8")

        closure = tool.lock_closure(lock, ["worker"])

        assert sorted((p["name"], p["version"]) for p in closure) == [
            ("numpy", "2.0"),
            ("torch", "2.1"),
            ("torch", "2.1+cpu"),
            ("web", "1.0"),
        ]
        sources = {p["name"]: p["source"] for p in closure}
        assert sources["web"] == "https://pypi.org/project/web/1.0/"
        assert sources["torch"].startswith("https://download.pytorch.org/whl/cpu")


class TestBundle:
    def test_should_copy_license_files_under_name_and_version(self, site: Path, tmp_path: Path):
        """
        【テスト対象】bundle_licenses
        【テスト内容】ライセンス文を持つ部品
        【期待結果】出力先の `<名前>-<版>/` の下へ、同じ相対の並びでコピーする。
            ブラウザーで開けるよう、拡張子が .txt でないファイルの名前には .txt を足す
            （LICENSE → LICENSE.txt。拡張子なしのファイルは、ブラウザーが保存を始めてしまうため）
        """
        out = tmp_path / "out"

        result = tool.bundle_licenses([("x", site)], out, supplement=None)

        copied = out / "alpha-lib-1.0.0" / "licenses" / "LICENSE.txt"
        assert copied.read_text(encoding="utf-8").startswith("MIT License")
        assert (out / "gamma-3.0" / "gamma" / "LICENSE.txt").is_file()
        assert "alpha-lib" not in result.missing

    def test_should_report_packages_without_license_files(self, site: Path, tmp_path: Path):
        """
        【テスト対象】bundle_licenses
        【テスト内容】ライセンス文が無く、補う文も無い部品（beta_lib・delta）
        【期待結果】missing に名前を載せる（黙って同梱した扱いにしない）
        """
        result = tool.bundle_licenses([("x", site)], tmp_path / "out", supplement=None)

        assert sorted(tool.canonical_name(n) for n in result.missing) == ["beta-lib", "delta"]

    def test_should_use_supplement_text_when_package_has_none(self, site: Path, tmp_path: Path):
        """
        【テスト対象】bundle_licenses
        【テスト内容】ライセンス文が無い部品に、補う文（supplement/<正規化した名前>/LICENSE）がある
        【期待結果】補う文を同梱し、missing から外す
        """
        supplement = tmp_path / "supplement"
        (supplement / "beta-lib").mkdir(parents=True)
        (supplement / "beta-lib" / "LICENSE").write_text("Apache License\n", encoding="utf-8")
        (supplement / "beta-lib" / "SOURCE.txt").write_text(
            "https://example.org/\n", encoding="utf-8"
        )

        result = tool.bundle_licenses([("x", site)], tmp_path / "out", supplement=supplement)

        assert (tmp_path / "out" / "Beta_Lib-2.1" / "LICENSE.txt").is_file()
        assert (tmp_path / "out" / "Beta_Lib-2.1" / "SOURCE.txt").is_file()
        assert [tool.canonical_name(n) for n in result.missing] == ["delta"]

    def test_should_add_supplement_text_even_when_package_has_own_license_files(
        self, site: Path, tmp_path: Path
    ):
        """
        【テスト対象】bundle_licenses
        【テスト内容】自分のライセンス文を持つ部品に、取り込んだ別の部品のライセンス文を補う場合
            （例: llama-cpp-python の wheel が、llama.cpp から組み立てた共有ライブラリを含む）
        【期待結果】自分のライセンス文と、補う文の両方を同梱する
        """
        supplement = tmp_path / "supplement"
        (supplement / "gamma").mkdir(parents=True)
        (supplement / "gamma" / "LICENSE.vendored").write_text("MIT\n", encoding="utf-8")

        result = tool.bundle_licenses([("x", site)], tmp_path / "out", supplement=supplement)

        assert (tmp_path / "out" / "gamma-3.0" / "gamma" / "LICENSE.txt").is_file()
        assert (tmp_path / "out" / "gamma-3.0" / "LICENSE.vendored.txt").is_file()
        assert "gamma" in result.supplemented

    def test_should_write_an_index_of_the_collected_files(self, site: Path, tmp_path: Path):
        """
        【テスト対象】bundle_licenses
        【テスト内容】ライセンス文を集めたあと
        【期待結果】出力先の INDEX.txt に、部品ごとの名前・版・ライセンスの表記・ファイルを書く。
            ライセンス文が無い部品も、無いと書く（ブラウザーで開いて探せるようにするため）
        """
        out = tmp_path / "out"

        tool.bundle_licenses([("x", site)], out, supplement=None)

        index = (out / "INDEX.txt").read_text(encoding="utf-8")
        assert "alpha-lib 1.0.0（MIT）: alpha-lib-1.0.0/licenses/LICENSE.txt" in index
        assert "Beta_Lib 2.1（Apache 2.0）: （ライセンス文なし）" in index

    def test_should_copy_a_package_in_two_environments_once(self, site: Path, tmp_path: Path):
        """
        【テスト対象】bundle_licenses
        【テスト内容】同じ名前・版の部品が、2 つの環境（サーバーと変換）にある
        【期待結果】出力先に 1 つだけ作る（重ねてコピーしてもエラーにならない）
        """
        result = tool.bundle_licenses([("a", site), ("b", site)], tmp_path / "out", supplement=None)

        assert (tmp_path / "out" / "alpha-lib-1.0.0" / "licenses" / "LICENSE.txt").is_file()
        assert result.copied_packages == 2


class TestRenderAndCheck:
    def _inventory(self, tmp_path: Path, site: Path) -> dict:
        """道具が集めた結果の見本（Python と OS と画面）を、ファイルに書く。"""
        python = tool.collect_python(site, "サーバー")
        os_packages = [
            {
                "name": "libfoo1",
                "version": "1.2-3",
                "component": "main",
                "licenses": ["LGPL-2.1+"],
                "has_copyright_file": True,
                "noncommercial_lines": [],
            }
        ]
        npm = [
            {
                "name": "react",
                "version": "19.3.0",
                "license": "MIT",
                "source": "https://www.npmjs.com/package/react/v/19.3.0",
            }
        ]
        return {"python": python, "os": os_packages, "npm": npm}

    def test_should_render_a_table_row_per_package(self, tmp_path: Path, site: Path):
        """
        【テスト対象】render_components
        【テスト内容】Python・OS・画面の部品の見本
        【期待結果】部品ごとに、名前・版・ライセンス・「非商用に限るか」を持つ表の行を出す
        """
        inventory = self._inventory(tmp_path, site)
        text = tool.render_components(
            inventory, closure=None, collected_at="2026-12-03", image="img"
        )

        assert "| alpha-lib | 1.0.0 | MIT |" in text
        assert "| react | 19.3.0 | MIT |" in text
        assert "| libfoo1 | 1.2-3 | LGPL-2.1+ | main |" in text
        assert "弱いコピーレフト" in text

    def test_should_mark_packages_whose_license_text_is_supplemented(
        self, tmp_path: Path, site: Path
    ):
        """
        【テスト対象】render_components
        【テスト内容】ライセンス文を持たない部品（Beta_Lib）と、自分の文に加えて補う文を持つ部品（gamma）
        【期待結果】「ライセンス文の同梱」の列に、補う文を使ったことを書く
        """
        inventory = self._inventory(tmp_path, site)

        text = tool.render_components(
            inventory,
            closure=None,
            collected_at="d",
            image="i",
            supplemented=["Beta_Lib", "gamma"],
        )

        assert "部品に無い。補う文を同梱" in text
        assert "あり（1 件）。補う文を追加で同梱" in text

    def test_should_list_closure_packages_not_installed_in_image(self, tmp_path: Path, site: Path):
        """
        【テスト対象】render_components
        【テスト内容】ロックファイルの部品に、イメージへ入っていないもの（別の OS 用の版）がある
        【期待結果】「このイメージに入らない部品」の表に載せる（一覧から黙って消さない）
        """
        inventory = self._inventory(tmp_path, site)
        closure = [
            {
                "name": "colorama",
                "version": "0.4.6",
                "source": "https://pypi.org/project/colorama/0.4.6/",
            }
        ]

        text = tool.render_components(
            inventory, closure=closure, collected_at="2026-12-03", image="img"
        )

        assert "colorama" in text.split("このイメージに入らない部品")[1]

    def test_should_find_noncommercial_and_unconfirmed_entries(self, tmp_path: Path, site: Path):
        """
        【テスト対象】find_problems
        【テスト内容】「はい」と「未確認」の部品が混ざった集めた結果
        【期待結果】問題の一覧に、「非商用に限る」と「未確認」を分けて載せる。問題が無ければ空
        """
        inventory = self._inventory(tmp_path, site)
        assert tool.find_problems(inventory) == []

        inventory["python"][0]["license"] = "CC-BY-NC-4.0"
        inventory["os"][0]["licenses"] = []
        inventory["os"][0]["component"] = "universe"

        problems = tool.find_problems(inventory)
        kinds = sorted(p.kind for p in problems)
        assert kinds == ["未確認", "非商用に限る"]

    def test_should_exit_with_1_when_check_finds_a_problem(
        self, tmp_path: Path, site: Path, capsys
    ):
        """
        【テスト対象】main（check）
        【テスト内容】非商用に限るライセンスの部品が 1 つある集めた結果
        【期待結果】終了コード 1。問題の部品の名前を出力する。問題が無い結果なら 0
        """
        inventory = self._inventory(tmp_path, site)
        python_file = tmp_path / "python.json"
        os_file = tmp_path / "os.json"
        npm_file = tmp_path / "npm.json"
        os_file.write_text(json.dumps(inventory["os"]), encoding="utf-8")
        npm_file.write_text(json.dumps(inventory["npm"]), encoding="utf-8")
        python_file.write_text(json.dumps(inventory["python"]), encoding="utf-8")
        arguments = [
            "check",
            "--python",
            str(python_file),
            "--os",
            str(os_file),
            "--npm",
            str(npm_file),
        ]

        assert tool.main(arguments) == 0

        inventory["python"][0]["license"] = "CC-BY-NC-4.0"
        python_file.write_text(json.dumps(inventory["python"]), encoding="utf-8")
        assert tool.main(arguments) == 1
        assert "alpha-lib" in capsys.readouterr().out
