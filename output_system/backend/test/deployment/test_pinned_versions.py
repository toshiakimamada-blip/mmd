"""部品と AI モデルの版の固定のテスト。

出荷するイメージに入る部品の版は、ロックファイルと定義ファイルで固定する。
固定が外れると、同じソースから、ビルドのたびに違う部品が入り、既知の脆弱性の確認が意味を失う。
ここでは、固定の仕組みが残っていることを確かめる。ロックファイルのハッシュ、
公開から 7 日未満の版を使わない設定、ビルドがロックファイルの版だけを入れること、
AI モデルの版の指定である。
脆弱性の有無は、scripts/check-vulnerabilities.sh が確かめる。
"""

import json
import re
import tomllib
from pathlib import Path

import pytest

from meeting_interpreter.models.definition import MODELS_FILE_NAME, load_model_catalog

OUTPUT_SYSTEM = Path(__file__).resolve().parents[3]
BACKEND = OUTPUT_SYSTEM / "backend"
FRONTEND = OUTPUT_SYSTEM / "frontend"
DOCKERFILE = OUTPUT_SYSTEM / "Dockerfile"

# イメージのアプリサーバーの環境（/opt/venv）と、翻訳モデルの変換の環境に入れてよいグループ。
SHIPPED_GROUPS = {"interpreter", "generation", "conversion"}


@pytest.fixture(scope="module")
def dockerfile_text() -> str:
    return DOCKERFILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def pyproject() -> dict:
    return tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))


class TestPythonDependencies:
    """Python の依存（uv）。"""

    def test_should_not_resolve_versions_published_within_seven_days(self, pyproject):
        """
        【テスト対象】backend/pyproject.toml の exclude-newer
        【期待結果】7 日（"7 days"）。公開から 7 日未満の版を、版の解決の対象にしない
        """
        assert pyproject["tool"]["uv"]["exclude-newer"] == "7 days"

    def test_should_pin_every_registry_package_with_a_hash(self):
        """
        【テスト対象】backend/uv.lock
        【期待結果】PyPI などから入る部品は、すべて版を持ち、配布物（sdist か wheel）に SHA-256 の
                    ハッシュが付く。ハッシュが無いと、同じ版でも別の内容が入りうる
        """
        lock = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
        packages = [p for p in lock["package"] if "registry" in p["source"]]

        assert len(packages) > 40
        for package in packages:
            artifacts = [*package.get("wheels", [])]
            if "sdist" in package:
                artifacts.append(package["sdist"])
            assert package["version"], package["name"]
            assert artifacts, package["name"]
            for artifact in artifacts:
                assert re.fullmatch(r"sha256:[0-9a-f]{64}", artifact["hash"]), package["name"]

    def test_should_build_the_image_from_the_lock_file_only(self, dockerfile_text):
        """
        【テスト対象】Dockerfile の Python の依存の入れ方
        【期待結果】`uv sync --locked` で入れ、既定のグループ（dev など）を外し、
                    必要なグループだけを名指しする。uv の版も固定する。
                    ロックファイルとずれたら、ビルドが失敗する
        """
        syncs = re.findall(r"uv sync [^\n]*(?:\\\n[^\n]*)*", dockerfile_text)

        assert len(syncs) == 2
        for command in syncs:
            assert "--locked" in command
            assert "--no-default-groups" in command
        groups = set(re.findall(r"--(?:only-)?group (\w+)", " ".join(syncs)))
        assert groups == SHIPPED_GROUPS
        assert re.search(r"^ARG UV_VERSION=\d+\.\d+\.\d+$", dockerfile_text, re.MULTILINE)

    def test_should_keep_the_audit_tool_out_of_the_image(self, pyproject):
        """
        【テスト対象】脆弱性の確認の道具（pip-audit）の依存グループ
        【期待結果】audit グループが、ロックファイルで固定する依存として定義され、
                    既定のグループ（開発環境の uv sync）にも、イメージに入るグループにも入らない
        """
        assert any(item.startswith("pip-audit") for item in pyproject["dependency-groups"]["audit"])
        assert "audit" not in pyproject["tool"]["uv"]["default-groups"]
        assert "audit" not in SHIPPED_GROUPS


