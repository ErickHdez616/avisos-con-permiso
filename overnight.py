"""Rerun manually on a persistent local database. No scheduler or real delivery."""
from datetime import datetime, timedelta
import argparse
from pathlib import Path
import json

from dispatch import LOCAL, Outbox, is_open

def exercise(folder):
    folder.mkdir(exist_ok=True, parents=True)
    state = folder / "trial.json"
    db_path = folder / "trial.db"
    now = datetime.now(LOCAL)
    first = not state.exists()
    if first:
        if db_path.exists():
            raise SystemExit("Select a new folder, or restore the trial metadata.")
        if is_open(int(now.timestamp())):
            raise SystemExit("Start outside 08:00–20:00 UTC−06, then rerun during the next open window.")
        shift = now.replace(hour=8, minute=0, second=0, microsecond=0)
        if shift < now:
            shift += timedelta(days=1)
        conf = {"start": int(now.timestamp()), "window": int(shift.timestamp())}
        state.write_text(json.dumps(conf), encoding="utf-8")
    elif not db_path.exists():
        raise SystemExit("The original database is missing.")
    conf = json.loads(state.read_text(encoding="utf-8"))
    box = Outbox(db_path).install()
    start, window = conf["start"], conf["window"]
    if int(now.timestamp()) >= window + 12 * 3600:
        raise SystemExit("Test window ended. Start with a new folder after closing.")
    events = []
    for who in ("A", "B", "C"):
        events.append(dict(id="E-G"+who, op="consent", contact="C-"+who, allowed=True, revision=1))
        events.append(dict(id="E-M"+who, op="queue", contact="C-"+who, template="pickup",
                           reference="R-"+who, due=start, expires=window + 12*3600))
        if who != "C":
            events.append(dict(id="E-P"+who, op="approve", message="E-M"+who))
    events.append(dict(id="E-RB", op="consent", contact="C-B", allowed=False, revision=2))
    replays = sum(box.process(e)["replay"] for e in events)
    outcome = box.tick()
    followup = box.tick()
    stats = box.stats()
    expected = int(int(now.timestamp()) >= window)
    assert stats["events"] == len(events)
    assert replays == (0 if first else len(events))
    assert box.status("E-MA")["state"] == ("accepted" if expected else "ready")
    assert box.status("E-MB")["state"] == "cancelled"
    assert box.status("E-MC")["state"] == "waiting"
    assert stats["receipts"] == expected and stats["external_messages"] == 0
    assert followup["state"] in ("idle", "quiet")
    report = {"observed": now.isoformat(timespec="seconds"),
              "elapsed_seconds": int(now.timestamp())-start, "replays": replays,
              "next_window": datetime.fromtimestamp(window, LOCAL).isoformat(),
              "tick": outcome["state"], **stats}
    with (folder / "observations.jsonl").open("a", encoding="utf-8") as out:
        print(json.dumps(report, sort_keys=True), file=out)
    return report

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="New private folder, then the same one on every check.")
    print(json.dumps(exercise(parser.parse_args().folder), indent=2))
