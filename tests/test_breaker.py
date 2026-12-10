"""Unit testlar: CircuitBreaker klassi izolyatsiyada (tarmoq, baza yo'q)."""
import time
from main import CircuitBreaker

def test_opens_after_max_failures():
    cb = CircuitBreaker(max_failures=3, reset_seconds=60)
    for _ in range(3):
        assert cb.allow()
        cb.failure()
    assert cb.state == "OPEN"
    assert not cb.allow()                 # ochiq uzgich so'rovni o'tkazmaydi

def test_half_open_then_closed_on_success():
    cb = CircuitBreaker(max_failures=1, reset_seconds=0.05)
    cb.failure()
    assert not cb.allow()
    time.sleep(0.06)
    assert cb.allow() and cb.state == "HALF_OPEN"
    cb.success()
    assert cb.state == "CLOSED"

def test_half_open_failure_reopens():
    cb = CircuitBreaker(max_failures=5, reset_seconds=0.05)
    for _ in range(5):
        cb.failure()
    time.sleep(0.06)
    assert cb.allow()
    cb.failure()                          # sinov so'rovi ham xato -> darhol yana OPEN
    assert cb.state == "OPEN"
