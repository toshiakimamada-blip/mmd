"""ライセンスの一覧の道具のテストが使う、偽の導入済みの部品。"""

from pathlib import Path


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
