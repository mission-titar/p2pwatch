"""Probe: the forged complete partfile's state, then resume once incoming has room."""
import json, subprocess, time
import httpx

H = "31f0552ee24210e6ce45737b621243cb"
http = httpx.Client(base_url="http://127.0.0.1:14713/api/v1", timeout=30)
http.headers["Authorization"] = "Bearer " + http.post("/auth/login?include_token=true", json={"password": "probe-api"}).json()["token"]

def look(label):
    mine = [{k: d.get(k) for k in ("status", "completed_bytes", "size_bytes")} for d in http.get("/downloads", params={"status": "all"}).json()["downloads"] if d["hash"] == H]
    shared = [s["hash"] for s in http.get("/shared").json()["shared"] if s["hash"] == H]
    print(f"{label}: downloads={json.dumps(mine)} shared={json.dumps(shared)}", flush=True)

look("before resume")
out = subprocess.run(["docker", "exec", "-u", "0", "lot5-probe-forged", "mount", "-o", "remount,size=8m", "/downloads/incoming"], capture_output=True, text=True)
print("remount", out.returncode, out.stderr.strip())
r = http.patch(f"/downloads/{H}", json={"action": "resume"}); print("resume", r.status_code, json.dumps({k: r.json().get(k) for k in ("status", "completed_bytes")}))
for i in range(6):
    time.sleep(5); look(f"after resume t+{(i+1)*5}s")
