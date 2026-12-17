#!/usr/bin/env python3
"""出荷物（アプリのイメージ）に入る部品のライセンスを集めて、一覧にする。

標準ライブラリだけで動く。新しいパッケージは要らない。イメージの中の Python（3.12）と、
開発用コンテナの Python のどちらでも動く。

部品のライセンスは、導入済みの部品のメタデータ（Python の METADATA、npm の package-lock.json、
Ubuntu の copyright ファイル）から機械的に読む。推測しない。読めないものは「未確認」にする。

サブコマンド
  collect-python  導入済みの Python の部品（site-packages）を読み、JSON の一覧に書く。
  collect-os      導入済みの Ubuntu の部品（dpkg）と copyright ファイルを読み、JSON の一覧に書く。
  collect-npm     package-lock.json の本番の依存を読み、JSON の一覧に書く。
  bundle          Python の部品のライセンス文を、1 つのフォルダーへ集める
                  （イメージに同梱するため）。
                  ライセンス文が無い部品があれば、--supplement の補う文を使う。それも無ければ、
                  終了コード 1（--strict のとき）。
  render          集めた JSON を読み、docs/licenses-components.md の Markdown を標準出力へ出す。
  check           集めた JSON に、非商用に限るライセンスの部品と、確認できない部品が無いかを調べる。
                  あれば終了コード 1。

「非商用に限るか」の判定は、ライセンスの名前だけで行う。ライセンスの本文は読まない。
「いいえ」は、名前が既知の業務で使える種類（MIT・Apache-2.0・BSD・GPL など）に当たり、
非商用に限る語（NC・Non-Commercial・research only など）を含まないことを示す。
法的な判断ではない。社内の規程に沿うかは、利用者が確認する（docs/licenses.md）。
"""

import argparse
import importlib.metadata
import json
import re
import shutil
import sys
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

# --- 名前の正規化 ------------------------------------------------------------------------------


def canonical_name(name: str) -> str:
    """Python の部品の名前を、PEP 503 の形（小文字・区切りは「-」1 つ）にそろえる。"""
    return re.sub(r"[-_.]+", "-", name).lower()


# --- ライセンスの名前の判定 ----------------------------------------------------------------------

# 非商用に限る語。式の一部に入っていても見逃さない。
_NONCOMMERCIAL: Final = re.compile(
    r"non[-\s]?commercial|(?:^|[-_\s])nc(?:[-_\s]|$)|research[-\s](?:use[-\s])?only"
    r"|academic[-\s](?:use[-\s])?only|not\s+for\s+commercial|personal\s+use\s+only",
    re.IGNORECASE,
)

# 式を、ライセンスの名前に分ける区切り。
# AND・OR・WITH・and/or・括弧・コンマ・セミコロン・スラッシュ。
_SPLIT: Final = re.compile(r"\s+(?:and/or|and|or|with)\s+|[(),;]|\s*/\s*", re.IGNORECASE)

