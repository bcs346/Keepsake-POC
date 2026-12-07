import json, os, sys, time, urllib.request

import pytest

os.environ.setdefault("KS_DEV_USER", "contract-test@keepsakes.invalid")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

TEST_USER = os.environ["KS_DEV_USER"]
APPI_APP_ID = os.environ.get("KS_APPI_APP_ID", "4c902af1-43d9-4fcd-844f-453679e6620b")


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from api.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def feed(client):
    r = client.get("/api/feed")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="session")
def cards(feed):
    return [c for g in feed["groups"].values() for c in g]


@pytest.fixture(scope="session")
def gap_card(cards):
    gp = [c for c in cards if c["method"] == "gap_to_peer" and c.get("trace_id")]  # traced: verdicts annotate its run
    assert gp, "no gap_to_peer insight in the feed"
    return gp[0]


@pytest.fixture(scope="session")
def annotations():
    """feedback_id -> trace_id, collected by the write tests and checked in App Insights at the end."""
    return {}


def appi(query):
    from azure.identity import AzureCliCredential
    for attempt in range(3):  # az CLI token calls fail now and then ("Failed to invoke the Azure CLI")
        try:
            tok = AzureCliCredential(process_timeout=30).get_token("https://api.applicationinsights.io/.default").token
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5)
    req = urllib.request.Request(f"https://api.applicationinsights.io/v1/apps/{APPI_APP_ID}/query",
                                 data=json.dumps({"query": query}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    t = json.load(urllib.request.urlopen(req, timeout=60))["tables"][0]
    cols = [c["name"] for c in t["columns"]]
    return [dict(zip(cols, r)) for r in t["rows"]]


def read_sql(sql, params=()):
    """Read-back with the app's own rights (keepsakes_app can SELECT pilot.*)."""
    from api import sql as appsql
    return appsql.dicts("app", sql, params)


def wait_for(fn, timeout, every=2.0):
    end = time.time() + timeout
    while True:
        v = fn()
        if v or time.time() > end:
            return v
        time.sleep(every)
