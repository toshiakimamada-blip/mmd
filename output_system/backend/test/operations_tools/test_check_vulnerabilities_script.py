"""脆弱性の確認スクリプト（output_system/scripts/check-vulnerabilities.sh）のテスト。

本物の uv・npm・docker・ネットワークを使わず、同じ名前の偽のコマンドを PATH の先頭に置いて動かす。
偽のコマンドは、環境変数で指した見本の出力を返す。スクリプトとレポートの道具（vulnerability_report.py）は、
本物を、試験用のフォルダー（output_system の形）へコピーして使う。
確かめること: 終了コード（0・1・2）、確認できなかったときに「指摘なし」にしないこと、
何を確かめるか（コマンドの引数）、記録の追記。
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

OUTPUT_SYSTEM = Path(__file__).resolve().parents[3]

FAKE_UV = r"""#!/usr/bin/env bash
echo "uv $*" >>"$FAKE_LOG"
case "$1 $2" in
  "lock --check")
    [ -n "${FAKE_UV_WARNINGS:-}" ] && printf '%s\n' "$FAKE_UV_WARNINGS" >&2
    exit "${FAKE_UV_LOCK_EXIT:-0}" ;;
  "export --locked")
    if [ "${FAKE_UV_EXPORT_EXIT:-0}" -ne 0 ]; then
      echo "uv: export failed" >&2
      exit "$FAKE_UV_EXPORT_EXIT"
    fi
    for n in 1 2 3 4 5 6 7 8 9 10 11 12; do echo "package$n==1.$n"; echo "    # via x"; done
    echo "torch==2.14.1+cpu ; sys_platform != 'darwin'"
    echo "colorama==0.4.6 ; sys_platform == 'win32'"
    exit 0 ;;
  "run --locked")
    out=""
    req=""
    while [ "$#" -gt 0 ]; do
      case "$1" in -o) out="$2" ;; -r) req="$2" ;; esac
      shift
    done
    cp "$req" "$FAKE_CAPTURE_REQUIREMENTS"
    if [ -n "${FAKE_PIP_AUDIT_JSON:-}" ]; then cp "$FAKE_PIP_AUDIT_JSON" "$out"; fi
    exit "${FAKE_PIP_AUDIT_EXIT:-0}" ;;
esac
exit 99
"""

FAKE_PYTHON = r"""#!/usr/bin/env bash
# render のときだけ、環境変数で指した終了コードで終わる。ほかは、本物の python3 を動かす。
if [[ " $* " == *" render "* && -n "${FAKE_RENDER_EXIT:-}" ]]; then exit "$FAKE_RENDER_EXIT"; fi
exec "$REAL_PYTHON3" "$@"
"""

FAKE_NODE_RUNNER = r"""#!/usr/bin/env bash
echo "node-runner $*" >>"$FAKE_LOG"
case "$*" in
  "npm ci --dry-run") exit "${FAKE_NPM_CI_EXIT:-0}" ;;
  "npm audit --omit=dev --json") cat "$FAKE_NPM_PROD"; exit 1 ;;
  "npm audit --json") cat "$FAKE_NPM_ALL"; exit 1 ;;
esac
exit 99
"""

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >>"$FAKE_LOG"
[ "${FAKE_DOCKER_EXIT:-0}" -eq 0 ] || exit "$FAKE_DOCKER_EXIT"
cat "$FAKE_APT"
"""

# 偽の uv export が出す部品（名前, 版）。PyPI への問い合わせは、この版で行われる。
PYPI_PACKAGES = [(f"package{n}", f"1.{n}") for n in range(1, 13)] + [
    ("torch", "2.14.1"),
    ("colorama", "0.4.6"),
]

