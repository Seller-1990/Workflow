"""Process completion, cancellation and deadlines with a deterministic clock."""

from types import SimpleNamespace

import pytest

from executors.base import BaseExecutor


@pytest.mark.parametrize("exit_at, expected", [(0.72, (True, False)), (0.9, (False, False))])
def test_wait_checks_exit_during_last_timeout_interval(monkeypatch, exit_at, expected):
    elapsed = []
    clock = SimpleNamespace(monotonic=lambda: sum(elapsed))
    monkeypatch.setattr("executors.base.time", clock)
    proc = SimpleNamespace(poll=lambda: 0 if sum(elapsed) >= exit_at else None)
    cancel = SimpleNamespace(wait=elapsed.append)

    assert BaseExecutor.wait_with_cancel(proc, 0.75, cancel) == expected
    assert sum(elapsed[:-1]) < exit_at
    assert sum(elapsed) == pytest.approx(0.75)


def test_short_script_exits_without_a_half_second_delay():
    elapsed = []
    proc = SimpleNamespace(poll=lambda: 0 if sum(elapsed) >= 0.025 else None)
    cancel = SimpleNamespace(wait=elapsed.append)
    assert BaseExecutor.wait_with_cancel(proc, 0, cancel) == (True, False)
    assert 0.025 <= sum(elapsed) < 0.05


def test_long_script_backs_off_and_still_accepts_cancellation():
    elapsed = []

    def cancel_late(interval):
        elapsed.append(interval)
        return sum(elapsed) >= 2

    proc = SimpleNamespace(poll=lambda: None)
    cancel = SimpleNamespace(wait=cancel_late)
    assert BaseExecutor.wait_with_cancel(proc, 0, cancel, check_interval=0.25) == (True, True)
    assert elapsed[-1] == max(elapsed) == 0.25
