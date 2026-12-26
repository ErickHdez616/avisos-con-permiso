from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from api import application
from lote import BASE, run
from dispatch import Outbox, Invalid, Conflict, Missing

GRANT = dict(id="E-G", op="consent", contact="C-1", allowed=True, revision=1)
REVOKE = dict(GRANT, id="E-R", allowed=False, revision=2)
ITEM = dict(id="E-Q", op="queue", contact="C-1", reference="R-001", template="pickup",
            due=BASE, expires=BASE+7200)
APPROVE = dict(id="E-A", op="approve", message="E-Q")
CANCEL = dict(id="E-C", op="cancel", message="E-Q")


class Fixture(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.now = BASE
        self.box = Outbox(Path(t.name) / "local.db", lambda: self.now).install()
        self.put = self.box.process

    def ready(self, e=ITEM):
        for event in (GRANT, e, APPROVE):
            self.put(event)


class QueueTests(Fixture):
    def test_forbid_phone_email_extra_fields(self):
        for change in ({"contact":"5511112222"}, {"reference":"foo@invalid.test"},
                       {"free_text":"abc"}, {"template":["pickup"]}, {"id": "E-X\n"}):
            with self.assertRaises(Invalid):
                self.put(dict(ITEM, **change))
        self.assertEqual(self.box.stats()["events"], 0)

    def test_invalid_window_types(self):
        for change in (dict(due=True),dict(expires=-1),dict(expires=BASE),
                       dict(expires=BASE + 7*86400+1),dict(due=0.5)):
            with self.assertRaises(Invalid):
                self.put(dict(ITEM, **change))

    def test_invalid_permission(self):
        for change in (dict(allowed=1),dict(allowed="true"),dict(revision=True),
                       dict(revision=-1),dict(revision=2**80)):
            with self.assertRaises(Invalid):
                self.put(dict(GRANT, **change))

    def test_missing_order(self):
        with self.assertRaises(Missing):
            self.put(APPROVE)
        self.assertEqual(self.box.stats()["events"], 0)

    def test_blocked_never_resurrects(self):
        self.assertEqual(self.put(ITEM)["state"], "blocked")
        self.put(GRANT)
        with self.assertRaises(Conflict):
            self.put(APPROVE)
        self.assertEqual(self.box.tick()["state"], "idle")

    def test_requires_manual_approval(self):
        self.put(GRANT)
        self.put(ITEM)
        self.assertEqual(self.box.tick()["state"], "idle")
        self.assertIn("R-001", self.box.status("E-Q")["preview"])

    def test_cancellation(self):
        self.ready()
        self.put(CANCEL)
        self.assertEqual(self.box.tick()["state"], "idle")
        self.assertEqual(self.box.status("E-Q")["state"], "cancelled")

    def test_late_revocation_preserves_accepted_history(self):
        self.ready()
        self.box.tick()
        self.assertEqual(self.put(REVOKE)["cancelled"], 0)
        self.assertEqual(self.box.stats()["receipts"], 1)

    def test_revocation_cancels_both_ready_and_waiting(self):
        self.ready()
        self.put(dict(ITEM, id="E-Q2", reference="R-002"))
        self.assertEqual(self.put(REVOKE)["cancelled"], 2)
        self.put(dict(GRANT, id="E-G3", revision=3))
        self.assertEqual(self.box.tick()["state"], "idle")

    def test_old_grant_is_ignored(self):
        self.put(REVOKE)
        self.assertEqual(self.put(GRANT)["state"], "ignored")
        self.assertEqual(self.put(ITEM)["state"], "blocked")

    def test_inconsistent_revision_is_rejected(self):
        self.put(GRANT)
        with self.assertRaises(Conflict):
            self.put(dict(REVOKE,revision=1))

    def test_key_permutation_and_mismatch(self):
        self.put(GRANT)
        self.assertTrue(self.put(dict(reversed(list(GRANT.items()))))["replay"])
        with self.assertRaises(Conflict):
            self.put(dict(GRANT,allowed=False))

    def test_business_duplicate(self):
        self.ready()
        with self.assertRaises(Conflict):
            self.put(dict(ITEM,id="E-NEW"))
        self.assertEqual(self.box.stats()["events"], 3)

    def test_approval_replay_does_not_change_terminal_state(self):
        self.ready()
        self.box.tick()
        self.assertTrue(self.put(APPROVE)["replay"])
        self.assertEqual(self.box.status("E-Q")["state"], "accepted")
        with self.assertRaises(Conflict):
            self.put(CANCEL)

    def test_exact_expiry(self):
        self.ready()
        self.now = ITEM["expires"]
        self.assertEqual(self.box.tick()["expired"], 1)
        self.assertEqual(self.box.stats()["receipts"], 0)

    def test_pending_also_expires(self):
        self.put(GRANT)
        self.put(ITEM)
        self.now = ITEM["expires"]
        self.assertEqual(self.put(APPROVE)["state"], "expired")

    def test_open_and_close_boundaries(self):
        self.ready(dict(ITEM,due=BASE-3*3600,expires=BASE+24*3600))
        self.now = BASE - 2*3600-1
        self.assertEqual(self.box.tick()["state"], "quiet")
        self.now += 1
        self.assertEqual(self.box.tick()["state"], "accepted")
        self.now = BASE+10*3600
        self.assertEqual(self.box.tick()["state"], "quiet")

    def test_retry_uses_backoff(self):
        self.ready()
        self.assertEqual(self.box.tick("temporary")["state"], "retry")
        self.now += 59
        self.assertEqual(self.box.tick()["state"], "idle")
        self.now += 1
        self.assertEqual(self.box.tick("temporary")["state"], "retry")
        self.now += 119
        self.assertEqual(self.box.tick()["state"], "idle")
        self.now += 1
        self.assertEqual(self.box.tick("temporary")["state"], "failed")

    def test_retry_cancelled_after_revocation(self):
        self.ready()
        self.box.tick("temporary")
        self.put(REVOKE)
        self.now += 120
        self.assertEqual(self.box.tick()["state"], "idle")

    def test_storage_rollback(self):
        self.ready()
        with patch.object(Outbox,"transition",side_effect=RuntimeError("test fault")):
            with self.assertRaises(RuntimeError):
                self.box.tick()
        self.assertEqual(self.box.stats()["receipts"], 0)
        self.assertEqual(self.box.tick()["attempts"], 1)

    def test_parallel_event_idempotency(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(self.put, [GRANT] * 32))
        self.assertEqual(sum(e["replay"] for e in rows),31)
        self.assertEqual(self.box.stats()["events"], 1)

    def test_parallel_dispatch_and_restart(self):
        self.ready()
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(self.box.tick,["ok"]*32))
        self.assertEqual(sum(e["state"]=="accepted" for e in rows),1)
        other = Outbox(self.box.path,lambda: BASE).install()
        self.assertEqual(other.tick()["state"],"idle")
        self.assertEqual(other.stats()["receipts"],1)


