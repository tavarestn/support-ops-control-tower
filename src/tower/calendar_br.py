"""Brazilian national business-day calendar, for response deadlines.

Fixed national holidays plus the movable ones derived from Easter (Carnival Monday and Tuesday,
Good Friday, Corpus Christi). Carnival and Corpus Christi are optional points for many employers
but banks close, so they are treated as non-business days here.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

FIXED = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)]


def easter(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


@lru_cache(maxsize=None)
def holidays(year: int) -> frozenset[date]:
    e = easter(year)
    movable = {e - timedelta(days=48), e - timedelta(days=47), e - timedelta(days=2), e + timedelta(days=60)}
    return frozenset({date(year, m, d) for m, d in FIXED} | movable)


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def add_business_days(start: date, n: int) -> date:
    """Deadline n business days after start (start itself is not counted)."""
    d, left = start, n
    while left > 0:
        d += timedelta(days=1)
        if is_business_day(d):
            left -= 1
    return d


def business_days_between(a: date, b: date) -> int:
    if b <= a:
        return 0
    return sum(is_business_day(a + timedelta(days=i)) for i in range(1, (b - a).days + 1))
