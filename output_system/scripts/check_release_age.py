#!/usr/bin/env python3
"""ロックファイルに新しく入った版が、公開から 7 日以上たっているかを確かめる。

依存を足す・更新するときの決まりは、公開から 7 日未満の版を使わないこと（サプライチェーン攻撃は、
公開から 1 週間以内に見つかって取り下げられることが大半のため）。uv の `exclude-newer = "7 days"` と
npm の `min-release-age=7` が、版を決めるときにこれを守る。ただし、npm 11.10 未満は、
設定を黙って無視する。そこで、ロックファイルを更新したあとに、この道具で、入った版の公開日を確かめる。

比べるもの: 作業ツリーのロックファイルと、--base の commit（既定は HEAD）のロックファイル。
  backend/uv.lock              ファイルごとの upload-time（ロックファイルが持つ）の、最も新しい日時
  frontend/package-lock.json   レジストリ（registry.npmjs.org）の time の、その版の日時
版が変わった部品と、新しく入った部品だけを確かめる。消えた部品は確かめない。
レジストリから入らない部品は、公開日時を確かめられないため「不明」にする（終了コード 1）。
uv の git・URL・ディレクトリ、npm の resolved が公式のレジストリでないもの、が当たる。

使い方（output_system/ で実行する。npm の確認にネットワークが要る）:
  python3 -I scripts/check_release_age.py [--days 7] [--base HEAD]
  commit のあとは、--base に、更新の前の commit（例: HEAD~1、origin/main）を指定する。作業ツリーが
  --base と同じで、入った版が 0 件のときは、警告を標準エラー出力へ出す

終了コード
  0  入った版は、すべて公開から --days 日以上たっている（入った版が無い場合も 0）
  1  公開から --days 日未満の版が入っている。commit せずに、利用者へ報告する
  2  確かめられなかった（git・ネットワーク・ロックファイルの読み取りの失敗）
"""

import argparse
import json
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

UV_LOCK: Final = "backend/uv.lock"
NPM_LOCK: Final = "frontend/package-lock.json"
_REGISTRY: Final = "https://registry.npmjs.org/"
_TIMEOUT_SECONDS: Final = 30


class CheckError(Exception):
    """確かめられなかったとき。「7 日以上たっている」と報告してはならない。"""


@dataclass(frozen=True, slots=True)
class Entry:
    """ロックファイルに入った版 1 つ。"""

    ecosystem: str
    name: str
    version: str
    published: datetime | None


def _parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


# プロジェクト自身（ロックファイルの中にも、部品として書かれる）の source の種類。確かめない。
_PROJECT_SOURCES: Final = ("virtual", "editable")


def uv_versions(lock_text: str) -> dict[tuple[str, str], datetime | None]:
    """uv.lock の部品の (名前, 版) と、公開日時（upload-time の最新）を返す。

    レジストリから入らない部品（git・URL・ディレクトリなど）は、公開日時を持たないため、None
    （不明）にする。プロジェクト自身は含めない。
    """
    packages = tomllib.loads(lock_text).get("package", [])
    versions: dict[tuple[str, str], datetime | None] = {}
    for package in packages:
        source = package.get("source", {})
        if any(kind in source for kind in _PROJECT_SOURCES):
            continue
        key = (package["name"], package["version"])
        if "registry" not in source:
            versions[key] = None
            continue
        artifacts = [*package.get("wheels", [])]
        if "sdist" in package:
            artifacts.append(package["sdist"])
        times = [_parse_time(item["upload-time"]) for item in artifacts if "upload-time" in item]
        versions[key] = max(times) if times else None
    return versions


def npm_versions(lock_text: str) -> dict[tuple[str, str], str | None]:
    """package-lock.json の部品の (名前, 版) と、配布物の URL（resolved）。リンクと根は除く。

    同じ (名前, 版) が入れ子の場所に複数あるときは、公式のレジストリでない URL（または無い）を残す。
    """
    packages = json.loads(lock_text).get("packages", {})
    result: dict[tuple[str, str], str | None] = {}
    for path, entry in packages.items():
        if not path or entry.get("link") or "version" not in entry:
            continue
        key = (path.rsplit("node_modules/", 1)[-1], entry["version"])
        resolved = entry.get("resolved")
        if key in result and _is_official(result[key]) is False:
            continue
        result[key] = resolved
    return result


def _is_official(resolved: str | None) -> bool:
    """配布物の URL が、公式のレジストリ（registry.npmjs.org）のものか。"""
    return isinstance(resolved, str) and resolved.startswith(_REGISTRY)


def new_uv_entries(old_text: str | None, new_text: str) -> list[Entry]:
    """base に無い、uv.lock の (名前, 版) を返す。公開日時が無いものは published が None。"""
    old = set(uv_versions(old_text)) if old_text else set()
    return [
        Entry("uv", name, version, published)
        for (name, version), published in sorted(uv_versions(new_text).items())
        if (name, version) not in old
    ]


