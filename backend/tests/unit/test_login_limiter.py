from app.services.auth import LoginRateLimiter


def test_attempts_are_limited_per_account_and_address():
    limiter = LoginRateLimiter(limit=3, ip_limit=100)

    results = [limiter.allow("odalys@example.test", "198.51.100.7") for _ in range(4)]

    assert results == [True, True, True, False]
    assert limiter.allow("ODALYS@example.test ", "198.51.100.7") is False
    assert limiter.allow("odalys@example.test", "198.51.100.8") is True
    assert limiter.allow("imre@example.test", "198.51.100.7") is True


def test_one_address_cannot_try_a_password_against_many_accounts():
    limiter = LoginRateLimiter(limit=5, ip_limit=4)

    results = [limiter.allow(f"user{n}@example.test", "198.51.100.7") for n in range(6)]

    assert results == [True, True, True, True, False, False]
    assert limiter.allow("user9@example.test", "198.51.100.8") is True


def test_a_refused_attempt_does_not_extend_the_wait(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("app.services.auth.time.monotonic", lambda: clock[0])
    limiter = LoginRateLimiter(limit=2, ip_limit=100, window_seconds=60)
    assert [limiter.allow("a@example.test", "ip") for _ in range(3)] == [True, True, False]

    clock[0] = 59.0
    still_refused = limiter.allow("a@example.test", "ip")
    clock[0] = 61.0
    allowed_again = limiter.allow("a@example.test", "ip")

    assert (still_refused, allowed_again) == (False, True)


def test_old_keys_are_forgotten_so_memory_does_not_grow_without_bound(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("app.services.auth.time.monotonic", lambda: clock[0])
    monkeypatch.setattr(LoginRateLimiter, "SWEEP_ABOVE", 50)
    limiter = LoginRateLimiter(limit=5, ip_limit=5, window_seconds=60)
    for n in range(200):
        limiter.allow("victim@example.test", f"203.0.113.{n}")
    grown = len(limiter._attempts)

    clock[0] = 120.0
    limiter.allow("victim@example.test", "198.51.100.1")

    assert grown >= 200
    assert len(limiter._attempts) == 2  # this attempt's pair and its address
