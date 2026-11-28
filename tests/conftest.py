from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ("parity", "latex", "editors")


def local_only(exc) -> bool:
    if not isinstance(exc, FileNotFoundError):
        return False
    text = str(exc)
    return any(str(ROOT / d) in text or f"/{d}/" in text for d in LOCAL)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    outcome = yield
    if outcome.excinfo and local_only(outcome.excinfo[1]):
        outcome.force_exception(pytest.skip.Exception("needs local-only files", _use_item_location=True))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    outcome = yield
    if outcome.excinfo and local_only(outcome.excinfo[1]):
        outcome.force_exception(pytest.skip.Exception("needs local-only files", _use_item_location=True))
