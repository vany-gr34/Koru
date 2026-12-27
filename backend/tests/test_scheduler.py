import time

from app.scheduler import Chunk, solve, subtract


def test_subtract():
    assert subtract([(0, 100)], 20, 30) == [(0, 20), (30, 100)]
    assert subtract([(0, 100)], 0, 100) == []
    assert subtract([(0, 100)], 100, 120) == [(0, 100)]


def test_work_is_spread_instead_of_filling_one_day():
    free = [[(480, 1260)]] * 5
    spots = solve([Chunk("a", 90, 0, 4, 3) for _ in range(8)], free, [480] * 5, 15)
    per_day = [sum(1 for s in spots if s[0] == d) for d in range(5)]
    assert None not in spots and max(per_day) <= 4


def test_a_heavy_month_is_planned_quickly():
    free = [[(480, 750), (810, 1170)]] * 42
    chunks = [Chunk(f"t{i}", 90, 0, 6 + i * 3, 1 + i % 5) for i in range(12) for _ in range(8)]
    began = time.monotonic()
    spots = solve(chunks, free, [480] * 42, 15)
    assert time.monotonic() - began < 8
    assert sum(s is not None for s in spots) > 80
