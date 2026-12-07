"""Keyless credentials. Azure: the app's user-assigned managed identity. Local: your az login."""
import threading, time

from . import config

_cred = None
_lock = threading.Lock()
_tokens: dict = {}


def credential():
    global _cred
    with _lock:
        if _cred is None:
            if config.IN_AZURE:
                from azure.identity import ManagedIdentityCredential
                _cred = ManagedIdentityCredential(client_id=config.APP_CLIENT_ID)
            else:
                from azure.identity import AzureCliCredential
                _cred = AzureCliCredential(process_timeout=30)
        return _cred


def token(scope: str) -> str:
    """Cached bearer token (AzureCliCredential shells out to az on every call)."""
    with _lock:
        t = _tokens.get(scope)
        if t and t.expires_on - time.time() > 300:
            return t.token
    t = credential().get_token(scope)
    with _lock:
        _tokens[scope] = t
    return t.token