class TestFrontendDependencies:
    """画面の依存（npm）。"""

    def test_should_not_resolve_versions_published_within_seven_days(self):
        """
        【テスト対象】frontend/.npmrc
        【期待結果】min-release-age=7。engine-strict=true で、この設定を無視する古い npm の
                    install・ci・update を止める
        """
        npmrc = (FRONTEND / ".npmrc").read_text(encoding="utf-8")

        assert re.search(r"^min-release-age=7$", npmrc, re.MULTILINE)
        assert re.search(r"^engine-strict=true$", npmrc, re.MULTILINE)

    def test_should_pin_every_package_with_an_integrity_hash(self):
        """
        【テスト対象】frontend/package-lock.json
        【期待結果】すべての部品が、版と、配布物の整合性のハッシュ（integrity）を持つ
        """
        lock = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))
        packages = {name: entry for name, entry in lock["packages"].items() if name}

        assert lock["lockfileVersion"] == 3
        assert len(packages) > 100
        for name, entry in packages.items():
            assert entry["version"], name
            assert entry["integrity"].startswith("sha512-"), name

    def test_should_install_exactly_the_locked_versions_in_the_image(self, dockerfile_text):
        """
        【テスト対象】Dockerfile の画面の依存の入れ方
        【期待結果】`npm ci`（ロックファイルの版だけを入れる）を使い、`npm install` を使わない。
                    Node.js の版と、アーカイブの SHA-256（2 つの CPU の分）を固定する
        """
        assert re.search(r"^RUN npm ci$", dockerfile_text, re.MULTILINE)
        assert "npm install" not in dockerfile_text
        assert re.search(r"^ARG NODE_VERSION=\d+\.\d+\.\d+$", dockerfile_text, re.MULTILINE)
        for name in ("NODE_SHA256_X64", "NODE_SHA256_ARM64"):
            assert re.search(rf"^ARG {name}=[0-9a-f]{{64}}$", dockerfile_text, re.MULTILINE), name


class TestImageBase:
    """イメージの土台。"""

    def test_should_use_the_ubuntu_base_named_by_the_constraints(self, dockerfile_text):
        """
        【テスト対象】Dockerfile の土台
        【期待結果】`ubuntu:24.04`（開発環境の土台と同じ。違うと apt の版が変わって動かない）。
                    ほかの土台の画像を使わない。土台の更新は、作り直しのたびに `--pull` で取り込む
                    （docs/operations.md）
        """
        bases = re.findall(r"^FROM (\S+)", dockerfile_text, re.MULTILINE)

        assert set(bases) <= {"scratch", "ubuntu:24.04", "base"}
        assert "ubuntu:24.04" in bases


class TestImageAptRefresh:
    """イメージの apt の更新の取り込み（runtime の段）。"""

    def runtime_stage(self, dockerfile_text: str) -> str:
        return dockerfile_text.split("FROM base AS runtime", 1)[1]

    def test_should_fail_the_apt_update_on_any_error(self, dockerfile_text):
        """
        【テスト対象】Dockerfile の runtime の段の apt-get update
        【期待結果】すべて `apt-get --error-on=any update`。apt-get update は、通信に失敗しても
                    終了コード 0 で終わり、そのまま upgrade へ進むと、セキュリティの更新を
                    取り込まずに、成功したように見えるため
        """
        runtime = self.runtime_stage(dockerfile_text)

        updates = re.findall(r"apt-get (?:--error-on=any )?update", runtime)

        assert updates, "runtime の段に apt-get update がありません"
        assert all(update == "apt-get --error-on=any update" for update in updates)

    def test_should_upgrade_and_refresh_in_the_runtime_stage(self, dockerfile_text):
        """
        【テスト対象】Dockerfile の runtime の段の更新の取り込み
        【期待結果】`apt-get upgrade` と、ビルドのたびに値を変えられる `ARG APT_REFRESH` がある。
                    ARG は、upgrade を含む RUN の中で使われる（使わない ARG は、層の使い回しを
                    止めない）
        """
        runtime = self.runtime_stage(dockerfile_text)

        assert "apt-get upgrade -y" in runtime
        assert re.search(r"^ARG APT_REFRESH=", runtime, re.MULTILINE)
        run = runtime.split("ARG APT_REFRESH=", 1)[1].split("\n\n", 1)[0]
        assert "${APT_REFRESH}" in run and "apt-get upgrade" in run


class TestModelDefinitions:
    """AI モデルの定義（config/models.toml）。"""

    def test_should_pin_every_model_to_a_commit_with_file_hashes(self):
        """
        【テスト対象】config/models.toml（アプリの検証で読む）
        【期待結果】誤りが無く、3 つのモデルが、40 桁のコミットで固定され、すべてのファイルが
                    SHA-256 と大きさを持つ。ブランチ名・タグ・「最新」は、読み込みで失敗する
        """
        problems: list[str] = []
        catalog = load_model_catalog(OUTPUT_SYSTEM / "config" / MODELS_FILE_NAME, problems)

        assert problems == []
        assert catalog is not None
        assert {model.role for model in catalog.models} == {
            "transcription",
            "translation",
            "generation",
        }
        for model in catalog.models:
            assert re.fullmatch(r"[0-9a-f]{40}", model.revision), model.name
            assert model.files, model.name
            for file in model.files:
                assert re.fullmatch(r"[0-9a-f]{64}", file.sha256), (model.name, file.name)
                assert file.size_bytes > 0, (model.name, file.name)
