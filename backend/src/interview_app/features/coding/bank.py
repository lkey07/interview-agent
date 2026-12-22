"""Hidden tests of the live-coding problems, and solutions that prove the tests are right.

The sandbox worker copies this file alone, so it only uses the standard library. What the candidate reads and
hears about each problem is in ``interview_core.live_problems``, under the same ids.
"""

import heapq
from bisect import bisect_right
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass

VERSION = 4


@dataclass(frozen=True)
class JudgedProblem:
    function: str
    solve: Callable
    # A correct but slow way: the large tests have to stop it.
    slow: Callable
    # (group, arguments): 'basic', 'large', or the id of an edge case in interview_core.live_problems.
    tests: Callable[[], list[tuple[str, list]]]


# --- repeat-payments


def _repeats(payments, gap):
    last, found = {}, []
    for position, code in enumerate(payments):
        if code in last and position - last[code] <= gap and code not in found:
            found.append(code)
        last[code] = position
    return found


def _repeats_slow(payments, gap):
    found = []
    for position, code in enumerate(payments):
        for earlier in range(max(0, position - gap), position):
            if payments[earlier] == code and code not in found:
                found.append(code)
    return found


def _repeats_tests():
    return [
        ("basic", [["A", "B", "A", "C", "B", "A"], 2]),
        ("basic", [["X", "Y", "Z"], 5]),
        ("basic", [["T1", "T2", "T2", "T3", "T1"], 4]),
        ("basic", [["K", "K"], 1]),
        ("empty", [[], 3]),
        ("many-times", [["A", "A", "B", "A", "B", "A"], 2]),
        ("far-then-near", [["A", "B", "C", "D", "A", "E", "A"], 2]),
        ("large", [[f"P{i}" for i in range(20000)], 10000]),
        ("large", [[f"P{i % 15000}" for i in range(24000)], 9000]),
    ]


# --- busiest-hours


def _busiest(visits, hours):
    if hours > len(visits):
        return -1
    total = best = sum(visits[:hours])
    start = 0
    for end in range(hours, len(visits)):
        total += visits[end] - visits[end - hours]
        if total > best:
            best, start = total, end - hours + 1
    return start


def _busiest_slow(visits, hours):
    best, start = -1, -1
    for i in range(len(visits) - hours + 1):
        total = sum(visits[i:i + hours])
        if total > best:
            best, start = total, i
    return start


def _busiest_tests():
    return [
        ("basic", [[3, 1, 4, 1, 5, 9, 2], 3]),
        ("basic", [[10, 2, 3], 1]),
        ("basic", [[1, 2, 3, 4], 2]),
        ("basic", [[7, 8, 1, 1, 1], 2]),
        ("tie", [[2, 5, 1, 5, 2, 5], 2]),
        ("tie", [[0, 0, 0, 0], 2]),
        ("too-long", [[4, 4], 3]),
        ("whole-day", [[4, 6, 1], 3]),
        ("large", [[(i * 37) % 101 for i in range(100000)], 50000]),
        ("large", [[(i * 53) % 97 for i in range(90000)], 45000]),
    ]


# --- price-on-date


def _prices(changes, days):
    starts = [day for day, _ in changes]
    result = []
    for day in days:
        index = bisect_right(starts, day)
        result.append(changes[index - 1][1] if index else -1)
    return result


def _prices_slow(changes, days):
    result = []
    for day in days:
        price = -1
        for start, value in changes:
            if start <= day:
                price = value
        result.append(price)
    return result


def _prices_tests():
    return [
        ("basic", [[[1, 100], [5, 120], [10, 90]], [7, 3, 12]]),
        ("basic", [[[2, 50]], [9, 4]]),
        ("basic", [[[1, 10], [2, 20], [3, 30]], [100, 100]]),
        ("same-day", [[[1, 100], [5, 120]], [5, 1]]),
        ("before-first", [[[4, 70], [8, 60]], [3, 9]]),
        ("no-changes", [[], [1, 2]]),
        ("large", [[[i * 2, i % 977] for i in range(20000)], [(i * 7919) % 41000 for i in range(20000)]]),
    ]


# --- closing-tags


def _wrong_tag(tags):
    open_tags = []
    for position, tag in enumerate(tags):
        if not tag.startswith("/"):
            open_tags.append(tag)
        elif not open_tags or open_tags.pop() != tag[1:]:
            return position
    return len(tags) if open_tags else -1


def _wrong_tag_slow(tags):
    closed = [False] * len(tags)
    for position, tag in enumerate(tags):
        if not tag.startswith("/"):
            continue
        for earlier in range(position - 1, -1, -1):
            if not tags[earlier].startswith("/") and not closed[earlier]:
                if tags[earlier] != tag[1:]:
                    return position
                closed[earlier] = True
                break
        else:
            return position
    return -1 if all(closed[i] for i, tag in enumerate(tags) if not tag.startswith("/")) else len(tags)


