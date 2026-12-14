"""Probe: cancel a download, add it again, cancel one already gone, on a real amuled."""
import json, subprocess, sys, time
import httpx

BASE = "http://127.0.0.1:14711/api/v1"
CONTAINER = "lot5-probe-amuled"
LINK_700 = "ed2k://|file|probe.bin|734003200|0123456789ABCDEF0123456789ABCDEF|/"
HASH_700 = "0123456789abcdef0123456789abcdef"
EMPTY = "31d6cfe0d16ae931b73c59d7e0c089c0"
LINK_EMPTY = f"ed2k://|file|empty.bin|0|{EMPTY.upper()}|/"

def token(http):
    r = http.post("/auth/login?include_token=true", json={"password": "probe-api"})
    r.raise_for_status()
    return r.json()["data"]["token"] if "data" in r.json() else r.json()["token"]

def listed(http, h):
    rows = http.get("/downloads", params={"status": "all"}).json()
    rows = rows.get("data", rows) if isinstance(rows, dict) else rows
    rows = rows if isinstance(rows, list) else rows.get("downloads", [])
    return [ {k: r.get(k) for k in ("hash", "status", "completed_bytes", "size_bytes")} for r in rows if r.get("hash", "").lower() == h]

def shared(http, h):
    body = http.get("/shared").json()
    rows = body.get("data", body) if isinstance(body, dict) else body
    rows = rows if isinstance(rows, list) else []
    return [r.get("hash") for r in rows if r.get("hash", "").lower() == h]

def step(label, value):
    print(f"{label}: {json.dumps(value)}")

def sh(*argv):
    out = subprocess.run(["docker", "exec", "-u", "0", CONTAINER, *argv], capture_output=True, text=True)
    return (out.returncode, out.stdout.strip(), out.stderr.strip())

with httpx.Client(base_url=BASE, timeout=30) as http:
    tok = token(http)
    http.headers["Authorization"] = f"Bearer {tok}"
    print("== cancel, then re-add")
    r = http.post("/downloads", json={"links": [LINK_700]}); step("add", [r.status_code, r.json()])
    time.sleep(3); step("listed after add", listed(http, HASH_700))
    r = http.delete(f"/downloads/{HASH_700}"); step("delete", [r.status_code, r.text[:200]])
    time.sleep(3); step("listed after delete", listed(http, HASH_700))
    r = http.post("/downloads", json={"links": [LINK_700]}); step("re-add", [r.status_code, r.json()])
    time.sleep(3); step("listed after re-add", listed(http, HASH_700))
    r = http.delete(f"/downloads/{HASH_700}"); step("delete again", [r.status_code])
    r = http.delete(f"/downloads/{HASH_700}"); step("delete absent", [r.status_code, r.text[:200]])
