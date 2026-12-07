"""Thumbnail proxy: thumbs/<256|512>/<year>/<SKU>.webp from Blob, read with the app's identity (Storage Blob Data Reader)."""
import re, threading, time
from collections import OrderedDict

from fastapi import HTTPException

from . import config, identity

_client = None
_lock = threading.Lock()
_cache: OrderedDict = OrderedDict()  # key -> bytes, or the time a miss was seen
CACHE_MAX = 800  # ~10 KB each
MISS_TTL_S = 600  # a missing photo is asked for again after 10 min, so later Blob fills show without a restart


def _container():
    global _client
    with _lock:
        if _client is None:
            from azure.storage.blob import BlobServiceClient
            _client = BlobServiceClient(config.BLOB_ACCOUNT_URL, credential=identity.credential()).get_container_client(
                config.THUMBS_CONTAINER)
        return _client


def get(size: str, year: str, sku: str) -> bytes:
    if size not in ("256", "512") or not re.fullmatch(r"20\d\d", year) or not re.fullmatch(r"[A-Za-z0-9]{3,16}", sku):
        raise HTTPException(404, detail={"code": "not_found", "message": "No such thumbnail."})
    key = f"{size}/{year}/{sku.upper()}.webp"
    with _lock:
        if key in _cache:
            data = _cache[key]
            if isinstance(data, bytes):
                _cache.move_to_end(key)
                return data
            if time.monotonic() - data < MISS_TTL_S:
                _cache.move_to_end(key)
                raise HTTPException(404, detail={"code": "not_found", "message": "No thumbnail for this SKU."})
            del _cache[key]
    from azure.core.exceptions import ResourceNotFoundError
    try:
        data = _container().download_blob(key, timeout=20).readall()
    except ResourceNotFoundError:
        data = None
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, detail={"code": "thumb_failed", "message": type(e).__name__}) from None
    with _lock:
        _cache[key] = data if data is not None else time.monotonic()
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    if data is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "No thumbnail for this SKU."})
    return data