def new_npm_entries(
    old_text: str | None,
    new_text: str,
    fetch_json: Callable[[str], Any],
) -> list[Entry]:
    """base に無い、package-lock.json の (名前, 版) を返す。公開日時は、レジストリへ聞く。

    配布物の URL が公式のレジストリでない（git・別のレジストリ・URL が無い）部品は、
    レジストリの公開日時と同じ配布物とは限らないため、聞かずに、公開日時を None（不明）にする。
    """
    old = set(npm_versions(old_text)) if old_text else set()
    cache: dict[str, Any] = {}
    entries = []
    for (name, version), resolved in sorted(npm_versions(new_text).items()):
        if (name, version) in old:
            continue
        if not _is_official(resolved):
            entries.append(Entry("npm", name, version, None))
            continue
        if name not in cache:
            cache[name] = fetch_json(_REGISTRY + urllib.parse.quote(name, safe="@"))
        published = cache[name].get("time", {}).get(version)
        entries.append(Entry("npm", name, version, _parse_time(published) if published else None))
    return entries


def judge(entries: list[Entry], *, now: datetime, days: int) -> tuple[list[Entry], list[Entry]]:
    """(7 日未満, 公開日時が分からない) の一覧を返す。"""
    limit = now - timedelta(days=days)
    young = [e for e in entries if e.published is not None and e.published > limit]
    unknown = [e for e in entries if e.published is None]
    return young, unknown


def fetch_json(url: str) -> Any:
    """レジストリの JSON を取得する。"""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise CheckError(f"{url} を取得できません（{type(error).__name__}）") from error


def resolve_base(root: Path, base: str) -> str:
    """--base を、commit の ID にする。commit でないものは、CheckError。

    `--end-of-options` で、値を、git のオプションとして読ませない（`--output=…` のような値が、
    `git show` のオプションになって、ファイルを書くのを防ぐ）。
    """
    completed = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    commit = completed.stdout.strip()
    if completed.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise CheckError(f"--base {_clean(base)} は、commit ではありません")
    return commit


def git_show(root: Path, commit: str, relative: str) -> str | None:
    """commit（ID）にあるファイルの本文を返す。commit に無いときは None。"""
    completed = subprocess.run(
        ["git", "-C", str(root), "show", f"{commit}:./{relative}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode == 0:
        return completed.stdout
    if "exists on disk, but not in" in completed.stderr or "does not exist" in completed.stderr:
        return None
    raise CheckError(
        f"git show {commit[:12]}:{relative} に失敗しました: {completed.stderr.strip()[:200]}"
    )


def _clean(text: str) -> str:
    """端末へ出す外部由来の文字列から、改行・制御文字・Markdown の記法の文字を除く。"""
    cleaned = "".join(ch for ch in str(text) if ch not in "`[]<>")
    return re.sub(r"[\x00-\x1f\x7f\s]+", " ", cleaned).strip()[:120]


def run(
    root: Path,
    *,
    base: str,
    days: int,
    now: datetime,
    fetch: Callable[[str], Any] = fetch_json,
) -> tuple[int, str, str]:
    """確かめて、(終了コード, 表示する文面, 警告) を返す。警告は、標準エラー出力へ出す。"""
    entries: list[Entry] = []
    unchanged = True
    try:
        commit = resolve_base(root, base)
        for relative, kind in ((UV_LOCK, "uv"), (NPM_LOCK, "npm")):
            path = root / relative
            if not path.is_file():
                raise CheckError(f"{relative} がありません")
            new_text = path.read_text(encoding="utf-8")
            old_text = git_show(root, commit, relative)
            unchanged = unchanged and new_text == old_text
            if kind == "uv":
                entries += new_uv_entries(old_text, new_text)
            else:
                entries += new_npm_entries(old_text, new_text, fetch)
    except (CheckError, tomllib.TOMLDecodeError, json.JSONDecodeError, OSError) as error:
        return 2, f"確かめられませんでした: {error}\n", ""

    young, unknown = judge(entries, now=now, days=days)
    lines = [f"{_clean(base)} から入った版: {len(entries)} 件（基準: 公開から {days} 日以上）"]
    for entry in entries:
        if entry.published is None:
            age = "公開日時が分かりません"
        else:
            age = f"{entry.published:%Y-%m-%d} 公開（{(now - entry.published).days} 日前）"
        mark = "未満" if entry in young else ("不明" if entry in unknown else "ok")
        lines.append(
            f"  [{mark}] {entry.ecosystem} {_clean(entry.name)} {_clean(entry.version)}: {age}"
        )
    warning = ""
    if unchanged and not entries:
        warning = (
            f"警告: 作業ツリーのロックファイルは、{_clean(base)} と同じです。入った版は 0 件です。"
            "更新を commit したあとなら、--base に、更新の前の commit（例: HEAD~1、origin/main）を"
            "指定してください\n"
        )
    if young or unknown:
        lines.append("")
        lines.append(
            f"公開から {days} 日未満、または公開日時が分からない版が {len(young) + len(unknown)} 件"
            "あります。commit せずに、利用者へ報告してください"
        )
        return 1, "\n".join(lines) + "\n", warning
    return 0, "\n".join(lines) + "\n", warning


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7, help="公開からの日数の基準（既定: 7）")
    parser.add_argument("--base", default="HEAD", help="比べる commit（既定: HEAD）")
    arguments = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    code, text, warning = run(root, base=arguments.base, days=arguments.days, now=datetime.now(UTC))
    (sys.stderr if code == 2 else sys.stdout).write(text)
    if warning:
        sys.stderr.write(warning)
    return code


if __name__ == "__main__":
    sys.exit(main())
