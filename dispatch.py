"""Transactional outbox for a local teaching lab. No communication leaves the host."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
from time import time
from typing import Callable

LOCAL = timezone(timedelta(hours=-6))  # Business hours in a fixed offset.
OPEN, CLOSE = 8, 20
TEMPLATES = {
    "pickup": "La orden {reference} está lista para recoger.",
    "appointment": "Revisa la cita registrada con el folio {reference}.",
    "delivery": "Hay una actualización de entrega para el folio {reference}.",
}
KEYS = {
    "consent": {"id", "op", "contact", "revision", "allowed"},
    "queue": {"id", "op", "contact", "reference", "template", "due", "expires"},
    "approve": {"id", "op", "message"},
    "cancel": {"id", "op", "message"},
}
ACTIVE = ("waiting", "ready", "retry")


class Invalid(ValueError):
    """Malformed input. No state change."""


class Conflict(ValueError):
    """An idempotency key or a business key was reused inconsistently."""


class Missing(LookupError):
    """Referenced message does not exist."""


def token(value: object, prefix: str) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(prefix + r"-[A-Z0-9]{1,16}", value))


def validate(data: dict) -> None:
    if not isinstance(data, dict) or not isinstance(data.get("op"), str):
        raise Invalid("expected an event object")
    op = data["op"]
    if op not in KEYS or set(data) != KEYS[op] or not token(data.get("id"), "E"):
        raise Invalid("invalid event keys or event ID")
    if op in ("approve", "cancel"):
        if not token(data["message"], "E"):
            raise Invalid("message must be a queue event ID")
        return
    if not token(data["contact"], "C"):
        raise Invalid("use an anonymous contact ID")
    if op == "consent":
        if type(data["revision"]) is not int or not 1 <= data["revision"] <= 2_147_483_647:
            raise Invalid("expected a positive integer revision")
        if type(data["allowed"]) is not bool:
            raise Invalid("expected a boolean permission")
        return
    if not token(data["reference"], "R") or data["template"] not in tuple(TEMPLATES):
        raise Invalid("invalid reference or template")
    a, b = data["due"], data["expires"]
    if type(a) is not int or type(b) is not int or not 0 <= a < b < 4_102_444_800:
        raise Invalid("expected integer epoch seconds with due < expires before 2100")
    if b - a > 7 * 86400:
        raise Invalid("lifetime cannot exceed seven days")


def is_open(now: int) -> bool:
    return OPEN <= datetime.fromtimestamp(now, LOCAL).hour < CLOSE


@dataclass(frozen=True)
class Outbox:
    path: Path
    clock: Callable[[], float] = time

    def install(self):
        with self.connection(write=False) as db:
            db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        return self

    @contextmanager
    def connection(self, write=True):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=12)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def log(db, at, target, action):
        db.execute("INSERT INTO audit(at,target,action) VALUES(?,?,?)", (at, target, action))

    @staticmethod
    def get(db, key):
        row = db.execute("SELECT * FROM message WHERE id=?", (key,)).fetchone()
        if not row:
            raise Missing("unknown queue event")
        return dict(row)

    @staticmethod
    def allowed(db, contact):
        row = db.execute("SELECT allowed FROM permission WHERE contact=?", (contact,)).fetchone()
        return bool(row and row[0])

    def process(self, data):
        validate(data)
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        with self.connection() as db:
            at = int(self.clock())
            prev = db.execute("SELECT canonical,response FROM event WHERE id=?", (data["id"],)).fetchone()
            if prev:
                if canonical != prev["canonical"]:
                    raise Conflict("same event ID, different content")
                return dict(json.loads(prev["response"]), replay=True)
            if data["op"] == "consent":
                result = self.consent(db, at, data)
            elif data["op"] == "queue":
                result = self.queue(db, at, data)
            else:
                result = self.change(db, at, data)
            db.execute("INSERT INTO event VALUES(?,?,?,?)",
                       (data["id"], canonical, json.dumps(result), at))
            return dict(result, replay=False)

    def consent(self, db, at, e):
        contact, rev, choice = e["contact"], e["revision"], e["allowed"]
        old = db.execute("SELECT * FROM permission WHERE contact=?", (contact,)).fetchone()
        if old and old["revision"] >= rev:
            if old["revision"] == rev and bool(old["allowed"]) != choice:
                raise Conflict("permission revision has two values")
            self.log(db, at, contact, "stale_permission")
            return {"state": "ignored", "cancelled": 0}
        db.execute("INSERT INTO permission VALUES(?,?,?) ON CONFLICT(contact) DO UPDATE SET "
                   "allowed=excluded.allowed,revision=excluded.revision", (contact, rev, choice))
        self.log(db, at, contact, "grant" if choice else "revoke")
        cancelled = 0
        if not choice:
            cur = db.execute("SELECT id FROM message WHERE contact=? AND state IN (?,?,?)",
                             (contact, *ACTIVE))
            for row in cur.fetchall():
                self.transition(db, at, row["id"], "cancelled", "revoked")
                cancelled += 1
        return {"state": "granted" if choice else "revoked", "cancelled": cancelled}

    def queue(self, db, at, e):
        old = db.execute("SELECT id FROM message WHERE contact=? AND reference=? AND template=?",
                         (e["contact"], e["reference"], e["template"])).fetchone()
        if old:
            raise Conflict("reference and template already registered for contact")
        state = "waiting" if self.allowed(db, e["contact"]) else "blocked"
        if e["expires"] <= at:
            state = "expired"
        db.execute("INSERT INTO message(id,contact,reference,template,state,due,expires) "
                   "VALUES (?,?,?,?,?,?,?)", (e["id"], e["contact"], e["reference"],
                                               e["template"], state, e["due"], e["expires"]))
        self.log(db, at, e["id"], state)
        return {"message": e["id"], "state": state}

    def transition(self, db, at, key, state, reason=None):
        db.execute("UPDATE message SET state=? WHERE id=?", (state, key))
        self.log(db, at, key, reason or state)

    def change(self, db, at, e):
        key = e["message"]
        old = self.get(db, key)
        state = old["state"]
        if state not in ACTIVE:
            raise Conflict("terminal state")
        if at >= old["expires"]:
            state = "expired"
        elif e["op"] == "cancel":
            state = "cancelled"
        elif state != "waiting":
            raise Conflict("approval is only valid for a waiting message")
        else:
            state = "ready" if self.allowed(db, old["contact"]) else "blocked"
        self.transition(db, at, key, state)
        return {"message": key, "state": state}

    def tick(self, outcome="ok"):
        """Attempt one eligible item. Record the local receipt inside this transaction."""
        if outcome not in ("ok", "temporary", "permanent"):
            raise Invalid("unknown sandbox outcome")
        with self.connection() as db:
            at = int(self.clock())
            expired = db.execute("SELECT id FROM message WHERE state IN (?,?,?) AND expires<=?",
                                 (*ACTIVE, at)).fetchall()
            for item in expired:
                self.transition(db, at, item["id"], "expired")
            if not is_open(at):
                return {"state": "quiet", "expired": len(expired)}
            row = db.execute("SELECT * FROM message WHERE state IN ('ready','retry') AND due<=? "
                             "ORDER BY due,id LIMIT 1", (at,)).fetchone()
            if not row:
                return {"state": "idle", "expired": len(expired)}
            key = row["id"]
            if not self.allowed(db, row["contact"]):
                self.transition(db, at, key, "blocked")
                return {"state": "blocked", "message": key}
            attempts = row["attempts"] + 1
            db.execute("UPDATE message SET attempts=? WHERE id=?", (attempts, key))
            if outcome == "ok":
                db.execute("INSERT INTO receipt VALUES(?,?)", (key, at))
                state = "accepted"
            elif outcome == "temporary" and attempts < 3:
                next_due = at + 60 * (2 ** (attempts - 1))
                state = "retry" if next_due < row["expires"] else "expired"
                if state == "retry":
                    db.execute("UPDATE message SET due=? WHERE id=?", (next_due, key))
            else:
                state = "failed"
            self.transition(db, at, key, state)
            return {"message": key, "state": state, "attempts": attempts}

    def status(self, key):
        with self.connection(write=False) as db:
            row = self.get(db, key)
            row["preview"] = TEMPLATES[row["template"]].format(reference=row["reference"])
            return row

    def stats(self):
        with self.connection(write=False) as db:
            db.execute("BEGIN")
            counts = dict(db.execute("SELECT state,COUNT(*) FROM message GROUP BY state"))
            return {"by_state": counts, "receipts": db.execute("SELECT COUNT(*) FROM receipt").fetchone()[0],
                    "events": db.execute("SELECT COUNT(*) FROM event").fetchone()[0],
                    "external_messages": 0}
