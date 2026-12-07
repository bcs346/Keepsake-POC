"""Idempotent role assignments for the Keepsakes pilot (needs RBAC Administrator on rg-keepsakes-cos-poc).

  python infra\\scripts\\rbac_assign.py          # create missing, report existing
  python infra\\scripts\\rbac_assign.py --check  # report only

Set KS_OPERATOR_OBJECT_ID to also grant a data-prep operator (a person) Blob, Search and model access.

Assignment names are uuid5(principal|role|scope), so reruns never duplicate; an assignment created
earlier by other means (different name) shows up as 409 RoleAssignmentExists and is reported as 'exists'.
"""
import os, sys, uuid, urllib.parse
sys.path.insert(0, __import__("os").path.dirname(__file__))
from azrest import call, ARM, SUB, RG, az

BASE = f"/subscriptions/{SUB}/resourceGroups/{RG}/providers"
ST = f"{BASE}/Microsoft.Storage/storageAccounts/stkeepsakescospoc"
SRCH = f"{BASE}/Microsoft.Search/searchServices/srch-keepsakes-cos-poc"
CU = f"{BASE}/Microsoft.CognitiveServices/accounts/fdry-keepsakes-cu-scus"
FD = f"{BASE}/Microsoft.CognitiveServices/accounts/fdry-keepsakes-cos-poc"

SEARCH_MI = az("search", "service", "show", "-g", RG, "-n", "srch-keepsakes-cos-poc")["identity"]["principalId"]
PROJECT_MI = "da73c724-1484-464b-93cd-263ea2bd1c3f"        # proj-keepsakes-cos-poc system identity
AGENTS_MI = az("identity", "show", "-g", RG, "-n", "id-keepsakes-agents")["principalId"]
OPERATOR = os.environ.get("KS_OPERATOR_OBJECT_ID")  # Entra object id of the data-prep operator (optional)
ANALYST_ID = "596e40ca-7c1b-44ac-94df-f8258bfdadb3"        # hosted agent keepsakes-analyst (agent identity)
VERIFIER_ID = "92aa49e1-5d05-4ffb-8144-42f1781514de"       # hosted agent keepsakes-verifier (agent identity)

SP, USER = "ServicePrincipal", "User"
ASSIGNMENTS = [
    # Foundry IQ ingestion + knowledge base (keyless)
    (SEARCH_MI, SP, "Storage Blob Data Reader", ST),
    (SEARCH_MI, SP, "Cognitive Services User", CU),
    (SEARCH_MI, SP, "Cognitive Services OpenAI User", CU),
    (SEARCH_MI, SP, "Cognitive Services OpenAI User", FD),
    # Foundry project -> knowledge base MCP
    (PROJECT_MI, SP, "Search Index Data Reader", SRCH),
    # Agents (ACA apps/jobs run as id-keepsakes-agents): read-only data access; SQL access is a contained DB user
    (AGENTS_MI, SP, "Search Index Data Reader", SRCH),
    (AGENTS_MI, SP, "Storage Blob Data Reader", ST),
    # Hosted agents (Entra agent identities; SQL access = contained DB users, agents/scripts/apply_sql.py)
    # Account-level OpenAI: gpt-6.2-sol returns empty text through the project endpoint, so agents call /openai/v1 directly
    (ANALYST_ID, SP, "Cognitive Services OpenAI User", FD),
    (VERIFIER_ID, SP, "Cognitive Services OpenAI User", FD),
    (ANALYST_ID, SP, "Search Index Data Reader", SRCH),
    # Analyst -> Verifier Invocations: no grant needed. Verified 11/21: a hosted agent identity can invoke another hosted
    # agent in the same project. (Foundry Agent Consumer isn't offered by the portal at project scope in this tenant.)
]
if OPERATOR:  # data-prep operator, Entra only
    ASSIGNMENTS += [(OPERATOR, USER, r, s) for r, s in [
        ("Storage Blob Data Contributor", ST), ("Search Service Contributor", SRCH), ("Search Index Data Contributor", SRCH),
        ("Cognitive Services OpenAI User", CU), ("Cognitive Services OpenAI User", FD), ("Cognitive Services User", CU)]]

_roles = {}


def role_id(name):
    if name not in _roles:
        f = urllib.parse.quote(f"roleName eq '{name}'")
        s, r = call("GET", f"{ARM}/subscriptions/{SUB}/providers/Microsoft.Authorization/roleDefinitions?api-version=2022-04-01&$filter={f}")
        _roles[name] = r["value"][0]["id"]
    return _roles[name]


def main(check_only=False):
    ok = True
    for pid, ptype, role, scope in ASSIGNMENTS:
        name = uuid.uuid5(uuid.NAMESPACE_URL, f"{pid}|{role}|{scope}")
        url = f"{ARM}{scope}/providers/Microsoft.Authorization/roleAssignments/{name}?api-version=2022-04-01"
        s, r = call("GET", url)
        if s == 200:
            state = "exists"
        elif check_only:
            state = "missing?"   # may exist under another name; run without --check to confirm
        else:
            s, r = call("PUT", url, {"properties": {"roleDefinitionId": role_id(role), "principalId": pid, "principalType": ptype}})
            state = "created" if s in (200, 201) else ("exists" if "RoleAssignmentExists" in str(r) else f"ERROR {s} {str(r)[:160]}")
            ok &= not state.startswith("ERROR")
        print(f"{state:8} {role:32} {scope.split('/')[-1]:24} {pid[:8]}")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main("--check" in sys.argv) else 1)
