"""End-to-end example with a local, real HTTP exchange and a simulated provider."""
from datetime import datetime
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from api import application
from dispatch import LOCAL, Outbox

BASE = int(datetime(2026, 5, 15, 10, tzinfo=LOCAL).timestamp())


def run(export: Path | None = None):
    with TemporaryDirectory() as folder:
        now = [BASE]
        box = Outbox(Path(folder) / "lab.db", lambda: now[0]).install()
        with application(box) as server:
            th = Thread(target=server.serve_forever, daemon=True)
            th.start()
            def request(body=None, path="/v1/events", expected=(200, 201)):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                try:
                    if body is None:
                        conn.request("GET", path)
                    else:
                        conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
                    response = conn.getresponse()
                    answer = json.loads(response.read())
                    if response.status not in expected:
                        raise RuntimeError((response.status, answer))
                    return answer
                finally:
                    conn.close()

            try:
                calls, replays = 0, 0
                for i in range(1, 101):
                    c = f"C-{i}"
                    if i % 10:
                        request(dict(id=f"E-G{i}", op="consent", contact=c, revision=1, allowed=True))
                        calls += 1
                    event = dict(id=f"E-M{i}", op="queue", template="pickup", contact=c,
                                 reference=f"R-{i}", due=BASE, expires=BASE+1200)
                    request(event)
                    calls += 1
                    if i % 4 == 0:
                        replays += request(event)["replay"]
                        calls += 1
                    if i % 10 and i % 10 != 1:
                        request(dict(id=f"E-P{i}", op="approve", message=f"E-M{i}"))
                        calls += 1
                    if i % 10 == 2:
                        request(dict(id=f"E-X{i}", op="consent", contact=c, revision=2, allowed=False))
                        calls += 1
                def tick(outcome):
                    return request({"outcome": outcome}, "/v1/sandbox/tick")
                tick("temporary")
                tick("permanent")
                while tick("ok")["state"] != "idle":
                    pass
                now[0] += 60
                assert tick("ok")["attempts"] == 2
                result = request(None, "/v1/counts")
                result.update({"event_posts": calls, "replays": replays, "orders": 100})
                expected = dict(accepted=69, waiting=10, blocked=10, cancelled=10, failed=1)
                assert result["by_state"] == expected and result["receipts"] == 69
                assert result["events"] == calls-replays
                if export:
                    with box.connection(write=False) as db:
                        rows = [dict(row) for row in db.execute(
                            "SELECT id,reference,state,attempts FROM message ORDER BY CAST(substr(reference,3) AS INTEGER)")]
                        audit = db.execute("SELECT target,at,action FROM audit ORDER BY seq").fetchall()
                        for row in rows:
                            row["history"] = [[x["at"]-BASE,x["action"]] for x in audit if x["target"] == row["id"]]
                    export.parent.mkdir(parents=True, exist_ok=True)
                    snapshot = json.dumps({"summary": result, "rows": rows}, indent=2, sort_keys=True)
                    export.write_text("const RUN = " + snapshot + ";\n", encoding="utf-8", newline="\n")
                return result
            finally:
                server.shutdown()
                th.join(5)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true", help="rebuild the static sandbox record")
    dest = Path(__file__).parent / "docs" / "run.js" if parser.parse_args().export else None
    print(json.dumps(run(dest), ensure_ascii=False, indent=2, sort_keys=True))
