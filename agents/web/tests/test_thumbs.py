"""Thumbnail proxy cache. Offline: Blob is faked."""
import pytest
from fastapi import HTTPException

from api import thumbs


class _Blob:
    def __init__(self, data): self.data = data
    def readall(self): return self.data


@pytest.fixture
def blob(monkeypatch):
    from azure.core.exceptions import ResourceNotFoundError
    store, calls, clock = {}, [], [1000.0]

    class Container:
        def download_blob(self, key, timeout=None):
            calls.append(key)
            if key not in store:
                raise ResourceNotFoundError("missing")
            return _Blob(store[key])

    monkeypatch.setattr(thumbs, "_container", lambda: Container())
    monkeypatch.setattr(thumbs, "_cache", thumbs.OrderedDict())
    monkeypatch.setattr(thumbs.time, "monotonic", lambda: clock[0])
    return store, calls, clock


def _missing(*a):
    with pytest.raises(HTTPException) as e:
        thumbs.get(*a)
    assert e.value.status_code == 404


def test_a_miss_is_retried_after_the_ttl_so_a_later_blob_fill_shows(blob):
    store, calls, clock = blob
    _missing("256", "2026", "QXI1656")
    _missing("256", "2026", "QXI1656")
    assert len(calls) == 1  # inside the TTL the miss is served from cache
    store["256/2026/QXI1656.webp"] = b"img"
    clock[0] += thumbs.MISS_TTL_S + 1
    assert thumbs.get("256", "2026", "QXI1656") == b"img"
    assert thumbs.get("256", "2026", "qxi1656") == b"img"
    assert len(calls) == 2  # hits stay cached for good


def test_a_miss_that_is_still_missing_after_the_ttl_is_cached_again(blob):
    store, calls, clock = blob
    _missing("512", "2025", "QXD6633")
    clock[0] += thumbs.MISS_TTL_S + 1
    _missing("512", "2025", "QXD6633")
    _missing("512", "2025", "QXD6633")
    assert len(calls) == 2
