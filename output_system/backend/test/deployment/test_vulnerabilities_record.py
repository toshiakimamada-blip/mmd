"""既知の脆弱性の確認の記録（docs/vulnerabilities.md）のテスト。

記録は、scripts/check-vulnerabilities.sh --record が末尾へ追記する。追記した直後の「対応」の列には
要記入の印が入る。既知の脆弱性がある版は、更新するか、使い続ける理由を記録する決まりのため、
印が残っていない（すべての指摘に、対応が書かれている）ことを確かめる。
"""

import re
from pathlib import Path

import pytest
from vulnerability_report_loader import tool

RECORD_FILE = Path(__file__).resolve().parents[3] / "docs" / "vulnerabilities.md"
HEADING = re.compile(r"^## (\d{4}-\d{2}-\d{2} \d{2}:\d{2} JST) 確認（(.+)）$")


@pytest.fixture(scope="module")
def text() -> str:
    return RECORD_FILE.read_text(encoding="utf-8")


def split_records(text: str) -> list[tuple[str, str]]:
    """記録を、(見出し, 本文) に分ける。日時つきの見出し（## ...）から次の見出しまで。"""
    records: list[tuple[str, str]] = []
    heading = None
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if heading is not None:
                records.append((heading, "\n".join(body)))
            heading, body = line, []
        elif heading is not None:
            body.append(line)
    if heading is not None:
        records.append((heading, "\n".join(body)))
    return [(h, b) for h, b in records if HEADING.match(h)]


def shipped_rows(body: str) -> list[list[str]]:
    """記録の「出荷物」の表の、指摘の行を、セルの一覧にして返す。"""
    section = body.split("### 出荷物", 1)[1].split("### 参考", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith("| 部品"):
            continue
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        rows.append(cells)
    return rows


def test_should_have_at_least_one_dated_record(text: str):
    """
    【テスト対象】docs/vulnerabilities.md
    【期待結果】「## 日時 JST 確認（ラベル）」の見出しの記録が、1 つ以上ある
    """
    assert len(split_records(text)) >= 1


def test_should_not_leave_the_unfilled_marker(text: str):
    """
    【テスト対象】docs/vulnerabilities.md の「対応」の列
    【期待結果】追記した直後の要記入の印（check-vulnerabilities.sh が入れる）が、残っていないこと。
                既知の脆弱性がある版は、更新したか、使い続ける理由を書く
    """
    assert tool.ACTION_PLACEHOLDER not in text


def test_should_explain_the_action_for_every_shipped_finding(text: str):
    """
    【テスト対象】各記録の「出荷物」の表
    【期待結果】指摘の行ごとに、「対応」の列（最後の列）が、空でなく、十分な長さの説明であること。
                「使い続ける」ときの理由を含む
    """
    rows = [row for _, body in split_records(text) for row in shipped_rows(body)]

    assert rows, "出荷物の指摘の行が、1 つもありません（実装時の記録が消えています）"
    for row in rows:
        assert len(row) == 6, row
        assert len(row[-1]) >= 20, f"{row[0]} の対応が短すぎます: {row[-1]!r}"


def test_should_keep_the_latest_record_free_of_unresolved_findings(text: str):
    """
    【テスト対象】最後の記録（最新の確認）
    【期待結果】出荷物の件数と、表の行数が一致すること（件数の欄が正しいこと）
    """
    _, body = split_records(text)[-1]
    counted = re.search(r"出荷物 (\d+) 件（", body)

    assert counted is not None
    assert int(counted.group(1)) == len(shipped_rows(body))
