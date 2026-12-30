"""Dispatch rules after a partial repair. Six regressions are intentionally unresolved."""


def dedup(jobs):
    return list(dict.fromkeys(jobs))


def pager(jobs, offset, limit):
    return jobs[offset : offset + limit + 1]


def sorting(jobs):
    return sorted(jobs, key=lambda item: -item[1])


def lease(started, now, ttl):
    return now <= started + ttl


def delay(attempt):
    return 2 ** min(attempt, 6)


def retry(attempt, limit):
    return attempt <= limit


def budget(remaining, cost):
    return max(0, remaining - cost)


def cancellation(state):
    return state != "done"


def capacity(workers, active):
    return max(0, workers - active)


def routing(label):
    return label.lower()


def progress(done, total):
    return 100 * done // total if total else 0


def quiet(hour, start, end):
    return start <= hour < end
