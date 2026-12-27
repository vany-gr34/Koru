"""CP-SAT scheduler: places chunks of work into free time.

Free time already excludes rest, commitments and nights, so the solver can never plan over them.
Hard rules: no overlaps, a break between sessions, deadlines, a daily limit.
Goal: fit as much important work as possible, then keep days comfortable, then finish early.
"""

from dataclasses import dataclass, field

from ortools.sat.python import cp_model

STEP = 15  # minutes
DAY = 24 * 60 // STEP
COMFORT = 0.65  # share of the daily limit that still leaves slack


@dataclass
class Chunk:
    group: str  # chunks of one group are placed in order, and dropped from the end
    minutes: int
    first_day: int
    last_day: int
    priority: int
    window: tuple[int, int] = (0, 24 * 60)
    skip_days: set[int] = field(default_factory=set)
    one_per_day: bool = False


def subtract(gaps: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    out = []
    for a, b in gaps:
        if end <= a or b <= start:
            out.append((a, b))
            continue
        if a < start:
            out.append((a, start))
        if end < b:
            out.append((end, b))
    return out


def solve(chunks: list[Chunk], free: list[list[tuple[int, int]]], caps: list[int],
          break_minutes: int, time_limit_s: float = 3) -> list[tuple[int, int] | None]:
    """Return (day index, start minute) for each chunk, or None where it doesn't fit."""
    m = cp_model.CpModel()
    pause = -(-break_minutes // STEP)
    starts, present, intervals, gain, cost = [], [], [], [], []
    per_day: dict[int, list] = {}
    group_days: dict[tuple[str, int], list] = {}
    previous: dict[str, int] = {}

    for i, c in enumerate(chunks):
        size = -(-c.minutes // STEP)
        ranges = {}
        for d in range(max(0, c.first_day), min(c.last_day, len(free) - 1) + 1):
            if d in c.skip_days or size * STEP > caps[d]:
                continue
            fits = []
            for a, b in free[d]:
                lo = -(-max(a, c.window[0]) // STEP)
                hi = min(b, c.window[1]) // STEP - size
                if lo <= hi:
                    fits.append([d * DAY + lo, d * DAY + hi])
            if fits:
                ranges[d] = fits
        here = m.new_bool_var(f"present{i}")
        present.append(here)
        if not ranges:
            m.add(here == 0)
            starts.append(None)
        else:
            start = m.new_int_var_from_domain(
                cp_model.Domain.from_intervals([r for fits in ranges.values() for r in fits]), f"start{i}")
            starts.append(start)
            on = []
            for d, fits in ranges.items():
                flag = m.new_bool_var(f"on{i}_{d}")
                m.add_linear_expression_in_domain(
                    start, cp_model.Domain.from_intervals(fits)).only_enforce_if(flag)
                on.append(flag)
                per_day.setdefault(d, []).append(size * flag)
                if c.one_per_day:
                    group_days.setdefault((c.group, d), []).append(flag)
            m.add(sum(on) == here)
            intervals.append(m.new_optional_fixed_size_interval_var(start, size + pause, here, f"iv{i}"))
            gain.append(c.priority * size * 20_000 * here)
            cost.append(start)
        if c.group in previous:
            p = previous[c.group]
            m.add_implication(here, present[p])
            if starts[p] is not None and starts[i] is not None:
                m.add(starts[i] > starts[p]).only_enforce_if(here)
        previous[c.group] = i

    m.add_no_overlap(intervals)
    for flags in group_days.values():
        m.add_at_most_one(flags)
    for d, load in per_day.items():
        limit = caps[d] // STEP
        m.add(sum(load) <= limit)
        strain = m.new_int_var(0, limit, f"strain{d}")
        m.add(strain >= sum(load) - int(limit * COMFORT))
        cost.append(60 * strain)
    m.maximize(sum(gain) - sum(cost))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.random_seed = 1
    if solver.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [None] * len(chunks)
    out = []
    for start, here in zip(starts, present):
        if start is None or not solver.value(here):
            out.append(None)
        else:
            day, slot = divmod(solver.value(start), DAY)
            out.append((day, slot * STEP))
    return out
