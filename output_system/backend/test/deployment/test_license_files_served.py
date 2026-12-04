"""同梱したライセンス文を、アプリサーバーが配ること（配信部とセキュリティのヘッダー）のテスト。

イメージでは、NOTICE.txt・frontend.txt・python/<部品>/…・models/… を、画面のファイルと同じ置き場
（/app/static/licenses/）に置き、配信部（FrontendFiles）が `/licenses/…` として配る。
利用者はブラウザーで開く。ブラウザーは、拡張子で決まる種類（Content-Type）が `text/plain` でないと、
表示せずに保存を始めてしまう。そのため、ライセンス文の名前に `.txt` を足して同梱する。

ここでは、一時フォルダーに、イメージと同じ形（NOTICE.txt と、道具が集めたライセンス文）を作り、
配信部が `text/plain; charset=utf-8` で返し、セキュリティのヘッダー（CSP・nosniff）が付く
ことを確かめる。
"""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from license_inventory_loader import tool

from conftest import FrontendSite
from license_fakes import make_dist
from meeting_interpreter.security_headers import SECURITY_HEADERS

OUTPUT_SYSTEM = Path(__file__).resolve().parents[3]


@pytest.fixture
def licenses_dir(site: FrontendSite, tmp_path: Path) -> Path:
    """画面のファイルの置き場に、イメージと同じ形の `licenses/` を作る。

    - NOTICE.txt: リポジトリの NOTICE（Dockerfile が NOTICE.txt の名前で置く）。
    - python/: 道具（bundle）が、偽の部品のライセンス文を集めたもの。拡張子の無い LICENSE、
      プログラムの拡張子の AUTHORS.py、Markdown の LICENSE.md を含む。
    """
    root = site.root / "licenses"
    root.mkdir()
    shutil.copyfile(OUTPUT_SYSTEM / "NOTICE", root / "NOTICE.txt")
    packages = tmp_path / "site-packages"
    packages.mkdir()
    make_dist(
        packages,
        "plainlib",
        "1.0",
        ["License-Expression: MIT"],
        {
            "plainlib-1.0.dist-info/licenses/LICENSE": "MIT License\nCopyright (c) A\n",
            "plainlib-1.0.dist-info/licenses/AUTHORS.py": "# authors\n",
            "plainlib-1.0.dist-info/licenses/LICENSE.md": "# License\n",
        },
    )
    tool.bundle_licenses([("x", packages)], root / "python", supplement=None)
    return root


def collected_files(licenses_dir: Path) -> list[Path]:
    """配る対象のファイル（licenses/ の下のすべて）を、相対パスで返す。"""
    return sorted(p.relative_to(licenses_dir) for p in licenses_dir.rglob("*") if p.is_file())


class TestLicenseFilesAreServedAsText:
    def test_should_serve_every_collected_file_as_utf8_text(
        self, client: TestClient, licenses_dir: Path
    ):
        """
        【テスト対象】配信部（FrontendFiles）の、`/licenses/` の下のファイルの応答
        【テスト内容】NOTICE.txt と、道具が集めたライセンス文（LICENSE・AUTHORS.py・LICENSE.md を
            元にしたもの）と、INDEX.txt を、1 つずつ取得する
        【期待結果】すべて 200 で、Content-Type が `text/plain; charset=utf-8`。
            本文はファイルのとおり
            （ブラウザーが保存を始めず、表示できる）
        """
        files = collected_files(licenses_dir)

        assert Path("NOTICE.txt") in files and Path("python/INDEX.txt") in files
        assert len(files) >= 5
        for relative in files:
            response = client.get(f"/licenses/{relative.as_posix()}")

            assert response.status_code == 200, relative
            assert response.headers["content-type"] == "text/plain; charset=utf-8", relative
            assert response.content == (licenses_dir / relative).read_bytes(), relative

    def test_should_add_the_security_headers_to_license_files(
        self, client: TestClient, licenses_dir: Path
    ):
        """
        【テスト対象】`/licenses/` の下のファイルの応答ヘッダー
        【期待結果】CSP・X-Content-Type-Options（nosniff）・Referrer-Policy・X-Frame-Options が、
            決めた値で付く。nosniff が付くため、Content-Type が text/plain でないと、
            ブラウザーは中身を見て表示を決めない
        """
        response = client.get("/licenses/NOTICE.txt")

        assert response.status_code == 200
        for name, value in SECURITY_HEADERS.items():
            assert response.headers.get(name) == value, name
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "default-src 'none'" in response.headers["content-security-policy"]

    def test_should_not_save_files_that_lack_the_txt_name(
        self, client: TestClient, licenses_dir: Path
    ):
        """
        【テスト対象】`.txt` を足す理由
        【テスト内容】拡張子の無い LICENSE と、プログラムの拡張子の AUTHORS.py を、
            名前を変えずに置く
        【期待結果】Content-Type が `text/plain` にならない。nosniff のもとで、ブラウザーは、
            表示せずに保存を始める。道具が名前に .txt を足すのは、このため
        """
        raw = licenses_dir / "raw"
        raw.mkdir()
        (raw / "LICENSE").write_text("MIT\n", encoding="utf-8")
        (raw / "AUTHORS.py").write_text("# a\n", encoding="utf-8")

        for name in ("LICENSE", "AUTHORS.py"):
            response = client.get(f"/licenses/raw/{name}")

            assert response.status_code == 200
            assert not response.headers["content-type"].startswith("text/plain"), name

    def test_should_keep_the_directory_structure_unreadable(
        self, client: TestClient, licenses_dir: Path
    ):
        """
        【テスト対象】`/licenses/` と `/licenses/python/`（フォルダーの URL）
        【期待結果】一覧は返さない（ファイルの要求ではない URL は、画面のトップのファイルになる）。
            そのため、フォルダーの中身は、INDEX.txt から辿る
        """
        for url in ("/licenses/", "/licenses/python/"):
            response = client.get(url)

            assert response.status_code == 200
            assert '<div id="root">' in response.text