# 業務で使える、既知のライセンスの名前（小文字。正規化したあとの形）。
# 追加するときは、そのライセンスが非商用に限らないことを、配布元の文面で確かめる。
_KNOWN_FREE: Final = frozenset(
    {
        # 許諾が広いもの
        "mit", "expat", "mit-0", "x11", "isc", "iscl", "0bsd", "zlib", "libpng", "unlicense",
        "cc0-1.0", "cc0", "public-domain", "public domain", "bsl-1.0", "boost", "blessing",
        "bzip2-1.0.6", "hpnd", "openssl",
        "bsd", "bsd-2-clause", "bsd-3-clause", "bsd-4-clause", "2-clause bsd", "3-clause bsd",
        "bsd 2-clause", "bsd 3-clause", "simplified bsd",
        "cc-by-4.0", "cc-by-3.0", "cc-by-sa-4.0", "cc-by-sa-3.0",
        "apache", "apache-2.0", "apache 2.0", "apache 2", "apache-2", "apache software",
        "psf", "psf-2.0", "python", "python-2.0", "cnri-python",
        # コピーレフト（注意の欄に書く）
        "mpl", "mpl-2.0", "lgpl", "lgpl-2", "lgpl-2.0", "lgpl-2.1", "lgpl-3", "lgpl-3.0",
        "gpl", "gpl-2", "gpl-2.0", "gpl-3", "gpl-3.0",
        # 例外の名前（WITH の右側）
        "llvm-exception", "gcc-exception", "gcc-exception-3.1", "classpath-exception-2.0",
    }
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Judgement:
    """ライセンスの名前の判定。

    Attributes:
        commercial_limit: 「非商用に限るか」。「いいえ」「はい」「未確認」のどれか。
        attention: 注意の欄に書く言葉（コピーレフトの強さなど）。無ければ空。
    """

    commercial_limit: str
    attention: str


def _family(token: str) -> str:
    """ライセンスの名前 1 つを、比べるための形にする。

    小文字にして、版の末尾の「+」と「-or-later」を除く。
    """
    text = re.sub(r"\blicen[cs]e\b", "", token.strip().lower())
    text = re.sub(r"\s+", " ", text).strip(" -")
    if text.startswith("cc "):
        text = text.replace(" ", "-")  # 「CC BY-SA 4.0」を「cc-by-sa-4.0」にそろえる
    return re.sub(r"(?:-or-later|-only|\+)$", "", text)


def _attention(families: Iterable[str], has_exception: bool) -> str:
    """コピーレフトの種類から、注意の言葉を作る。"""
    notes: list[str] = []
    for family in families:
        if family.startswith("agpl") or family.startswith("gpl"):
            note = "強いコピーレフト（GPL）"
        elif family.startswith("lgpl"):
            note = "弱いコピーレフト（LGPL）"
        elif family.startswith("mpl"):
            note = "弱いコピーレフト（MPL）"
        elif family.replace(" ", "-").startswith("cc-by-sa"):
            note = "継承あり（CC BY-SA）"
        else:
            continue
        if has_exception and note.startswith("強い"):
            note += "。例外つき"
        if note not in notes:
            notes.append(note)
    return "、".join(notes)


def judge_license(text: str) -> Judgement:
    """ライセンスの名前から、「非商用に限るか」を判定する。

    名前は、SPDX の式・メタデータの表記・Debian の名前のどれでもよい。

    Args:
        text: ライセンスの表記。「MIT AND BSD-3-Clause」のような式でもよい。

    Returns:
        判定。非商用に限る語を含めば「はい」。すべての名前が既知なら「いいえ」。
        空、または知らない名前が 1 つでもあれば「未確認」（「いいえ」と言い切らない）。
    """
    tokens = [t for t in _SPLIT.split(text) if t.strip()]
    families = [f for f in (_family(t) for t in tokens) if f]
    has_exception = bool(re.search(r"\swith\s", text, re.IGNORECASE))
    attention = _attention(families, has_exception)
    if _NONCOMMERCIAL.search(text):
        return Judgement("はい", attention)
    if not families or any(f not in _KNOWN_FREE for f in families):
        return Judgement("未確認", attention)
    return Judgement("いいえ", attention)


# --- Python の部品 -----------------------------------------------------------------------------

# ライセンス文・表示の義務の文書のファイル名。
_LICENSE_FILE: Final = re.compile(
    r"^(?:licen[cs]es?|copying|notice|thirdpartynotices|third_party_notices|unlicense)"
    r"(?:[-_. ].*)?$",
    re.IGNORECASE,
)
# パッケージの中の、テストのフォルダー。ここにあるライセンス文は、部品のものではない。
_TEST_DIRS: Final = frozenset({"test", "tests", "testing"})
_MAX_LICENSE_FIELD: Final = 100


def _license_files(files: Iterable[str]) -> list[str]:
    """導入したファイルの経路から、その部品のライセンス文を選ぶ。

    選ぶのは、次の 2 つ。
    - dist-info の中の、licenses/ の下のファイルと、名前がライセンス文らしいファイル。
    - パッケージのフォルダー直下（深さ 2）の、名前がライセンス文らしいファイル。テストの中は除く。
    """
    selected: list[str] = []
    for relative in files:
        parts = relative.split("/")
        name = parts[-1]
        if parts[0].endswith(".dist-info"):
            under_licenses = len(parts) > 2 and parts[1] in {"licenses", "license_files"}
            if under_licenses or _LICENSE_FILE.match(name):
                selected.append(relative)
        elif len(parts) == 2 and _LICENSE_FILE.match(name) and parts[0] not in _TEST_DIRS:
            selected.append(relative)
    return sorted(selected)


def _display_license(metadata: Any) -> str:
    """メタデータから、表示するライセンスの表記を選ぶ。

    SPDX の式（License-Expression）を優先する。次に、短い License の値。
    License にライセンス文の全文が入っているときは、分類（Classifier）の名前を使う。
    """
    expression = (metadata.get("License-Expression") or "").strip()
    if expression:
        return expression
    value = (metadata.get("License") or "").strip()
    if value and "\n" not in value and len(value) <= _MAX_LICENSE_FIELD:
        return value
    classified = []
    for classifier in metadata.get_all("Classifier") or []:
        parts = [p.strip() for p in classifier.split("::")]
        if parts[0] == "License" and len(parts) >= 3:
            classified.append(parts[-1])
    if classified:
        return " / ".join(classified)
    return value.splitlines()[0][:60] + "…" if value else ""


_SHARED_LIBRARY: Final = re.compile(r"\.so(?:\.|$)")


def _bundled_libraries(files: Iterable[str]) -> list[str]:
    """導入したファイルの経路から、部品が同梱した共有ライブラリのファイル名を選ぶ。

    検出の範囲: `<名前>.libs/`（auditwheel が外部のライブラリを集める場所）と、`lib/` という名前の
    フォルダー（`torch/lib`・`llama_cpp/lib`・site-packages 直下の `lib`）の下にある、
    `.so` または `.so.<版>` で終わるファイル。パッケージ自身の拡張モジュール
    （`_ext.cpython-312-x86_64-linux-gnu.so` など、`lib/` の外にあるもの）は含まない。
    """
    names: set[str] = set()
    for relative in files:
        *directories, name = relative.split("/")
        in_library_folder = any(d.endswith(".libs") or d == "lib" for d in directories)
        if in_library_folder and _SHARED_LIBRARY.search(name):
            names.add(name)
    return sorted(names)


def collect_python(site_packages: Path, environment: str) -> list[dict[str, Any]]:
    """site-packages の導入済みの部品を読む。

    Args:
        site_packages: 読む site-packages のフォルダー。
        environment: この環境の呼び名（結果に書く）。

    Returns:
        部品ごとの辞書（名前の順）。キーは次のとおり。
        name・version・license・environment のほか、
        license_files（site-packages からの相対パス）と、
        bundled_libraries（wheel が同梱した共有ライブラリのファイル名。検出の範囲は
        `_bundled_libraries` の説明のとおり）。
    """
    packages: list[dict[str, Any]] = []
    for dist in importlib.metadata.distributions(path=[str(site_packages)]):
        metadata = dist.metadata
        files = [str(f).replace("\\", "/") for f in (dist.files or [])]
        libraries = _bundled_libraries(files)
        packages.append(
            {
                "name": metadata["Name"],
                "version": metadata["Version"],
                "license": _display_license(metadata),
                "license_files": _license_files(files),
                "bundled_libraries": libraries,
                "environment": environment,
            }
        )
    return sorted(packages, key=lambda p: (canonical_name(p["name"]), p["version"]))


class BundleError(Exception):
    """同梱のコピーが、決めた場所の外を指すとき。何もコピーせずに止める。"""


def _is_inside(path: Path, base: Path) -> bool:
    """path が、リンクと「..」をたどったあとも、base の中にあるかを返す。"""
    return path.resolve().is_relative_to(base.resolve())


@dataclass(slots=True)
class BundleResult:
    """ライセンス文を集めた結果。

    Attributes:
        copied_packages: ライセンス文（または補う文）を集めた部品の数。
        copied_files: コピーしたファイルの数。
        missing: ライセンス文が無く、補う文も無い部品の名前。
        supplemented: 補う文を使った部品の名前。
    """

    copied_packages: int = 0
    copied_files: int = 0
    missing: list[str] = field(default_factory=list)
    supplemented: list[str] = field(default_factory=list)


def _as_text_name(relative: str) -> str:
    """相対パスの最後の名前が .txt で終わらないとき、.txt を足す（LICENSE → LICENSE.txt）。

    アプリサーバーは、集めたライセンス文を画面のファイルと同じ仕組みで配る。拡張子で種類を決めるため、
    拡張子の無い名前（LICENSE）や、プログラムの拡張子（AUTHORS.py・LICENSE.llama.cpp）のファイルは、
    ブラウザーが表示せずに保存を始めてしまう。.txt を足して、テキストとして開けるようにする。
    """
    return relative if relative.lower().endswith(".txt") else relative + ".txt"


def _copy(source: Path, source_base: Path, destination: Path, destination_base: Path) -> None:
    """ファイルを、フォルダーを作りながらコピーする。

    コピーの元が source_base の中、先が destination_base の中にあることを、リンクと「..」を
    たどったあとで確かめる。外なら、何もコピーせず BundleError にする。部品の RECORD
    （導入したファイルの一覧）や補う文のフォルダーに、外を指す経路やリンクが紛れても、
    外のファイルを同梱せず、出力先の外へ書かない。

    Raises:
        BundleError: 元または先が、決めた場所の外にあるとき。
    """
    if not _is_inside(source, source_base):
        raise BundleError(f"コピーの元が、{source_base} の外にあります: {source}")
    if not _is_inside(destination, destination_base):
        raise BundleError(f"コピーの先が、{destination_base} の外になります: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def bundle_licenses(
    environments: Sequence[tuple[str, Path]], out_dir: Path, supplement: Path | None
) -> BundleResult:
    """Python の部品のライセンス文を、`out_dir/<名前>-<版>/` の下へ集める。

    同じ名前と版の部品が 2 つの環境にあるときは、1 度だけ集める。
    `supplement/<正規化した名前>/` に補う文があれば、部品が自分のライセンス文を持つかによらず、
    同梱する。
    自分のライセンス文も補う文も無い部品は、missing に載せる。

    Args:
        environments: (環境の呼び名, site-packages のフォルダー) の並び。
        out_dir: 集める先。
        supplement: 補う文を置いたフォルダー。無ければ None。

    Returns:
        集めた結果。

    Raises:
        BundleError: コピーの元や先が、決めた場所の外を指すとき。
    """
    result = BundleResult()
    seen: set[tuple[str, str]] = set()
    index = [
        "# Python の部品のライセンス文",
        "# 名前 版（ライセンスの表記）: ファイル（このフォルダーからの相対）",
    ]
    for label, site in environments:
        for package in collect_python(site, label):
            key = (canonical_name(package["name"]), package["version"])
            if key in seen:
                continue
            seen.add(key)
            folder = f"{package['name']}-{package['version']}"
            destination = out_dir / folder
            heading = (
                f"{package['name']} {package['version']}（{package['license'] or '表記なし'}）"
            )
            copied = []
            for relative in package["license_files"]:
                parts = relative.split("/")
                inner = "/".join(parts[1:]) if parts[0].endswith(".dist-info") else relative
                inner = _as_text_name(inner)
                _copy(site / relative, site, destination / inner, destination)
                copied.append(f"{folder}/{inner}")
            # 補う文は、部品が自分のライセンス文を持つかによらず、あれば同梱する。
            # 持たない部品の文を補うほか、部品の中に取り込まれた別の部品の文
            # （例: llama-cpp-python が組み立てた llama.cpp）を足すためにも使う。
            extra = supplement / key[0] if supplement is not None else None
            extra_files: list[Path] = []
            if extra is not None and extra.is_dir():
                extra_files = sorted(p for p in extra.rglob("*") if p.is_file())
            for source in extra_files:
                inner = _as_text_name(source.relative_to(extra).as_posix())
                _copy(source, extra, destination / inner, destination)
                copied.append(f"{folder}/{inner}")
            if extra_files:
                result.supplemented.append(package["name"])
            if copied:
                result.copied_files += len(copied)
                result.copied_packages += 1
                note = "（補う文を含む。配布元から取得）" if extra_files else ""
                index.append(f"{heading}: {', '.join(copied)}{note}")
            else:
                result.missing.append(package["name"])
                index.append(f"{heading}: （ライセンス文なし）")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "INDEX.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    return result


# --- npm の部品 --------------------------------------------------------------------------------


def collect_npm(lock_path: Path) -> list[dict[str, Any]]:
    """package-lock.json の、本番の依存を読む。開発用と、開発用で省略できる peer 依存は除く。

    Returns:
        部品ごとの辞書（名前の順）。キーは、name・version・license・source（npm のページ）。
    """
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    packages: list[dict[str, Any]] = []
    for path, entry in lock.get("packages", {}).items():
        # dev: 開発用だけ。devOptional: 開発用で、本番の部品の省略できる peer 依存でもある
        # （@types/react など。本番の npm ci --omit=dev では入らない）。どちらも本番に数えない。
        if not path or entry.get("dev") or entry.get("devOptional"):
            continue
        name = entry.get("name") or path.rsplit("node_modules/", 1)[-1]
        version = entry["version"]
        packages.append(
            {
                "name": name,
                "version": version,
                "license": entry.get("license", ""),
                "source": f"https://www.npmjs.com/package/{name}/v/{version}",
            }
        )
    return sorted(packages, key=lambda p: (p["name"], p["version"]))


# --- Ubuntu の部品 -----------------------------------------------------------------------------

_LICENSE_LINE: Final = re.compile(r"^License:\s*(\S.*?)\s*$")

# copyright の本文に出る、ライセンスの正式な名前の言い回しと、表に出す短い名前。
# 「License:」の欄に名前を書かない copyright（DEP-5 の形式でないもの）の手がかりにする。
# 本文に名前が出ることを示すだけで、部品全体のライセンスとは限らない（ほかの部品の説明や、
# ライセンスの歴史の文に出ることもある）。そのため、「非商用に限るか」の判定には使わない。
# 「GNU Lesser General Public License」は「GNU General」で始まらないため、
# GPL の言い回しに当たらない。
_TEXT_LICENSES: Final = (
    (re.compile(r"GNU\s+(?:Lesser|Library)\s+General\s+Public\s+Licen[cs]e", re.I), "LGPL"),
    (re.compile(r"GNU\s+General\s+Public\s+Licen[cs]e", re.I), "GPL"),
    (re.compile(r"GCC\s+Runtime\s+Library\s+Exception", re.I), "GCC-exception"),
    (re.compile(r"Python\s+Software\s+Foundation\s+License\s+Version\s+2", re.I), "PSF-2.0"),
)


def _text_licenses(text: str) -> list[str]:
    """copyright の本文から、決まった言い回しで書かれたライセンスの名前を、本文に出た順に返す。"""
    found: list[tuple[int, str]] = []
    for pattern, name in _TEXT_LICENSES:
        match = pattern.search(text)
        if match:
            found.append((match.start(), name))
    return [name for _, name in sorted(found)]


def _dpkg_installed(status_path: Path) -> list[tuple[str, str, str]]:
    """dpkg の状態のファイルから、導入済みの (名前, 版, 配布の区分) を読む。

    配布の区分（component）は、Section の「/」の左側。Ubuntu の配布の索引（Packages）は、main 以外の
    区分を「universe/libs」のように前に付け、main は付けない。Section が無ければ空。
    """
    installed: dict[str, tuple[str, str]] = {}
    for paragraph in status_path.read_text(encoding="utf-8", errors="replace").split("\n\n"):
        fields = dict(
            line.split(": ", 1)
            for line in paragraph.splitlines()
            if ": " in line and line[0] != " "
        )
        if fields.get("Status", "").endswith(" installed") and "Package" in fields:
            section = fields.get("Section", "")
            component = section.split("/", 1)[0] if "/" in section else ("main" if section else "")
            installed.setdefault(fields["Package"], (fields.get("Version", ""), component))
    return [(name, version, component) for name, (version, component) in sorted(installed.items())]


def collect_os(status_path: Path, doc_dir: Path) -> list[dict[str, Any]]:
    """導入済みの Ubuntu の部品と、copyright ファイルのライセンス名を読む。

    Args:
        status_path: dpkg の状態のファイル（/var/lib/dpkg/status）。
        doc_dir: copyright ファイルの置き場（/usr/share/doc）。

    Returns:
        部品ごとの辞書。キーは、name・version・component（配布の区分。main など）・
        licenses（copyright の「License:」の名前）・
        text_licenses（copyright の本文に、決まった言い回しで出るライセンスの名前。
        `_TEXT_LICENSES` の説明のとおり、手がかりで、判定には使わない）・has_copyright_file・
        noncommercial_lines（copyright の本文に、非商用に限る語を含む行。
        読んで確かめるための手がかりで、使うことを非商用に限る意味とは限らない）。
    """
    packages: list[dict[str, Any]] = []
    for name, version, component in _dpkg_installed(status_path):
        copyright_file = doc_dir / name / "copyright"
        text = ""
        if copyright_file.is_file():
            text = copyright_file.read_text(encoding="utf-8", errors="replace")
        licenses: list[str] = []
        for line in text.splitlines():
            match = _LICENSE_LINE.match(line)
            if match and match.group(1) not in licenses:
                licenses.append(match.group(1))
        packages.append(
            {
                "name": name,
                "version": version,
                "component": component,
                "licenses": licenses,
                "text_licenses": _text_licenses(text),
                "has_copyright_file": copyright_file.is_file(),
                "noncommercial_lines": [
                    line.strip()[:200] for line in text.splitlines() if _NONCOMMERCIAL.search(line)
                ],
            }
        )
    return packages


# --- uv.lock -----------------------------------------------------------------------------------

_PYPI_REGISTRY: Final = "https://pypi.org/simple"


def _source_url(package: dict[str, Any]) -> str:
    """ロックファイルの部品の配布元から、利用者が開ける入手先の URL を作る。"""
    source = package.get("source", {})
    name, version = package["name"], package["version"]
    if source.get("registry") == _PYPI_REGISTRY:
        return f"https://pypi.org/project/{name}/{version}/"
    if "registry" in source:
        return f"{source['registry']}/{canonical_name(name)}/"
    return str(source)


def lock_closure(lock_path: Path, groups: Sequence[str]) -> list[dict[str, Any]]:
    """uv.lock から、本体の依存と、選んだ依存グループの依存（その先を含む）を、すべて返す。

    環境の条件（マーカー）は評価しない。別の OS 用の版も含む。部品ごとに、マーカーなしの依存だけを
    たどって届くか（conditional が偽）、マーカーつきの依存を通らないと届かないか（真）を記録する。
    イメージに入らなくてよいのは、conditional が真の部品だけ（`missing_packages`）。

    Args:
        lock_path: uv.lock。
        groups: 含める依存グループの名前（例: interpreter・generation・conversion）。

    Returns:
        部品ごとの辞書（名前・版の順）。キーは、name・version・source（入手先の URL）・
        conditional（マーカーつきの依存を通らないと届かない）・
        markers（その部品を指す依存に付いたマーカーの文字列）。
    """
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = lock["package"]
    root = next(p for p in entries if "virtual" in p.get("source", {}))
    by_name: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        by_name.setdefault(canonical_name(entry["name"]), []).append(entry)

    starts = list(root.get("dependencies", []))
    for group in groups:
        starts.extend(root.get("dev-dependencies", {}).get(group, []))

    def candidates(reference: dict[str, Any]) -> list[dict[str, Any]]:
        found = by_name.get(canonical_name(reference["name"]), [])
        if "version" in reference:
            found = [c for c in found if c["version"] == reference["version"]]
        return [c for c in found if c is not root]

    def key_of(entry: dict[str, Any]) -> tuple[str, str]:
        return canonical_name(entry["name"]), entry["version"]

    def walk(only_unconditional: bool) -> tuple[dict[tuple[str, str], dict[str, Any]], dict]:
        """依存をたどる。only_unconditional が真なら、マーカーつきの依存はたどらない。"""
        reached: dict[tuple[str, str], dict[str, Any]] = {}
        markers: dict[tuple[str, str], set[str]] = {}
        pending = list(starts)
        while pending:
            reference = pending.pop()
            marker = reference.get("marker")
            if marker and only_unconditional:
                continue
            for candidate in candidates(reference):
                key = key_of(candidate)
                if marker:
                    markers.setdefault(key, set()).add(marker)
                if key in reached:
                    continue
                reached[key] = candidate
                pending.extend(candidate.get("dependencies", []))
        return reached, markers

    selected, markers = walk(only_unconditional=False)
    unconditional, _ = walk(only_unconditional=True)
    return [
        {
            "name": p["name"],
            "version": p["version"],
            "source": _source_url(p),
            "conditional": key not in unconditional,
            "markers": sorted(markers.get(key, set())),
        }
        for key, p in sorted(selected.items())
    ]


def missing_packages(
    closure: Sequence[dict[str, Any]], installed: Sequence[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """uv.lock の部品のうち、イメージに入っていないものを、理由で 2 つに分ける。

    Args:
        closure: lock_closure の結果。
        installed: イメージに導入された Python の部品（name・version を持つ）。

    Returns:
        (理由のあるもの, 理由の無いもの)。理由があるのは、マーカーつきの依存を通らないと届かない
        部品（別の OS 用の版など）。理由が無いのは、マーカーなしで届くのにイメージに無い部品で、
        一覧がイメージの中身を映していないことを示す。
    """
    present = {(canonical_name(p["name"]), p["version"]) for p in installed}
    missing = [p for p in closure if (canonical_name(p["name"]), p["version"]) not in present]
    expected = [p for p in missing if p["conditional"]]
    unexpected = [p for p in missing if not p["conditional"]]
    return expected, unexpected


# copyright の本文に、非商用に限る語を含む行があり、AI が行の前後を読んで確かめたものの記録。
# キーは (部品の名前, 行)。値は、読んだ結果。法的な判断ではない
# （docs/licenses.md の「部品のライセンス」）。
# 記録に無い行を持つ部品は、`find_problems` が「要確認」にする。新しい部品や、書き換わった
# copyright の行は、読んでから、ここと docs/licenses.md に足す。
REVIEWED_NONCOMMERCIAL_LINES: Final[dict[tuple[str, str], str]] = {
    (
        "debianutils",
        "allowed only for non-commercial distribution and only if you",
    ): (
        "SMAIL-GPL の第 3 条 (c) の括弧書き。ソースコードの入手先を案内して済ませる方法を、"
        "配布が非商用で、バイナリだけを受け取った場合に限る、という意味に読める。"
        "使うことを非商用に限る記述には読めない"
    ),
    (
        "libselinux1",
        'non-commercially developed program that may contain "bugs" (as that',
    ): (
        "public-domain の部分の免責の文。ソフトウェアが非商用で開発されたものだという説明に読める。"
        "使うことを非商用に限る記述には読めない"
    ),
}

# --- 問題の検査 --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Problem:
    """一覧の中の、利用者の確認が要る部品。

    Attributes:
        kind: 「非商用に限る」または「未確認」。
        area: Python・画面・OS のどれか。
        name: 部品の名前。
        version: 版。
        license: 表記。
    """

    kind: str
    area: str
    name: str
    version: str
    license: str


_IDENTIFIER: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_~-]{0,39}$")
_MAX_OS_NAMES: Final = 8
# 「License:」の値の中の、例外の句（「with Bison exception」など）。名前の式かを見る前に除く。
_EXCEPTION_CLAUSE: Final = re.compile(r"\s+with\s+[^,;()]*?\bexception\b", re.IGNORECASE)
# 本文の言い回しから見つけた名前のうち、例外の名前。
# コピーレフトの強さではなく、「例外つき」にする。
_TEXT_EXCEPTION: Final = "GCC-exception"


def _is_name_expression(value: str) -> bool:
    """copyright の「License:」の値が、ライセンスの名前の式かを返す。

    DEP-5 の形式でない copyright は、「License:」の後ろに、本文の書き出しの文を書くことがある
    （「License: Redistribution and use in source and binary forms, with or without」）。
    例外の句を除いたあと、どの部分も名前らしい（空白を含まない短いもの）ときだけ、名前の式とみなす。
    """
    tokens = [t.strip() for t in _SPLIT.split(_EXCEPTION_CLAUSE.sub("", value)) if t.strip()]
    return bool(tokens) and all(_IDENTIFIER.match(t) for t in tokens)


def _os_names(package: dict[str, Any]) -> list[str]:
    """OS の部品の、copyright のライセンス名を、表に出す短い名前の並びにする。

    copyright の「License:」の値は、式や説明の文のことがある。本文の文（`_is_name_expression` が
    偽のもの）は使わない。式を名前に分け、名前らしいもの（空白を含まない短いもの）だけを、
    出てきた順に重ねずに返す。
    """
    names: list[str] = []
    for value in package["licenses"]:
        if not _is_name_expression(value):
            continue
        for token in _SPLIT.split(value):
            token = token.strip()
            if _IDENTIFIER.match(token) and token not in names and token.lower() not in {"with"}:
                names.append(token)
    return names


def _os_license(package: dict[str, Any]) -> str:
    """OS の部品の、copyright のライセンス名を、判定に使う 1 つの式にする（全部の値を使う）。"""
    return " AND ".join(package["licenses"])


def _os_shown_license(package: dict[str, Any]) -> str:
    """OS の部品の、表のライセンスの列に出す文字。

    「License:」の名前を読み取れれば、その名前（多ければ先頭の数個と「ほか」）。読み取れなければ、
    本文の言い回しから見つけた名前に「本文から: 」を付けたもの。どちらも無ければ「（記載なし）」。
    """
    names = _os_names(package)
    if names:
        return "、".join(names[:_MAX_OS_NAMES]) + (" ほか" if len(names) > _MAX_OS_NAMES else "")
    found = package.get("text_licenses", [])
    return "本文から: " + "、".join(found) if found else "（記載なし）"


def _os_attention(package: dict[str, Any]) -> str:
    """OS の部品の、注意の欄に書く言葉（コピーレフトの強さ）。

    「License:」の名前を読み取れれば、その名前から作る。読み取れなければ、本文の言い回しから
    見つけた名前から作る（GCC の例外があれば「例外つき」）。「非商用に限るか」の判定とは別に作る。
    """
    if _os_names(package):
        return judge_license(_os_license(package)).attention
    found = package.get("text_licenses", [])
    families = [_family(name) for name in found if name != _TEXT_EXCEPTION]
    return _attention(families, has_exception=_TEXT_EXCEPTION in found)


def _os_judgement(package: dict[str, Any]) -> Judgement:
    """OS の部品の、「非商用に限るか」を判定する。

    - ライセンスの名前に、非商用に限る語があれば「はい」。
    - なければ、Ubuntu の main の部品は「いいえ」。main は、自由に再配布できる自由なソフトウェアだけ
      を入れる区分のため（https://wiki.ubuntu.com/Repositories）。copyright の名前は、Debian 独自の
      名前が多く、名前だけでは判定しきれない。
    - main 以外、または区分が分からないときは、名前だけで判定する。
    """
    by_name = judge_license(_os_license(package))
    if by_name.commercial_limit == "はい":
        return by_name
    if package.get("component") == "main":
        return Judgement("いいえ", by_name.attention)
    return by_name


def find_problems(inventory: dict[str, Any]) -> list[Problem]:
    """集めた結果から、非商用に限る部品と、ライセンスを確認できない部品を見つける。

    Args:
        inventory: python・os・npm の一覧を持つ辞書。

    Returns:
        問題の一覧。無ければ空。
    """
    problems: list[Problem] = []

    def add(area: str, package: dict[str, Any], text: str) -> None:
        verdict = judge_license(text).commercial_limit
        if verdict == "はい":
            problems.append(
                Problem("非商用に限る", area, package["name"], package["version"], text)
            )
        elif verdict == "未確認":
            problems.append(Problem("未確認", area, package["name"], package["version"], text))

    for package in inventory["python"]:
        add("Python", package, package["license"])
    for package in inventory["npm"]:
        add("画面", package, package["license"])
    for package in inventory["os"]:
        verdict = _os_judgement(package).commercial_limit
        if verdict == "はい":
            kind = "非商用に限る"
        elif verdict == "未確認" or not package.get("has_copyright_file", True):
            # copyright のファイルが無い部品は、表示の義務の文書がイメージに無い。
            # 判定とは別に見つける。
            kind = "未確認"
        else:
            continue
        problems.append(
            Problem(kind, "OS", package["name"], package["version"], _os_license(package))
        )
    for package in inventory["os"]:
        # copyright の本文に非商用に限る語がある行は、読んだ記録が無ければ要確認。
        # ライセンスの名前の判定（いいえ）や、配布の区分（main）では、通さない。
        unread = [
            line
            for line in package.get("noncommercial_lines", [])
            if (package["name"], line) not in REVIEWED_NONCOMMERCIAL_LINES
        ]
        if unread:
            problems.append(
                Problem("要確認", "OS", package["name"], package["version"], " / ".join(unread))
            )
    return problems


def basis_summary(inventory: dict[str, Any]) -> dict[str, Any]:
    """「非商用に限らない」と判定した件数を、根拠ごとに数える。

    1 つの数字にまとめると、名前で判定したものと、配布の区分（main）を根拠にしたものと、
    判定していないもの（同梱された共有ライブラリ）の違いが見えなくなる。

    Returns:
        python_by_name・npm_by_name・os_by_name（ライセンスの名前で判定した件数）、
        os_by_main（名前では判定できず、配布の区分が main であることを根拠にした件数）、
        unjudged_libraries（共有ライブラリを同梱し、そのライセンスを判定していない部品の
        (名前, 版, 個数) の並び）。
    """
    python = _merge_python(inventory["python"])

    def by_name(text: str) -> bool:
        return judge_license(text).commercial_limit == "いいえ"

    os_by_name = sum(1 for p in inventory["os"] if by_name(_os_license(p)))
    os_ok = sum(1 for p in inventory["os"] if _os_judgement(p).commercial_limit == "いいえ")
    return {
        "python_by_name": sum(1 for p in python if by_name(p["license"])),
        "npm_by_name": sum(1 for p in inventory["npm"] if by_name(p["license"])),
        "os_by_name": os_by_name,
        "os_by_main": os_ok - os_by_name,
        "unjudged_libraries": [
            (p["name"], p["version"], len(p["bundled_libraries"]))
            for p in python
            if p["bundled_libraries"]
        ],
    }


def describe_basis(summary: dict[str, Any]) -> list[str]:
    """basis_summary の結果を、一覧と check の出力に出す行（先頭に「- 」を付けた文）にする。"""
    libraries = "、".join(
        f"{name} {version}（{count} 個）" for name, version, count in summary["unjudged_libraries"]
    )
    return [
        f"名前で判定した部品: Python {summary['python_by_name']}・画面 {summary['npm_by_name']}"
        f"・Ubuntu {summary['os_by_name']}",
        f"配布の区分 main を根拠にした部品: Ubuntu {summary['os_by_main']}"
        "（ライセンスの名前だけでは判定できなかったもの）",
        f"判定していないもの（同梱された共有ライブラリ）: {libraries or 'なし'}",
    ]


# --- Markdown ----------------------------------------------------------------------------------


def _cell(text: str) -> str:
    """表のセルに入れる文字から、表を壊す文字を除く。"""
    return text.replace("|", "／").replace("\n", " ").strip()


def _row(cells: Iterable[str]) -> str:
    return "| " + " | ".join(_cell(c) for c in cells) + " |"


def _merge_python(packages: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """2 つの環境にある同じ名前・版の部品を、1 行にまとめる（環境は並べる）。"""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for package in packages:
        key = (canonical_name(package["name"]), package["version"])
        if key in merged:
            merged[key]["environments"].append(package["environment"])
        else:
            merged[key] = {**package, "environments": [package["environment"]]}
    return [merged[key] for key in sorted(merged)]


def render_components(
    inventory: dict[str, Any],
    closure: Sequence[dict[str, Any]] | None,
    collected_at: str,
    image: str,
    supplemented: Iterable[str] = (),
) -> str:
    """集めた結果から、docs/licenses-components.md の本文を作る。

    Args:
        inventory: python・os・npm の一覧を持つ辞書。
        closure: uv.lock の部品（lock_closure の結果）。入手先の表示と、
            「このイメージに入らない部品」に使う。
            None なら、入手先は PyPI のページ、入らない部品の表は空。
        collected_at: 集めた日（表示する）。
        image: 集めたイメージの識別子（表示する）。
        supplemented: 補うライセンス文を同梱した部品の名前。

    Returns:
        Markdown の文字列。
    """
    sources = {(canonical_name(p["name"]), p["version"]): p["source"] for p in (closure or [])}
    supplemented_names = {canonical_name(n) for n in supplemented}
    python = _merge_python(inventory["python"])
    problems = find_problems(inventory)
    noncommercial = [p for p in problems if p.kind == "非商用に限る"]
    unconfirmed = [p for p in problems if p.kind == "未確認"]
    unread = [p for p in problems if p.kind == "要確認"]

    lines = [
        "# 出荷物の部品のライセンスの一覧（全件）",
        "",
        "出荷するイメージに入る部品を、メタデータから機械的に集めた一覧です。**このファイルは"
        "道具（`scripts/license_inventory.py`）が作ります。手で書き換えません。** 集め直す手順は"
        "[licenses.md](licenses.md)の「一覧の更新」にあります。",
        "",
        f"- 集めた日: {collected_at}",
        f"- 集めたイメージ: {image}",
        f"- 部品の数: Python {len(python)}・画面 {len(inventory['npm'])}"
        f"・Ubuntu {len(inventory['os'])}",
        *[f"- {line}" for line in describe_basis(basis_summary(inventory))],
        f"- 非商用に限るライセンスの部品: {len(noncommercial)} 件",
        f"- ライセンスを確認できなかった部品: {len(unconfirmed)} 件",
        "- 要確認の部品（本文に非商用に類する語があり、行を読んだ記録が無いもの）: "
        f"{len(unread)} 件",
        "",
        "「非商用に限るか」は、ライセンスの名前だけで判定した結果です。「いいえ」は、名前が既知の"
        "業務で使える種類に当たり、非商用に限る語（NC・Non-Commercial・research only）を含まない"
        "ことを示します。法的な判断ではありません。",
        "",
        "## Python（イメージの 2 つの環境）",
        "",
        "環境の「サーバー」は `/opt/venv`（アプリサーバーと 2 つのワーカー）、「変換」は"
        "`/opt/conversion-venv`（翻訳モデルの変換）です。",
        "",
        "| 名前 | 版 | ライセンス（メタデータの表記） | 入手先 | 環境 | 非商用に限るか"
        " | ライセンス文の同梱 | 注意 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for package in python:
        judgement = judge_license(package["license"])
        key = (canonical_name(package["name"]), package["version"])
        count = len(package["license_files"])
        if count and key[0] in supplemented_names:
            bundled = f"あり（{count} 件）。補う文を追加で同梱"
        elif count:
            bundled = f"あり（{count} 件）"
        elif key[0] in supplemented_names:
            bundled = "部品に無い。補う文を同梱"
        else:
            bundled = "なし"
        notes = [judgement.attention] if judgement.attention else []
        if package["bundled_libraries"]:
            notes.append("共有ライブラリを同梱（下の表）")
        lines.append(
            _row(
                [
                    package["name"],
                    package["version"],
                    package["license"] or "（表記なし）",
                    sources.get(
                        key, f"https://pypi.org/project/{package['name']}/{package['version']}/"
                    ),
                    "・".join(sorted(set(package["environments"]))),
                    judgement.commercial_limit,
                    bundled,
                    "。".join(notes),
                ]
            )
        )

    lines += [
        "",
        "## 画面（npm の本番の依存）",
        "",
        "画面のビルドに取り込まれる依存です。ライセンス文は、ビルドが"
        " `licenses/frontend.txt` に書き出します。",
        "",
        "| 名前 | 版 | ライセンス | 入手先 | 非商用に限るか | 注意 |",
        "|---|---|---|---|---|---|",
    ]
    for package in inventory["npm"]:
        judgement = judge_license(package["license"])
        lines.append(
            _row(
                [
                    package["name"],
                    package["version"],
                    package["license"] or "（表記なし）",
                    package["source"],
                    judgement.commercial_limit,
                    judgement.attention,
                ]
            )
        )

    lines += [
        "",
        "## Ubuntu 24.04 の部品",
        "",
        "イメージの土台（ubuntu:24.04）と、apt で入れた部品の全件です。ライセンスは、"
        "各部品の copyright ファイル（イメージの `/usr/share/doc/<名前>/copyright`）の"
        "「License:」の名前です。名前は Debian 独自の書き方が多く、式や説明の文も混ざるため、"
        "名前らしいものだけを出します。「License:」の後ろが本文の文の値は、名前に使いません。"
        "「本文から: 」は、「License:」の名前を読み取れない部品について、copyright の本文に出る"
        "決まった言い回し（GNU General Public License・GNU Lesser General Public License・"
        "GCC Runtime Library Exception・Python Software Foundation License Version 2）から見つけた"
        "名前です。本文に名前が出ることを示すだけで、部品全体のライセンスとは限りません"
        "（ほかの部品の説明や、ライセンスの歴史の文に出ることもあります）。注意の欄は、これらの名前から"
        "作ります。「非商用に限るか」は、名前に非商用に限る語が無く、"
        "かつ配布の区分が main（自由に再配布できる自由なソフトウェアだけを入れる区分）なら"
        "「いいえ」にします。本文から見つけた名前は、この判定に使いません。",
        "",
        "### Ubuntu 24.04 の部品の一覧",
        "",
        "| 名前 | 版 | ライセンス（copyright の表記。名前らしいものだけ） | 配布の区分"
        " | 入手先 | 非商用に限るか | 注意 |",
        "|---|---|---|---|---|---|---|",
    ]
    for package in inventory["os"]:
        lines.append(
            _row(
                [
                    package["name"],
                    package["version"],
                    _os_shown_license(package),
                    package.get("component") or "（不明）",
                    f"https://packages.ubuntu.com/noble/{package['name']}",
                    _os_judgement(package).commercial_limit,
                    _os_attention(package),
                ]
            )
        )

    flagged = [p for p in inventory["os"] if p.get("noncommercial_lines")]
    lines += [
        "",
        "### copyright に「非商用」に類する語がある部品",
        "",
        "copyright の本文に、非商用に限る語を含む行がある部品です。語があることは、"
        "使うことを非商用に限るという意味とは限りません。行を読んで確かめた結果は、"
        "[licenses.md](licenses.md)にあります。",
        "",
        "| 部品 | 行 |",
        "|---|---|",
    ]
    for package in flagged:
        for line in package["noncommercial_lines"]:
            lines.append(_row([package["name"], line]))
    if not flagged:
        lines.append("| （なし） | |")

    with_libraries = [p for p in python if p["bundled_libraries"]]
    lines += [
        "",
        "## 部品に同梱された共有ライブラリ",
        "",
        "Python の部品の wheel が、自分の中に同梱している共有ライブラリです。"
        "この道具は、共有ライブラリのライセンスを判定しません（名前だけを一覧にします）。"
        "配布するときは、ここにある部品を再評価します（[licenses.md](licenses.md)）。",
        "",
        "| 部品 | 同梱の共有ライブラリ |",
        "|---|---|",
    ]
    for package in with_libraries:
        lines.append(
            _row(
                [f"{package['name']} {package['version']}", "、".join(package["bundled_libraries"])]
            )
        )

    not_installed, not_installed_without_reason = missing_packages(
        closure or [], [{"name": p["name"], "version": p["version"]} for p in python]
    )
    lines += [
        "",
        "## このイメージに入らない部品",
        "",
        "`uv.lock` にあるが、このイメージ（Linux）には入らない版です（別の OS 用の版など）。"
        "`uv.lock` のマーカー（環境の条件）を通らないと届かない部品だけが、ここに載ります。"
        "マーカーなしで届くのにイメージに無い部品は、この表に載せず、"
        "`scripts/collect-licenses.sh` が終了コード 2 で止まります。",
        "",
        "| 名前 | 版 | 入手先 | 外れる理由（`uv.lock` のマーカー） |",
        "|---|---|---|---|",
    ]
    for package in [*not_installed, *not_installed_without_reason]:
        reason = "、".join(package["markers"]) or "（マーカーなしで届く。イメージに無い理由が不明）"
        lines.append(_row([package["name"], package["version"], package["source"], reason]))
    if not not_installed and not not_installed_without_reason:
        lines.append("| （なし） | | | |")

    return "\n".join(lines) + "\n"


# --- コマンド ----------------------------------------------------------------------------------


def _environments(values: Sequence[str]) -> list[tuple[str, Path]]:
    """`呼び名=フォルダー` の並びを読む。"""
    result: list[tuple[str, Path]] = []
    for value in values:
        label, _, directory = value.partition("=")
        if not label or not directory:
            raise SystemExit(f"--environment は 呼び名=フォルダー の形で指定してください: {value}")
        result.append((label, Path(directory)))
    return result


def _read_json(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str, value: Any) -> None:
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="出荷物の部品のライセンスを集めて、一覧にする")
    commands = parser.add_subparsers(dest="command", required=True)

    python = commands.add_parser("collect-python", help="導入済みの Python の部品を読む")
    python.add_argument(
        "--environment", action="append", required=True, metavar="呼び名=フォルダー"
    )
    python.add_argument("--output", required=True)

    os_parser = commands.add_parser("collect-os", help="導入済みの Ubuntu の部品を読む")
    os_parser.add_argument("--dpkg-status", default="/var/lib/dpkg/status")
    os_parser.add_argument("--doc-dir", default="/usr/share/doc")
    os_parser.add_argument("--output", required=True)

    npm = commands.add_parser("collect-npm", help="package-lock.json の本番の依存を読む")
    npm.add_argument("--lock", required=True)
    npm.add_argument("--output", required=True)

    bundle = commands.add_parser("bundle", help="Python の部品のライセンス文を集める")
    bundle.add_argument(
        "--environment", action="append", required=True, metavar="呼び名=フォルダー"
    )
    bundle.add_argument("--output", required=True)
    bundle.add_argument("--supplement")
    bundle.add_argument(
        "--strict", action="store_true", help="ライセンス文が無い部品があれば失敗する"
    )

    for name in ("render", "check"):
        sub = commands.add_parser(name)
        sub.add_argument("--python", required=True)
        sub.add_argument("--os", required=True)
        sub.add_argument("--npm", required=True)
        sub.add_argument("--uv-lock")
        sub.add_argument("--group", action="append", default=[])
        if name == "render":
            sub.add_argument("--supplement")
            sub.add_argument("--collected-at", required=True)
            sub.add_argument("--image", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """コマンドを実行して、終了コードを返す。"""
    args = _build_parser().parse_args(argv)
    if args.command == "collect-python":
        packages: list[dict[str, Any]] = []
        for label, site in _environments(args.environment):
            packages.extend(collect_python(site, label))
        _write_json(args.output, packages)
        return 0
    if args.command == "collect-os":
        _write_json(args.output, collect_os(Path(args.dpkg_status), Path(args.doc_dir)))
        return 0
    if args.command == "collect-npm":
        _write_json(args.output, collect_npm(Path(args.lock)))
        return 0
    if args.command == "bundle":
        supplement = Path(args.supplement) if args.supplement else None
        try:
            result = bundle_licenses(_environments(args.environment), Path(args.output), supplement)
        except BundleError as error:
            sys.stderr.write(f"ライセンス文を集められません: {error}\n")
            return 1
        sys.stdout.write(
            f"ライセンス文を集めました: 部品 {result.copied_packages} 件"
            f"・ファイル {result.copied_files} 件"
            f"（補う文を使った部品 {len(result.supplemented)} 件）\n"
        )
        for name in result.missing:
            sys.stderr.write(f"ライセンス文がありません: {name}\n")
        return 1 if (args.strict and result.missing) else 0

    inventory = {
        "python": _read_json(args.python),
        "os": _read_json(args.os),
        "npm": _read_json(args.npm),
    }
    if args.command == "check":
        problems = find_problems(inventory)
        for problem in problems:
            sys.stdout.write(
                f"{problem.kind}: {problem.area} {problem.name} {problem.version}"
                f"（{problem.license or '表記なし'}）\n"
            )
        for line in describe_basis(basis_summary(inventory)):
            sys.stdout.write(f"{line}\n")
        sys.stdout.write(f"問題のある部品: {len(problems)} 件\n")
        if args.uv_lock:
            closure = lock_closure(Path(args.uv_lock), args.group)
            _, without_reason = missing_packages(closure, inventory["python"])
            for package in without_reason:
                sys.stdout.write(
                    "イメージに無い部品（マーカー以外の理由）: "
                    f"{package['name']} {package['version']}\n"
                )
            if without_reason:
                # 一覧がイメージの中身を映していない。問題の有無と別に、確認の失敗として扱う。
                return 2
        return 1 if problems else 0

    closure = lock_closure(Path(args.uv_lock), args.group) if args.uv_lock else None
    supplemented = (
        [p.name for p in Path(args.supplement).iterdir() if p.is_dir()] if args.supplement else []
    )
    sys.stdout.write(
        render_components(inventory, closure, args.collected_at, args.image, supplemented)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
