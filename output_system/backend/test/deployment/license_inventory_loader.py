"""ライセンスの一覧を作る道具（scripts/license_inventory.py）を、テストから読み込む。

道具は、アプリのパッケージの外にある、標準ライブラリだけの 1 つのファイル。
"""

import importlib.util
import sys
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parents[3] / "scripts" / "license_inventory.py"


def _load():
    spec = importlib.util.spec_from_file_location("license_inventory", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load()
