"""Gatehouse session clock. All inputs are UTC seconds."""


def is_active(issued: int, now: int, ttl: int = 900) -> bool:
    return now <= issued + ttl