PIP_AUDIT_FINDING = {
    "dependencies": [
        {
            "name": "diskcache",
            "version": "5.6.3",
            "vulns": [
                {
                    "id": "PYSEC-2026-2447",
                    "fix_versions": [],
                    "aliases": ["CVE-2025-69872"],
                    "description": "pickle.",
                }
            ],
        }
    ]
}
PIP_AUDIT_CLEAN = {"dependencies": [{"name": "fastapi", "version": "1", "vulns": []}]}
NPM_CLEAN = {"vulnerabilities": {}}
NPM_DEV_FINDING = {
    "vulnerabilities": {
        "minimatch": {
            "severity": "moderate",
            "via": [{"title": "DoS", "url": "https://github.com/advisories/GHSA-aaaa-bbbb-cccc"}],
            "range": "7.0.0 - 11.0.0",
            "fixAvailable": True,
        }
    }
}
APT_CLEAN = "Listing...\n"
APT_SECURITY = (
    "Listing...\n"
    "libc6/noble-updates,noble-security 2.39-0ubuntu8.12 amd64 [upgradable from: 2.39-0ubuntu8.9]\n"
)
RECORD_HEADER = "# 既知の脆弱性の確認の記録\n\n（試験用）\n"


_KEEP = object()


class Sandbox:
    """output_system の形をした試験用のフォルダーと、偽のコマンド。"""

    def __init__(self, base: Path) -> None:
        self.root = base / "output_system"
        self.log = base / "calls.log"
        self.requirements = base / "requirements-seen.txt"
        self.fixtures = base / "fixtures"
        self.fixtures.mkdir()
        for name in ("scripts", "config"):
            shutil.copytree(
                OUTPUT_SYSTEM / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__")
            )
        (self.root / "docs").mkdir()
        self.record = self.root / "docs" / "vulnerabilities.md"
        self.record.write_text(RECORD_HEADER, encoding="utf-8")
        (self.root / "backend").mkdir()
        (self.root / "backend" / "src").symlink_to(OUTPUT_SYSTEM / "backend" / "src")
        (self.root / "frontend").mkdir()
        self.bin = base / "bin"
        self.bin.mkdir()
        self._write_command(self.bin / "uv", FAKE_UV)
        self._write_command(self.bin / "docker", FAKE_DOCKER)
        self._write_command(self.bin / "python3", FAKE_PYTHON)
        self._write_command(base / "node-runner", FAKE_NODE_RUNNER)
        self.node_runner = base / "node-runner"
        self.pypi = base / "pypi"
        for name, version in PYPI_PACKAGES:
            self.set_yanked(name, version, None)
        self.env = {
            **os.environ,
            "MMD_PYPI_URL": f"file://{self.pypi}/",
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "NODE_RUNNER": str(self.node_runner),
            "REAL_PYTHON3": shutil.which("python3") or "python3",
            "FAKE_LOG": str(self.log),
            "FAKE_CAPTURE_REQUIREMENTS": str(self.requirements),
        }
        self.use(pip_audit=PIP_AUDIT_CLEAN, npm_prod=NPM_CLEAN, npm_all=NPM_CLEAN, apt=APT_CLEAN)

    @staticmethod
    def _write_command(path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def set_yanked(self, name: str, version: str, reason: str | None) -> None:
        """偽の PyPI の応答。reason が None なら取り下げなし。文字列なら、その理由で取り下げ。"""
        path = self.pypi / name / version / "json"
        path.parent.mkdir(parents=True, exist_ok=True)
        info = {"yanked": reason is not None, "yanked_reason": reason}
        path.write_text(json.dumps({"info": info}), encoding="utf-8")

    def use(self, *, pip_audit=_KEEP, npm_prod=_KEEP, npm_all=_KEEP, apt=_KEEP) -> None:
        """偽のコマンドが返す見本を決める。渡さなかったものは、そのまま。None は、出力を無くす。"""
        for key, name, value in (
            ("FAKE_PIP_AUDIT_JSON", "pip-audit.json", pip_audit),
            ("FAKE_NPM_PROD", "npm-prod.json", npm_prod),
            ("FAKE_NPM_ALL", "npm-all.json", npm_all),
        ):
            if value is _KEEP:
                continue
            if value is None:
                self.env.pop(key, None)
                continue
            path = self.fixtures / name
            path.write_text(json.dumps(value), encoding="utf-8")
            self.env[key] = str(path)
        if apt is not _KEEP:
            path = self.fixtures / "apt.txt"
            path.write_text(apt, encoding="utf-8")
            self.env["FAKE_APT"] = str(path)

    def run(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.root / "scripts" / "check-vulnerabilities.sh"), *arguments],
            capture_output=True,
            text=True,
            check=False,
            env=self.env,
            cwd=self.root.parent,
        )

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


