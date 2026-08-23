from app.platform.rate_limit import SlidingWindowRateLimiter


def test_sliding_window_blocks_requests_above_limit() -> None:
    limiter = SlidingWindowRateLimiter()
    assert limiter.allow("student-a", limit=2, window_seconds=60, now=100)[0]
    assert limiter.allow("student-a", limit=2, window_seconds=60, now=101)[0]
    allowed, retry_after = limiter.allow("student-a", limit=2, window_seconds=60, now=102)
    assert not allowed
    assert retry_after > 0


def test_sliding_window_allows_request_after_expiry() -> None:
    limiter = SlidingWindowRateLimiter()
    assert limiter.allow("student-a", limit=1, window_seconds=60, now=100)[0]
    assert limiter.allow("student-a", limit=1, window_seconds=60, now=160)[0]
