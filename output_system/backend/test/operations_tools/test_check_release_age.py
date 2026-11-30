"""ロックファイルに入った版の公開日の確認（output_system/scripts/check_release_age.py）のテスト。

道具は、標準ライブラリだけで動く 1 つのファイルで、アプリのパッケージの外にある。
レジストリへの問い合わせは、偽の関数に置き換える。git は、試験用の一時のリポジトリで本物を使う。
"""

import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

TOOL_PATH = Path(__file__).resolve().parents[3] / "scripts" / "check_release_age.py"


def load_tool():
    """道具のファイルを、モジュールとして読み込む。"""
    spec = importlib.util.spec_from_file_location("check_release_age", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = load_tool()

NOW = datetime(2026, 11, 30, 0, 0, tzinfo=UTC)


def uv_lock(*packages: tuple[str, str, str]) -> str:
    """(名前, 版, upload-time) から、uv.lock の本文を作る。レジストリの部品として書く。"""
    blocks = [
        f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
        f'source = {{ registry = "https://pypi.org/simple" }}\n'
        f'wheels = [\n    {{ url = "https://example.invalid/{name}.whl", hash = "sha256:00", '
        f'size = 1, upload-time = "{uploaded}" }},\n]\n'
        for name, version, uploaded in packages
    ]
    blocks.append(
        '[[package]]\nname = "the-project"\nversion = "0.1.0"\nsource = { virtual = "." }\n'
    )
    return "version = 1\n\n" + "\n".join(blocks)


def npm_lock(*packages: tuple[str, str]) -> str:
    """(パス, 版) から、package-lock.json の本文を作る。"""
    entries = {"": {"name": "root", "version": "0.1.0"}}
    entries.update({path: {"version": version} for path, version in packages})
    entries["node_modules/linked"] = {"resolved": "../x", "link": True}
    return json.dumps({"lockfileVersion": 3, "packages": entries})


class TestParse:
    """ロックファイルの読み方。"""

    def test_should_read_registry_packages_with_the_newest_upload_time(self):
        """
        【テスト対象】uv_versions
        【テスト内容】レジストリの部品 2 つと、プロジェクト自身（virtual）を含むロックファイルを読む
        【期待結果】レジストリの 2 つだけが、(名前, 版) と、公開日時（upload-time）で返る
        """
        lock = uv_lock(("a", "1.0", "2026-11-01T00:00:00Z"), ("b", "2.0", "2026-11-20T12:00:00Z"))

        versions = tool.uv_versions(lock)

        assert versions == {
            ("a", "1.0"): datetime(2026, 11, 1, tzinfo=UTC),
            ("b", "2.0"): datetime(2026, 11, 20, 12, tzinfo=UTC),
        }

    def test_should_read_npm_packages_by_name_and_skip_root_and_links(self):
        """
        【テスト対象】npm_versions
        【テスト内容】入れ子の node_modules・スコープつきの名前・根・リンクを含む
                    ロックファイルを読む
        【期待結果】名前は、最後の node_modules/ の後ろ。根とリンクは除く
        """
        lock = npm_lock(
            ("node_modules/a", "1.0.0"),
            ("node_modules/a/node_modules/@s/b", "2.0.0"),
        )

        assert tool.npm_versions(lock) == {("a", "1.0.0"), ("@s/b", "2.0.0")}


class TestNewEntries:
    """base と比べて、新しく入った版。"""

    def test_should_list_only_new_or_changed_versions_for_uv(self):
        """
        【テスト対象】new_uv_entries
        【テスト内容】a は同じ版、b は版が変わり、c は新しく入る
        【期待結果】b と c の 2 件。a は含まない
        """
        old = uv_lock(("a", "1.0", "2026-01-01T00:00:00Z"), ("b", "1.0", "2026-01-01T00:00:00Z"))
        new = uv_lock(
            ("a", "1.0", "2026-01-01T00:00:00Z"),
            ("b", "1.1", "2026-11-01T00:00:00Z"),
            ("c", "3.0", "2026-11-02T00:00:00Z"),
        )

        entries = tool.new_uv_entries(old, new)

        assert [(e.name, e.version) for e in entries] == [("b", "1.1"), ("c", "3.0")]

    def test_should_treat_every_package_as_new_when_the_base_has_no_lock_file(self):
        """
        【テスト対象】new_uv_entries（base にロックファイルが無い）
        【期待結果】すべての部品を、新しい版として数える
        """
        entries = tool.new_uv_entries(None, uv_lock(("a", "1.0", "2026-11-01T00:00:00Z")))

        assert [(e.name, e.version) for e in entries] == [("a", "1.0")]

    def test_should_ask_the_registry_once_per_package_name(self):
        """
        【テスト対象】new_npm_entries
        【テスト内容】同じ名前の 2 つの版が新しく入る（入れ子の node_modules）
        【期待結果】レジストリへの問い合わせは 1 回。それぞれの版の公開日時が入る。
                    レジストリに時刻が無い版は、公開日時が None
        """
        calls: list[str] = []

        def fetch(url: str):
            calls.append(url)
            return {"time": {"1.0.0": "2026-11-01T00:00:00.000Z", "2.0.0": "2026-11-25T00:00:00Z"}}

        new = npm_lock(
            ("node_modules/a", "2.0.0"),
            ("node_modules/x/node_modules/a", "1.0.0"),
            ("node_modules/a-no-time", "9.9.9"),
        )

        entries = tool.new_npm_entries(None, new, fetch)

        by_key = {(e.name, e.version): e.published for e in entries}
        assert by_key[("a", "2.0.0")] == datetime(2026, 11, 25, tzinfo=UTC)
        assert by_key[("a", "1.0.0")] == datetime(2026, 11, 1, tzinfo=UTC)
        assert calls.count("https://registry.npmjs.org/a") == 1
        assert by_key[("a-no-time", "9.9.9")] is None

    def test_should_encode_a_scoped_package_name_in_the_registry_url(self):
        """
        【テスト対象】new_npm_entries（スコープつきの名前）
        【期待結果】@scope/name の「/」を %2F にして、レジストリへ問い合わせる（@ は残す）
        """
        calls: list[str] = []
        tool.new_npm_entries(
            None,
            npm_lock(("node_modules/@s/b", "1.0.0")),
            lambda url: calls.append(url) or {"time": {}},
        )

        assert calls == ["https://registry.npmjs.org/@s%2Fb"]


class TestJudge:
    """7 日未満かどうかの判定。"""

    def entry(self, published):
        return tool.Entry("uv", "a", "1", published)

    def test_should_flag_a_version_published_less_than_the_limit_ago(self):
        """
        【テスト対象】judge の境界
        【テスト内容】ちょうど 7 日前・7 日より 1 秒新しい・7 日より 1 秒古い・公開日時が不明
        【期待結果】7 日より 1 秒新しいものだけが「7 日未満」、不明は別に出る。ちょうど 7 日は合格
        """
        exactly = self.entry(datetime(2026, 11, 23, tzinfo=UTC))
        newer = self.entry(datetime(2026, 11, 23, 0, 0, 1, tzinfo=UTC))
        older = self.entry(datetime(2026, 11, 22, 23, 59, 59, tzinfo=UTC))
        unknown = self.entry(None)

        young, missing = tool.judge([exactly, newer, older, unknown], now=NOW, days=7)

        assert young == [newer]
        assert missing == [unknown]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """試験用の git リポジトリ。HEAD に古いロックファイルがあり、作業ツリーを書き換えて使う。"""
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend" / "uv.lock").write_text(
        uv_lock(("a", "1.0", "2026-01-01T00:00:00Z")), encoding="utf-8"
    )
    (tmp_path / "frontend" / "package-lock.json").write_text(
        npm_lock(("node_modules/x", "1.0.0")), encoding="utf-8"
    )
    for command in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "base"],
    ):
        subprocess.run(["git", "-C", str(tmp_path), *command], check=True, capture_output=True)
    return tmp_path