def _wrong_tag_tests():
    return [
        ("basic", [["b", "i", "/b", "/i"]]),
        ("basic", [["b", "i", "/i", "/b"]]),
        ("basic", [["p", "/p", "p", "b", "/b", "/p"]]),
        ("basic", [["b", "b", "/b", "/b"]]),
        ("unclosed", [["b", "i", "/i"]]),
        ("unclosed", [["p"]]),
        ("close-first", [["/b", "b"]]),
        ("close-first", [["b", "/b", "/b"]]),
        ("empty", [[]]),
        ("large", [["a"] * 20000 + ["/a"] * 20000]),
        ("large", [["a", "b"] * 9000 + ["/b", "/a"] * 9000 + ["/c"]]),
    ]


# --- rate-limit


def _accepted(calls, limit, window):
    recent, result = defaultdict(deque), []
    for second, user in calls:
        times = recent[user]
        while times and second - times[0] >= window:
            times.popleft()
        if len(times) < limit:
            times.append(second)
            result.append(True)
        else:
            result.append(False)
    return result


def _accepted_slow(calls, limit, window):
    accepted, result = [], []
    for second, user in calls:
        used = 0
        for earlier, who in accepted:
            if who == user and second - earlier < window:
                used += 1
        result.append(used < limit)
        if used < limit:
            accepted.append((second, user))
    return result


