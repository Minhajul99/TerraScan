"""Request rate per user (spec §12)."""

from terrascan.api.limits import RateLimiter


def test_each_user_has_their_own_allowance_that_refills() -> None:
    now = [0.0]
    limiter = RateLimiter(3, clock=lambda: now[0])
    assert [limiter.allow("a") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("b")
    now[0] = 59.9
    assert not limiter.allow("a")
    now[0] = 60.1
    assert limiter.allow("a")


def test_users_who_left_are_forgotten() -> None:
    now = [0.0]
    limiter = RateLimiter(3, clock=lambda: now[0])
    for n in range(5000):
        limiter.allow(f"user-{n}")
    now[0] = 1000.0
    for _ in range(2):
        limiter.allow("a")
    assert len(limiter) == 1