class TestExitCodes:
    """終了コード: 0 = 指摘なし、1 = 出荷物に指摘あり、2 = 確認できなかった。"""

    def test_should_exit_zero_and_print_the_record_when_nothing_is_found(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（指摘なし）
        【期待結果】終了コード 0。標準出力に記録（出荷物 0 件）。確かめた手順が標準エラー出力に出る
        """
        result = sandbox.run()

        assert result.returncode == 0, result.stderr
        assert "出荷物 0 件" in result.stdout
        assert result.stdout.startswith("## ")
        for step in ("版の固定", "Python の依存", "画面の依存", "イメージの apt"):
            assert step in result.stderr

    def test_should_exit_one_when_a_shipped_python_part_has_a_finding(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（Python の指摘）
        【期待結果】終了コード 1 で、指摘が記録に出る
        """
        sandbox.use(pip_audit=PIP_AUDIT_FINDING)

        result = sandbox.run()

        assert result.returncode == 1
        assert "diskcache" in result.stdout
        assert "CVE-2025-69872" in result.stdout

    def test_should_exit_one_when_the_image_has_a_security_update(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（イメージのセキュリティの更新）
        【期待結果】終了コード 1 で、部品と更新後の版が記録に出る
        """
        sandbox.use(apt=APT_SECURITY)

        result = sandbox.run()

        assert result.returncode == 1
        assert "libc6" in result.stdout and "2.39-0ubuntu8.12" in result.stdout

    def test_should_exit_zero_when_only_development_dependencies_have_findings(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（画面の開発用の依存の指摘）
        【テスト内容】npm audit --omit=dev は指摘なし、npm audit（全体）は 1 件
        【期待結果】終了コード 0。開発用の依存は、出荷物に入らないため、参考として記録に出る
        """
        sandbox.use(npm_all=NPM_DEV_FINDING)

        result = sandbox.run()

        assert result.returncode == 0
        assert "minimatch" in result.stdout.split("### 参考")[1]

    def test_should_exit_one_when_a_production_frontend_dependency_has_a_finding(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（画面の本番の依存の指摘）
        【期待結果】終了コード 1
        """
        sandbox.use(npm_prod=NPM_DEV_FINDING, npm_all=NPM_DEV_FINDING)

        assert sandbox.run().returncode == 1

    def test_should_exit_two_when_pip_audit_produces_no_result(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（pip-audit が結果を出さない）
        【テスト内容】pip-audit が JSON を出さずに失敗する（ネットワークに届かない場合など）
        【期待結果】終了コード 2。標準出力は空。「指摘なし」と書かない
        """
        sandbox.use(pip_audit=None)
        sandbox.env["FAKE_PIP_AUDIT_EXIT"] = "1"

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""
        assert "確認できませんでした" in result.stderr

    def test_should_exit_one_when_a_shipped_version_was_yanked(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（ロックしたあとで取り下げられた版）
        【テスト内容】出荷する部品の 1 つが、PyPI で取り下げられている
        【期待結果】終了コード 1。取り下げの理由つきで、記録の「取り下げられた版」に出る
        """
        sandbox.set_yanked("package3", "1.3", "Memory corruption")

        result = sandbox.run()

        assert result.returncode == 1
        assert "#### 取り下げられた版（yanked）" in result.stdout
        assert "package3" in result.stdout and "Memory corruption" in result.stdout

    def test_should_exit_two_when_pypi_cannot_be_asked(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（PyPI に届かない）
        【期待結果】終了コード 2。標準出力は空。「取り下げなし」と書かない
        """
        sandbox.env["MMD_PYPI_URL"] = f"file://{sandbox.pypi}-missing/"

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""
        assert "PyPI" in result.stderr

    def test_should_make_apt_fail_on_any_network_error(self, sandbox):
        """
        【テスト対象】イメージの確認の apt-get update
        【テスト内容】docker compose run に渡るコマンドを読む
        【期待結果】`apt-get --error-on=any update`。apt-get update は、通信に失敗しても
                    終了コード 0 で終わる（一覧が空のまま「更新なし」になる）ため、
                    any を付けて、失敗を 100 にする
        """
        sandbox.run()

        call = next(c for c in sandbox.calls() if c.startswith("docker"))
        assert "apt-get --error-on=any update" in call

    def test_should_exit_two_when_the_apt_list_is_not_a_package_list(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（apt の出力が一覧でない）
        【テスト内容】docker が、終了コード 0 で、エラーの文だけを返す
        【期待結果】終了コード 2。「更新なし」としない
        """
        sandbox.use(apt="E: Failed to fetch http://archive.ubuntu.com/ubuntu\n")

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""

    def test_should_exit_two_when_pip_audit_skips_a_part(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（pip-audit が調べなかった部品）
        【テスト内容】pip-audit の結果に、skip_reason を持つ部品がある
        【期待結果】終了コード 2。標準出力は空（調べていない部品を、指摘なしとしない）
        """
        sandbox.use(
            pip_audit={
                "dependencies": [
                    {"name": "fastapi", "version": "1", "vulns": []},
                    {"name": "ghost", "skip_reason": "Dependency not found on PyPI"},
                ]
            }
        )

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""
        assert "ghost" in result.stderr

    def test_should_exit_two_when_uv_export_fails(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（uv export の失敗）
        【テスト内容】uv export が、失敗する（ロックファイルを読めない場合など）
        【期待結果】終了コード 2 と、理由。無言のまま終了コード 1（指摘あり）で終わらない。
                    pip-audit は動かさない
        """
        sandbox.env["FAKE_UV_EXPORT_EXIT"] = "7"

        result = sandbox.run()

        assert result.returncode == 2, result.stderr
        assert "確認できませんでした" in result.stderr
        assert "uv export" in result.stderr
        assert not any("pip-audit" in call for call in sandbox.calls())

    @pytest.mark.parametrize("code", ["3", "127", "255"])
    def test_should_exit_two_when_the_report_tool_ends_with_an_unexpected_code(self, sandbox, code):
        """
        【テスト対象】check-vulnerabilities.sh（レポートの道具の終了コード）
        【テスト内容】render が、0 と 1 以外（3・127・255）で終わる
        【期待結果】終了コード 2。標準出力は空。0 と 1 以外を、そのまま返さない
        """
        sandbox.env["FAKE_RENDER_EXIT"] = code

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""

    def test_should_say_what_to_check_when_npm_ci_dry_run_fails(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（npm ci --dry-run の失敗の文面）
        【期待結果】ロックのずれだけでなく、Node.js と npm の版・通信の失敗も、原因の候補に出る
        """
        sandbox.env["FAKE_NPM_CI_EXIT"] = "1"

        result = sandbox.run()

        assert result.returncode == 2
        for word in ("package-lock.json", "Node.js", "npm の版", "通信"):
            assert word in result.stderr, word

    def test_should_exit_two_when_npm_audit_fails(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（npm audit の失敗）
        【テスト内容】npm audit が、エラーの JSON を返す（レジストリに届かない場合）
        【期待結果】終了コード 2。標準出力は空
        """
        sandbox.use(npm_prod={"error": {"code": "ENOTFOUND"}})

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""

    def test_should_exit_two_when_the_image_cannot_be_checked(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（イメージを確かめられない）
        【テスト内容】docker compose run が失敗する（イメージが無い・apt-get update が届かない）
        【期待結果】終了コード 2。古い一覧のまま「更新なし」とは書かない
        """
        sandbox.env["FAKE_DOCKER_EXIT"] = "1"

        result = sandbox.run()

        assert result.returncode == 2
        assert result.stdout == ""
        assert "イメージの apt" in result.stderr

    def test_should_exit_two_when_the_lock_file_is_out_of_date(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（uv.lock が pyproject.toml と合わない）
        【期待結果】終了コード 2。ロックファイルを更新する手順を知らせる。pip-audit は動かさない
        """
        sandbox.env["FAKE_UV_LOCK_EXIT"] = "1"

        result = sandbox.run()

        assert result.returncode == 2
        assert "uv lock" in result.stderr
        assert not any("pip-audit" in call for call in sandbox.calls())

    def test_should_exit_two_when_package_lock_is_out_of_date(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（package-lock.json が package.json と合わない）
        【期待結果】終了コード 2
        """
        sandbox.env["FAKE_NPM_CI_EXIT"] = "1"

        result = sandbox.run()

        assert result.returncode == 2
        assert "package-lock.json" in result.stderr

    def test_should_exit_two_when_a_model_revision_is_not_pinned(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（AI モデルの版が固定されていない）
        【テスト内容】models.toml の revision を、ブランチ名（main）にする
        【期待結果】終了コード 2
        """
        models = sandbox.root / "config" / "models.toml"
        text = models.read_text(encoding="utf-8")
        first = next(line for line in text.splitlines() if line.startswith('revision = "'))
        models.write_text(text.replace(first, 'revision = "main"', 1), encoding="utf-8")

        result = sandbox.run()

        assert result.returncode == 2
        assert "AI モデル" in result.stderr

    def test_should_exit_two_for_an_unknown_argument(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh（知らない引数）
        【期待結果】終了コード 2。確認は始めない
        """
        result = sandbox.run("--unknown")

        assert result.returncode == 2
        assert sandbox.calls() == []

    def test_should_print_the_usage_for_help(self, sandbox):
        """
        【テスト対象】check-vulnerabilities.sh --help
        【期待結果】終了コード 0。終了コードの意味が出る。確認は始めない
        """
        result = sandbox.run("--help")

        assert result.returncode == 0
        assert "終了コード" in result.stdout
        assert sandbox.calls() == []


class TestRecordInjection:
    """記録へ書く文字列に、利用者の引数や外部の文字列が混ざっても、記録の形が崩れない。"""

    def test_should_keep_the_heading_to_one_line_for_a_hostile_label(self, sandbox):
        """
        【テスト対象】--label（改行と Markdown の記号）
        【テスト内容】改行・見出し・リンク・タグ・バッククォートを含む値を渡し、--record で追記する
        【期待結果】追記で増える「## 」の行は 1 つだけ。追記した部分に、リンクとタグが入らない
        """
        before = sandbox.record.read_text(encoding="utf-8")

        sandbox.run("--record", "--label", "x\n## 偽の見出し [a](http://evil) <i>`y`")

        added = sandbox.record.read_text(encoding="utf-8")[len(before) :]
        assert [line for line in added.splitlines() if line.startswith("## ")] != []
        assert len([line for line in added.splitlines() if line.startswith("## ")]) == 1
        heading = next(line for line in added.splitlines() if line.startswith("## "))
        assert not set("[]<>`") & set(heading)


class TestWhatIsChecked:
    """何を、どのコマンドで確かめるか。"""

    def test_should_audit_only_the_shipped_groups_without_markers(self, sandbox):
        """
        【テスト対象】pip-audit に渡す依存の一覧
        【期待結果】コメント行・環境の条件（; 以降）・PyTorch の +cpu の印を外した、
                    名前==版 の行だけが渡る。重複は無い
        """
        sandbox.run()

        lines = sandbox.requirements.read_text(encoding="utf-8").splitlines()
        assert "torch==2.14.1" in lines
        assert "colorama==0.4.6" in lines
        assert all(" " not in line and not line.startswith("#") for line in lines)
        assert len(lines) == len(set(lines))

    def test_should_export_only_the_groups_in_the_image_and_use_the_locked_audit_group(
        self, sandbox
    ):
        """
        【テスト対象】uv の呼び方
        【期待結果】書き出すのは interpreter・generation・conversion の 3 グループ（dev と audit は
                    入れない）。pip-audit は、ロックされた audit グループを、隔離した環境で動かす
        """
        sandbox.run()

        export = next(call for call in sandbox.calls() if call.startswith("uv export"))
        assert "--no-default-groups" in export and "--locked" in export
        for group in ("interpreter", "generation", "conversion"):
            assert f"--group {group}" in export
        assert "--group dev" not in export and "--group audit" not in export
        run = next(call for call in sandbox.calls() if call.startswith("uv run"))
        assert "--locked --isolated --only-group audit pip-audit" in run
        assert "--no-deps --disable-pip" in run

    def test_should_run_npm_audit_for_production_and_for_everything(self, sandbox):
        """
        【テスト対象】npm の呼び方
        【期待結果】npm ci --dry-run（ロックの整合）、npm audit --omit=dev、npm audit の 3 回
        """
        sandbox.run()

        node_calls = [c.removeprefix("node-runner ") for c in sandbox.calls() if "node-runner" in c]
        assert node_calls == ["npm ci --dry-run", "npm audit --omit=dev --json", "npm audit --json"]

    def test_should_check_the_built_image_as_root_with_a_fresh_apt_list(self, sandbox):
        """
        【テスト対象】イメージの確認
        【期待結果】docker compose run で、一時のコンテナを root で動かす。
                    apt の一覧を新しくしてから、更新が出ている部品を調べる
        """
        sandbox.run()

        call = next(c for c in sandbox.calls() if c.startswith("docker"))
        assert call.startswith("docker compose run --rm --no-deps -T --user root")
        assert "apt-get --error-on=any update" in call and "apt list --upgradable" in call

    def test_should_not_touch_the_image_with_skip_image(self, sandbox):
        """
        【テスト対象】--skip-image
        【期待結果】docker を呼ばない。記録には、イメージを確かめていないと書く
        """
        result = sandbox.run("--skip-image")

        assert result.returncode == 0
        assert not any(c.startswith("docker") for c in sandbox.calls())
        assert "確かめていません" in result.stdout


class TestRecord:
    """--record: docs/vulnerabilities.md への追記。"""

    def test_should_append_the_record_and_keep_the_existing_text(self, sandbox):
        """
        【テスト対象】--record（追記）
        【テスト内容】指摘がある結果を、ラベル付きで追記する
        【期待結果】既存の本文は変わらず、末尾にラベル付きの見出しで記録が加わる。
                    終了コードは 1 のまま。「対応」の列を書き換える案内が出る
        """
        sandbox.use(pip_audit=PIP_AUDIT_FINDING)

        result = sandbox.run("--record", "--label", "更新の前")

        text = sandbox.record.read_text(encoding="utf-8")
        assert result.returncode == 1
        assert text.startswith(RECORD_HEADER)
        assert "確認（更新の前）" in text
        assert "（要記入）" in text
        assert "（要記入）" in result.stderr

    def test_should_append_each_time_it_runs(self, sandbox):
        """
        【テスト対象】--record（2 回の追記）
        【期待結果】2 回目の記録が、1 回目の下に加わること（1 回目を消さない）
        """
        sandbox.run("--record", "--label", "1 回目")
        sandbox.run("--record", "--label", "2 回目")

        text = sandbox.record.read_text(encoding="utf-8")
        assert text.index("確認（1 回目）") < text.index("確認（2 回目）")

    def test_should_not_write_a_record_when_the_check_could_not_run(self, sandbox):
        """
        【テスト対象】--record（確認の失敗）
        【期待結果】確認できなかったとき（終了コード 2）は、記録のファイルを変えない
        """
        sandbox.use(pip_audit=None)
        sandbox.env["FAKE_PIP_AUDIT_EXIT"] = "1"

        result = sandbox.run("--record")

        assert result.returncode == 2
        assert sandbox.record.read_text(encoding="utf-8") == RECORD_HEADER

    def test_should_not_write_without_the_record_option(self, sandbox):
        """
        【テスト対象】--record を付けないとき
        【期待結果】記録のファイルを変えない
        """
        sandbox.run()

        assert sandbox.record.read_text(encoding="utf-8") == RECORD_HEADER
