"""Who is signed in. Container Apps Easy Auth injects X-MS-CLIENT-PRINCIPAL-NAME and X-MS-CLIENT-PRINCIPAL (base64 JSON)
and strips any client-sent copies. api/access.py decides whether those headers are trusted and who gets in, and puts the
user on request.state.user; routes read it through require_user."""
import base64, json

from fastapi import HTTPException, Request

from . import config

_OID = "http://schemas.microsoft.com/identity/claims/objectidentifier"
_NAME = ("name", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name")
_UPN = ("preferred_username", "upn", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/upn",
        "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress", "email")
_GROUPS = ("groups", "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups")


def _claims(b64: str) -> tuple[dict, list[str], bool]:
    """(first value per claim type, group ids, groups overage flag)."""
    try:
        data = json.loads(base64.b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-8"))
    except Exception:
        return {}, [], False
    out, groups, overage = {}, [], False
    for c in data.get("claims") or []:
        typ, val = c.get("typ"), c.get("val")
        if typ in _GROUPS and val:
            groups.append(str(val))
        elif (typ == "_claim_names" and "groups" in str(val)) or typ == "hasgroups":
            overage = True
        out.setdefault(typ, val)
    out["_auth_typ"] = data.get("auth_typ")
    return out, groups, overage


def easyauth_principal(request: Request) -> dict | None:
    """The Easy Auth identity from the request headers, or None. Only call when the headers are trusted (access.headers_trusted)."""
    h = request.headers
    name_hdr = h.get("x-ms-client-principal-name")
    raw = h.get("x-ms-client-principal")
    if not (name_hdr or raw):
        return None
    c, groups, overage = _claims(raw) if raw else ({}, [], False)
    upn = next((c[k] for k in _UPN if c.get(k)), None) or name_hdr
    return {"upn": (upn or "").lower(), "name": next((c[k] for k in _NAME if c.get(k)), None) or name_hdr,
            "oid": c.get(_OID) or c.get("oid") or h.get("x-ms-client-principal-id"), "source": "easyauth",
            "idp": c.get("_auth_typ") or h.get("x-ms-client-principal-idp"), "groups": groups, "groups_overage": overage}


def principal(request: Request) -> dict | None:
    return getattr(request.state, "user", None)


def require_user(request: Request) -> dict:
    p = principal(request)
    if not p or not p.get("upn"):
        raise HTTPException(401, detail={"code": "not_signed_in", "message": "Sign in to use Keepsake IQ."})
    return p


def clean_role(role):
    """Self-picked role from the client. Unknown values are refused rather than stored."""
    if role in (None, ""):
        return None
    if role not in config.ROLE_IDS:
        raise HTTPException(422, detail={"code": "bad_role", "message": f"user_role must be one of {sorted(config.ROLE_IDS)}"})
    return role


def clean_role_other(role, text):
    """The tester's own words for "Other". Kept only with user_role 'other'; trimmed, single line."""
    t = " ".join(str(text or "").split())
    if role != "other" or not t:
        return None
    if len(t) > config.ROLE_OTHER_MAX:
        raise HTTPException(422, detail={"code": "role_other_too_long",
                                         "message": f"Keep the role under {config.ROLE_OTHER_MAX} characters."})
    return t
