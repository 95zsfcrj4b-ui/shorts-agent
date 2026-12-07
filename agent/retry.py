"""Safe retry with exponential backoff for flaky network calls."""
from __future__ import annotations

import functools
import random
import time

import requests

from .log import get_logger

log = get_logger(__name__)

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class PermanentError(RuntimeError):
    """An error that retrying will not fix (bad key, bad request)."""


def retry(attempts: int = 4, base_delay: float = 2.0, max_delay: float = 60.0):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            for attempt in range(1, attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except PermanentError:
                    raise
                except Exception as e:  # noqa: BLE001 - we re-raise after the last attempt
                    if attempt == attempts:
                        raise
                    delay = min(max_delay, base_delay * 2 ** (attempt - 1)) * (0.8 + random.random() * 0.4)
                    log.warning("%s failed (%s: %s); retry %d/%d in %.0fs",
                                fn.__name__, type(e).__name__, e, attempt, attempts - 1, delay)
                    time.sleep(delay)
        return wrapper
    return deco


def check_response(resp: requests.Response, what: str) -> requests.Response:
    """Raise PermanentError for 4xx (except retryable ones), normal error otherwise."""
    if resp.ok:
        return resp
    body = resp.text[:300]
    if resp.status_code in RETRYABLE_STATUS:
        raise RuntimeError(f"{what}: HTTP {resp.status_code} {body}")
    raise PermanentError(f"{what}: HTTP {resp.status_code} {body}")