def _accepted_tests():
    return [
        ("basic", [[[1, "an"], [3, "an"], [5, "an"], [11, "an"], [12, "an"]], 2, 10]),
        ("basic", [[[0, "an"], [100, "an"], [200, "an"]], 1, 10]),
        ("basic", [[[1, "an"], [2, "an"], [3, "an"], [4, "an"]], 3, 60]),
        ("two-users", [[[1, "an"], [2, "binh"], [3, "an"], [4, "binh"]], 1, 10]),
        ("same-second", [[[7, "an"], [7, "an"], [7, "an"], [17, "an"]], 2, 10]),
        ("rejected", [[[0, "an"], [6, "an"], [10, "an"], [16, "an"], [20, "an"]], 1, 10]),
        ("large", [[[i, f"u{i % 5}"] for i in range(20000)], 3000, 15000]),
        ("large", [[[i // 2, "an"] for i in range(20000)], 20000, 50000]),
    ]


# --- server-load


def _peak(jobs):
    changes = sorted([(start, cpu) for start, _, cpu in jobs] + [(end, -cpu) for _, end, cpu in jobs])
    now = best = 0
    for _, change in changes:
        now += change
        best = max(best, now)
    return best


def _peak_slow(jobs):
    best = 0
    for start, _, _ in jobs:
        best = max(best, sum(cpu for begin, end, cpu in jobs if begin <= start < end))
    return best


def _peak_tests():
    return [
        ("basic", [[[1, 5, 30], [3, 8, 50], [9, 12, 60]]]),
        ("basic", [[[2, 4, 10]]]),
        ("basic", [[[10, 20, 5], [1, 30, 7], [12, 15, 9], [25, 28, 40]]]),
        ("touching", [[[1, 5, 30], [5, 9, 40]]]),
        ("touching", [[[5, 9, 40], [1, 5, 60], [2, 3, 1]]]),
        ("empty", [[]]),
        ("same-start", [[[3, 4, 10], [3, 9, 20], [3, 5, 30]]]),
        ("large", [[[(i * 7919) % 50000, (i * 7919) % 50000 + 1 + i % 900, 1 + i % 50] for i in range(20000)]]),
    ]


# --- team-workload


def _teams(managers, tasks):
    totals, waiting = list(tasks), Counter(manager for manager in managers if manager >= 0)
    ready = [person for person in range(len(managers)) if not waiting[person]]
    while ready:
        person = ready.pop()
        manager = managers[person]
        if manager >= 0:
            totals[manager] += totals[person]
            waiting[manager] -= 1
            if not waiting[manager]:
                ready.append(manager)
    return totals


def _teams_slow(managers, tasks):
    totals = [0] * len(tasks)
    for person, count in enumerate(tasks):
        above = person
        while above >= 0:
            totals[above] += count
            above = managers[above]
    return totals


def _teams_tests():
    return [
        ("basic", [[-1, 0, 0, 1], [2, 3, 1, 4]]),
        ("basic", [[-1], [5]]),
        ("basic", [[-1, 0, 1, 1, 0], [1, 1, 1, 1, 1]]),
        ("manager-later", [[2, 0, -1], [1, 2, 3]]),
        ("manager-later", [[3, 3, 0, -1], [4, 1, 6, 2]]),
        ("many-roots", [[-1, 0, -1, 2], [1, 2, 3, 4]]),
        ("deep-chain", [[-1, *range(1999)], [1] * 2000]),
        ("large", [[-1, *range(29999)], [i % 7 for i in range(30000)]]),
    ]


# --- charging-stations


def _farthest(grid):
    rows, columns = len(grid), len(grid[0])
    steps = {(r, c): 0 for r in range(rows) for c in range(columns) if grid[r][c] == "C"}
    queue = deque(steps)
    while queue:
        r, c = queue.popleft()
        for cell in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if (0 <= cell[0] < rows and 0 <= cell[1] < columns and cell not in steps
                    and grid[cell[0]][cell[1]] != "#"):
                steps[cell] = steps[r, c] + 1
                queue.append(cell)
    if len(steps) < sum(row.count(".") + row.count("C") for row in grid):
        return -1
    return max(steps.values(), default=0)


def _farthest_slow(grid):
    rows, columns = len(grid), len(grid[0])

    def nearest(start):
        seen, queue = {start: 0}, deque([start])
        while queue:
            r, c = queue.popleft()
            if grid[r][c] == "C":
                return seen[r, c]
            for cell in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if (0 <= cell[0] < rows and 0 <= cell[1] < columns and cell not in seen
                        and grid[cell[0]][cell[1]] != "#"):
                    seen[cell] = seen[r, c] + 1
                    queue.append(cell)
        return -1

    found = [nearest((r, c)) for r in range(rows) for c in range(columns) if grid[r][c] == "."]
    return -1 if -1 in found else max(found, default=0)


def _farthest_tests():
    return [
        ("basic", [["C..", ".#.", "..."]]),
        ("basic", [["C...."]]),
        ("basic", [["..C", "...", "..."]]),
        ("several-chargers", [["C....C"]]),
        ("several-chargers", [["C...", "....", "...C"]]),
        ("blocked", [["C.#.", "..#."]]),
        ("no-charger", [["...", ".#."]]),
        ("only-chargers", [["CC", "#C"]]),
        ("large", [["C" + "." * 139, *["." * 140] * 139]]),
        ("large", [["." * 130 if row % 2 == 0 else ("#" * 129 + "." if row % 4 == 1 else "." + "#" * 129)
                    for row in range(60)] + ["C" + "." * 129]]),
    ]


# --- night-shifts


def _bonus(bonuses, rest):
    best = [0] * (len(bonuses) + 1)
    for night, bonus in enumerate(bonuses):
        best[night + 1] = max(best[night], bonus + best[max(0, night - rest)])
    return best[-1]


def _bonus_slow(bonuses, rest):
    def from_night(night):
        if night >= len(bonuses):
            return 0
        return max(from_night(night + 1), bonuses[night] + from_night(night + rest + 1))
    return from_night(0)


def _bonus_tests():
    return [
        ("basic", [[5, 1, 2, 6, 3], 1]),
        ("basic", [[4, 9, 4], 1]),
        ("basic", [[8, 1, 1, 8, 1, 1, 8], 2]),
        ("basic", [[3, 10, 3, 1, 7], 2]),
        ("rest-zero", [[1, 2, 3], 0]),
        ("rest-long", [[4, 7, 5], 10]),
        ("empty", [[], 1]),
        ("large", [[(i * 37) % 101 for i in range(200)], 1]),
        ("large", [[(i * 53) % 997 for i in range(30000)], 2]),
    ]


# --- cold-chain


def _stable(temps, spread):
    low, high = deque(), deque()
    start = best = 0
    for end, temp in enumerate(temps):
        while low and temps[low[-1]] >= temp:
            low.pop()
        while high and temps[high[-1]] <= temp:
            high.pop()
        low.append(end)
        high.append(end)
        while temps[high[0]] - temps[low[0]] > spread:
            start += 1
            if low[0] < start:
                low.popleft()
            if high[0] < start:
                high.popleft()
        best = max(best, end - start + 1)
    return best


def _stable_slow(temps, spread):
    best = 0
    for start in range(len(temps)):
        low = high = temps[start]
        for end in range(start, len(temps)):
            low, high = min(low, temps[end]), max(high, temps[end])
            if high - low > spread:
                break
            best = max(best, end - start + 1)
    return best


def _stable_tests():
    return [
        ("basic", [[4, 6, 5, 9, 8, 7, 10], 3]),
        ("basic", [[1, 9, 1, 9], 2]),
        ("basic", [[2, 3, 4, 5, 6, 7], 2]),
        ("basic", [[5, 5, 1, 2, 3, 2, 9, 8], 2]),
        ("negative", [[-5, -3, -4, 2, 1], 2]),
        ("negative", [[-1, 0, 1, 0, -1], 2]),
        ("spread-zero", [[3, 3, 3, 2, 2], 0]),
        ("empty", [[], 4]),
        ("large", [[(i * 7) % 5 for i in range(20000)], 5]),
        ("large", [[i // 20 for i in range(30000)], 600]),
    ]


# --- release-plan


def _release(minutes, needs):
    after, waiting = defaultdict(list), [0] * len(minutes)
    for first, then in needs:
        after[first].append(then)
        waiting[then] += 1
    begin = [0] * len(minutes)
    ready = [task for task in range(len(minutes)) if not waiting[task]]
    done = finish = 0
    while ready:
        task = ready.pop()
        done += 1
        end = begin[task] + minutes[task]
        finish = max(finish, end)
        for then in after[task]:
            begin[then] = max(begin[then], end)
            waiting[then] -= 1
            if not waiting[then]:
                ready.append(then)
    return finish if done == len(minutes) else -1


def _release_slow(minutes, needs):
    before = defaultdict(list)
    for first, then in needs:
        before[then].append(first)

    def finish(task, path):
        if task in path:
            return -1
        ends = [finish(first, path | {task}) for first in before[task]]
        return -1 if -1 in ends else minutes[task] + max(ends, default=0)

    ends = [finish(task, frozenset()) for task in range(len(minutes))]
    return -1 if -1 in ends else max(ends, default=0)


def _release_tests():
    layers = 60
    return [
        ("basic", [[3, 2, 4, 1], [[0, 2], [1, 2], [2, 3]]]),
        ("basic", [[5, 1], [[0, 1]]]),
        ("basic", [[2, 2, 2, 9], [[0, 1], [1, 2]]]),
        ("cycle", [[1, 2, 3], [[0, 1], [1, 2], [2, 0]]]),
        ("cycle", [[4, 1, 1], [[1, 2], [2, 1]]]),
        ("no-needs", [[4, 9, 2], []]),
        ("repeated-needs", [[1, 2, 3], [[0, 1], [0, 1], [1, 2]]]),
        ("large", [[1 + i % 3 for i in range(layers * 2)],
                   [[2 * i + a, 2 * i + 2 + b] for i in range(layers - 1) for a in (0, 1) for b in (0, 1)]]),
        ("large", [[1] * 20000, [[i, i + 1] for i in range(19999)]]),
    ]


# --- support-desk


def _wait(tickets, agents):
    free, longest = [0] * agents, 0
    for arrive, minutes in tickets:
        begin = max(arrive, free[0])
        longest = max(longest, begin - arrive)
        heapq.heapreplace(free, begin + minutes)
    return longest


def _wait_slow(tickets, agents):
    free, longest = [0] * agents, 0
    for arrive, minutes in tickets:
        agent = 0
        for other in range(agents):
            if free[other] < free[agent]:
                agent = other
        begin = max(arrive, free[agent])
        longest = max(longest, begin - arrive)
        free[agent] = begin + minutes
    return longest


def _wait_tests():
    return [
        ("basic", [[[0, 5], [1, 3], [2, 4], [3, 2]], 2]),
        ("basic", [[[0, 10], [1, 10], [2, 10]], 1]),
        ("basic", [[[0, 4], [0, 4], [0, 4], [0, 4]], 2]),
        ("long-pause", [[[0, 3], [100, 5], [101, 2]], 1]),
        ("more-agents", [[[0, 9], [1, 9], [2, 9]], 5]),
        ("empty", [[], 3]),
        ("large", [[[i // 4, 1000 + (i * 7919) % 5000] for i in range(20000)], 2000]),
    ]


PROBLEMS = {
    "repeat-payments": JudgedProblem("repeated_payments", _repeats, _repeats_slow, _repeats_tests),
    "busiest-hours": JudgedProblem("busiest_start", _busiest, _busiest_slow, _busiest_tests),
    "price-on-date": JudgedProblem("prices_on", _prices, _prices_slow, _prices_tests),
    "closing-tags": JudgedProblem("first_wrong_tag", _wrong_tag, _wrong_tag_slow, _wrong_tag_tests),
    "rate-limit": JudgedProblem("accepted_calls", _accepted, _accepted_slow, _accepted_tests),
    "server-load": JudgedProblem("peak_load", _peak, _peak_slow, _peak_tests),
    "team-workload": JudgedProblem("team_totals", _teams, _teams_slow, _teams_tests),
    "charging-stations": JudgedProblem("farthest_from_charger", _farthest, _farthest_slow, _farthest_tests),
    "night-shifts": JudgedProblem("best_bonus", _bonus, _bonus_slow, _bonus_tests),
    "cold-chain": JudgedProblem("longest_stable", _stable, _stable_slow, _stable_tests),
    "release-plan": JudgedProblem("shortest_release", _release, _release_slow, _release_tests),
    "support-desk": JudgedProblem("longest_wait", _wait, _wait_slow, _wait_tests),
}
