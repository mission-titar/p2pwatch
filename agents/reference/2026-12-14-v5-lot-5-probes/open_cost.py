import sqlite3, sys, time
from urllib.parse import quote
path = sys.argv[1]
uri = f"file:{quote(path)}?mode=ro"
times = []
for _ in range(50):
    t = time.perf_counter()
    c = sqlite3.connect(uri, uri=True)
    c.execute("PRAGMA query_only=ON"); c.execute("PRAGMA temp_store=FILE")
    c.execute("SELECT count(*) FROM sqlite_schema").fetchone()
    c.close()
    times.append(time.perf_counter() - t)
times.sort()
print(f"median {times[25]*1000:.2f} ms, max {times[-1]*1000:.2f} ms")
