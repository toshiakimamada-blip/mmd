"""測定の道具のテストの準備。

集計コマンドと、報告書を作る部品（tools/measure_report）は、アプリのパッケージの外にある。
テストが取り込めるよう、tools/ を、モジュールを探す場所の末尾へ足す。
"""

import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[3] / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.append(str(TOOLS_DIR))