def fetch_published(published: str):
    return lambda url: {"time": {"2.0.0": published}}


class TestRun:
    """base の commit と作業ツリーを比べる、全体の流れ。"""

    def test_should_pass_when_every_new_version_is_old_enough(self, repo):
        """
        【テスト対象】run（合格）
        【テスト内容】uv の部品 b と npm の部品 x の新しい版が、どちらも 7 日以上前に公開されている
        【期待結果】終了コード 0。入った版が一覧に出る
        """
        (repo / "backend" / "uv.lock").write_text(
            uv_lock(("a", "1.0", "2026-01-01T00:00:00Z"), ("b", "1.0", "2026-11-01T00:00:00Z")),
            encoding="utf-8",
        )
        (repo / "frontend" / "package-lock.json").write_text(
            npm_lock(("node_modules/x", "2.0.0")), encoding="utf-8"
        )

        code, text = tool.run(
            repo, base="HEAD", days=7, now=NOW, fetch=fetch_published("2026-11-10T00:00:00Z")
        )

        assert code == 0
        assert "2 件" in text
        assert "[ok] uv b 1.0" in text and "[ok] npm x 2.0.0" in text

    def test_should_fail_when_a_new_version_is_too_young(self, repo):
        """
        【テスト対象】run（公開から 7 日未満）
        【テスト内容】npm の部品 x の新しい版が、3 日前に公開されている
        【期待結果】終了コード 1。「未満」の印と、commit せずに報告する案内が出る
        """
        (repo / "frontend" / "package-lock.json").write_text(
            npm_lock(("node_modules/x", "2.0.0")), encoding="utf-8"
        )

        code, text = tool.run(
            repo, base="HEAD", days=7, now=NOW, fetch=fetch_published("2026-11-27T00:00:00Z")
        )

        assert code == 1
        assert "[未満] npm x 2.0.0" in text
        assert "commit せずに" in text

    def test_should_fail_when_the_publish_time_is_unknown(self, repo):
        """
        【テスト対象】run（公開日時が分からない）
        【期待結果】終了コード 1。分からない版を、合格にしない
        """
        (repo / "frontend" / "package-lock.json").write_text(
            npm_lock(("node_modules/x", "2.0.0")), encoding="utf-8"
        )

        code, text = tool.run(repo, base="HEAD", days=7, now=NOW, fetch=lambda url: {"time": {}})

        assert code == 1
        assert "[不明] npm x 2.0.0" in text

    def test_should_pass_with_no_new_versions(self, repo):
        """
        【テスト対象】run（変更なし）
        【期待結果】終了コード 0。入った版は 0 件。レジストリへ問い合わせない
        """

        def fetch(url: str):
            raise AssertionError("問い合わせてはいけません")

        code, text = tool.run(repo, base="HEAD", days=7, now=NOW, fetch=fetch)

        assert code == 0
        assert "0 件" in text

    def test_should_return_two_when_the_registry_cannot_be_reached(self, repo):
        """
        【テスト対象】run（レジストリに届かない）
        【期待結果】終了コード 2。「7 日以上たっている」と報告しない
        """
        (repo / "frontend" / "package-lock.json").write_text(
            npm_lock(("node_modules/x", "2.0.0")), encoding="utf-8"
        )

        def fetch(url: str):
            raise tool.CheckError("取得できません")

        code, text = tool.run(repo, base="HEAD", days=7, now=NOW, fetch=fetch)

        assert code == 2
        assert "確かめられませんでした" in text

    def test_should_return_two_for_an_unknown_base(self, repo):
        """
        【テスト対象】run（存在しない base）
        【期待結果】終了コード 2
        """
        code, _ = tool.run(repo, base="no-such-commit", days=7, now=NOW)

        assert code == 2

    def test_should_return_two_when_a_lock_file_is_missing(self, repo):
        """
        【テスト対象】run（ロックファイルが無い）
        【期待結果】終了コード 2
        """
        (repo / "backend" / "uv.lock").unlink()

        code, text = tool.run(repo, base="HEAD", days=7, now=NOW)

        assert code == 2
        assert "uv.lock がありません" in text
