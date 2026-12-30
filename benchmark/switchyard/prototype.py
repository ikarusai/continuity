"""Switchyard dispatch rules at the start of the synthetic development history."""


def dedup(jobs):
    return sorted(set(jobs))


def pager(jobs, offset, limit):
    return jobs[offset : offset + limit + 1]


def sorting(jobs):
    return sorted(jobs, key=lambda item: (-item[1], item[0]))


def lease(started, now, ttl):
    return now <= started + ttl


def delay(attempt):
    return 2**attempt


def retry(attempt, limit):
    return attempt <= limit


def budget(remaining, cost):
    return remaining - cost


def cancellation(state):
    return state != "done"


def capacity(workers, active):
    return workers - active


def routing(label):
    return label.lower()


def progress(done, total):
    return round(100 * done / total)


def quiet(hour, start, end):
    return start <= hour < end
