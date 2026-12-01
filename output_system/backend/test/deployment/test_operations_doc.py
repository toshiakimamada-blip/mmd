"""運用の手順書（docs/operations.md）が、AI に会議の内容を読ませない形になっているかのテスト。

導入と更新は、AI が行う。AI が読んだ内容は、外部の AI サービスへ送られる。会議のタイトルは、
会議の内容にあたる。手順書は、会議の一覧の API を使うとき、件数や状態だけを出す形にし、
タイトルを AI へ見せない。失われる会議は、会議番号と開始日時（tools/update_backup.py が出す）で
伝え、利用者が「会議の一覧」の画面で探す。
"""

import re
from pathlib import Path

import pytest

DOC = Path(__file__).resolve().parents[3] / "docs" / "operations.md"


@pytest.fixture(scope="module")
def lines() -> list[str]:
    return DOC.read_text(encoding="utf-8").splitlines()


def fenced_blocks(lines: list[str]) -> list[str]:
    """``` で囲まれた部分を、ブロックごとの本文にして返す。"""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if line.strip().startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append(current)
                current = None
        elif current is not None:
            current.append(line)
    return ["\n".join(block) for block in blocks]


def test_should_only_count_meetings_when_the_list_api_is_called(lines: list[str]):
    """
    【テスト対象】手順書の、会議の一覧の API（/api/meetings）を呼ぶコマンド
    【期待結果】コードのブロックと、表の中のコマンドは、どれも `python3` で、件数や状態だけを
                出す形で、`title` を出力しない。素の `curl ... /api/meetings`
                （タイトルが画面に出る）は無い
    """
    commands = [block for block in fenced_blocks(lines) if "api/meetings" in block]
    commands += [line for line in lines if "curl" in line and "api/meetings" in line]

    assert commands, "会議の一覧の API を呼ぶコマンドが、手順書にありません"
    for command in commands:
        assert "python3" in command, command
        assert "title" not in command.lower(), command


def test_should_not_tell_the_ai_to_look_up_titles(lines: list[str]):
    """
    【テスト対象】失われる会議を利用者へ伝える手順
    【期待結果】タイトルを引く・伝える指示が無い。タイトルを AI に読ませないことが、明記されている
    """
    text = "\n".join(lines)

    for phrase in ("タイトルは、会議の一覧の API", "会議番号で引", "開始日時・タイトル"):
        assert phrase not in text, phrase
    assert re.search(r"タイトルは.{0,20}AI.{0,10}(読ませ|見せ)", text)