class ApiTests(Fixture):
    def setUp(self):
        super().setUp()
        self.server = application(self.box)
        th = Thread(target=lambda:self.server.serve_forever(poll_interval=0.02),daemon=True)
        th.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, body, path="/v1/events", **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port,timeout=5)
        try:
            if isinstance(body,dict):
                body=json.dumps(body)
            conn.request("POST",path,body, {"Content-Type":"application/json",**headers})
            res=conn.getresponse()
            json.loads(res.read())
            return res.status
        finally:
            conn.close()

    def test_http_semantics(self):
        self.assertEqual(self.send(GRANT),201)
        self.assertEqual(self.send(GRANT),200)
        self.assertEqual(self.send(dict(GRANT,revision=3)),409)
        self.assertEqual(self.send(APPROVE),404)
        self.assertEqual(self.send({"op":"send"}),422)

    def test_no_origin_or_external_host(self):
        self.assertEqual(self.send(GRANT, Origin="https://invalid.test"),403)
        self.assertEqual(self.send(GRANT, Host="invalid.test"),403)

    def test_reject_non_json_duplicate_and_large_input(self):
        self.assertEqual(self.send(GRANT,**{"Content-Type":"text/plain"}),415)
        self.assertEqual(self.send('{"id": "E-X","id":"E-Y"}'),422)
        self.assertEqual(self.send('not-json'),400)
        self.assertEqual(self.send("z"*4097),413)

    def test_real_http_batch(self):
        result = run()
        self.assertEqual(result["event_posts"],305)
        self.assertEqual(result["external_messages"],0)
        self.assertEqual(result["by_state"]["accepted"],69)

if __name__ == "__main__":
    unittest.main()
