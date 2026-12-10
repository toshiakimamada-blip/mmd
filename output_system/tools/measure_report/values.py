"""ログの値の読み取りと、表に出す文字列の整え方。

ログの値は、型が決めた形とは限らない（壊れた行、桁数の多い整数、真偽値など）。
読み取りの関数は、形に合わない値を None にして、集計を止めない。
"""

import math
from datetime import datetime, timedelta, timezone

NO_VALUE = "—"


def number(value: object) -> float | None:
    """ログの値が有限な数ならその値、そうでなければ None。真偽値は数として扱わない。"""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        # 桁数の多い整数（400 桁など）は、float に直せず OverflowError になる。値なしとして扱う。
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def text(value: object) -> str | None:
    """ログの値が文字列ならその値、そうでなければ None。"""
    return value if isinstance(value, str) else None


def moment(value: object) -> float | None:
    """ログの日時（UTC のミリ秒までの文字列。例: 2026-11-18T01:00:00.000Z）を、エポック秒にする。

    形に合わない値は None。
    """
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def percentile(values: list[float], rank_percent: int) -> float | None:
    """最近順位法のパーセンタイル。小さい順に並べた ceil(rank/100 × 件数) 番目の値。

    整数だけで切り上げる（小数の掛け算の誤差で、順位が 1 つずれるのを防ぐ）。値が無ければ None。
    """
    if not values:
        return None
    ordered = sorted(values)
    rank = -(-rank_percent * len(ordered) // 100)
    return ordered[max(rank, 1) - 1]


def seconds_text(milliseconds: float | None) -> str:
    """ミリ秒を、秒の文字列（小数 2 桁）にする。値が無ければ「—」。"""
    return NO_VALUE if milliseconds is None else f"{milliseconds / 1000:.2f}"


def megabytes_text(value: float | None) -> str:
    """MB の値を、小数 1 桁の文字列にする。値が無ければ「—」。"""
    return NO_VALUE if value is None else f"{value:.1f}"


def seconds_value_text(seconds: float | None) -> str:
    """秒の値を、小数 2 桁の文字列にする。値が無ければ「—」。"""
    return NO_VALUE if seconds is None else f"{seconds:.2f}"


def duration_text(seconds: float | None) -> str:
    """秒を、読みやすい長さにする。1 分未満は「45.0 秒」、それ以上は「1 時間 2 分 3 秒」。

    値が無ければ「—」。負の値は、符号を付けて同じ形にする。
    """
    if seconds is None:
        return NO_VALUE
    sign = "−" if seconds < 0 else ""
    seconds = abs(seconds)
    if seconds < 60:
        return f"{sign}{seconds:.1f} 秒"
    whole = round(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{hours} 時間")
    if minutes or hours:
        parts.append(f"{minutes} 分")
    if secs or not parts:
        parts.append(f"{secs} 秒")
    return sign + " ".join(parts)


JST = timezone(timedelta(hours=9))


def jst_text(epoch_seconds: float | None) -> str:
    """エポック秒を、日本時間の「2026-12-07 14:05:09（JST）」にする。値が無ければ「—」。"""
    if epoch_seconds is None:
        return NO_VALUE
    return datetime.fromtimestamp(epoch_seconds, tz=JST).strftime("%Y-%m-%d %H:%M:%S（JST）")


def elapsed_text(epoch_seconds: float | None, origin_seconds: float | None) -> str:
    """起点（会議の開始）からの経過時間を「1:23:45」（時:分:秒）にする。値が無ければ「—」。"""
    if epoch_seconds is None or origin_seconds is None:
        return NO_VALUE
    sign = "−" if epoch_seconds < origin_seconds else ""
    whole = round(abs(epoch_seconds - origin_seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{sign}{hours}:{minutes:02d}:{secs:02d}"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    """Markdown の表の行を作る。"""
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines
