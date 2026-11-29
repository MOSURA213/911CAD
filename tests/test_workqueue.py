"""Primary officer, case notes and the officer work queue."""
import os
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import ADMIN_PW, Client  # noqa: E402

from cad import auth  # noqa: E402
from cad.config import Config  # noqa: E402
from cad.server import make_server  # noqa: E402
from cad.util import now_iso  # noqa: E402


class WorkQueueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cfg = Config(None, {
            "server": {"host": "127.0.0.1", "port": "0", "allow_insecure_http": "true"},
            "storage": {"db_path": os.path.join(cls.tmp.name, "w.sqlite3"), "backup_dir": ""},
            "archive": {"dir": os.path.join(cls.tmp.name, "Calls")},
            "security": {"require_mfa": "false"},
            "agency": {"name": "Test PD", "case_prefix": "TPD"},
        })
        cls.app, cls.httpd = make_server(cfg)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        now = now_iso()
        with cls.app.db.tx() as c:
            c.execute("INSERT INTO users(agency_id, username, full_name, role, pw_hash, must_change_pw, created_at,"
                      " updated_at) VALUES (?,?,?,?,?,0,?,?)",
                      (cls.app.agency_id, "admin", "Admin", "admin", auth.hash_password(ADMIN_PW), now, now))
        cls.a = Client(cls.base)
        cls.a.login("admin", ADMIN_PW)
        for code in ("P1", "P2"):
            cls.a.call("POST", "/api/admin/units", {"unit_code": code, "unit_type": "PATROL"})
        cls.units = {u["unit_code"]: u for u in cls.a.call("GET", "/api/admin/units")["units"]}
        cls.hale = cls.user("hale", "officer", "Kim Hale")
        cls.ruiz = cls.user("ruiz", "officer", "Sam Ruiz")
        cls.sgt = cls.user("marsh", "supervisor", "Pat Marsh")
        cls.disp = cls.user("dana", "dispatcher", "Dana Disp")
        cls.ids = {u["username"]: u["id"] for u in cls.a.call("GET", "/api/admin/users")["users"]}

    @classmethod
    def user(cls, username, role, name):
        cls.a.call("POST", "/api/admin/users", {"username": username, "full_name": name, "role": role,
                                                "password": "Temp-Password-99"})
        cl = Client(cls.base)
        cl.login(username, "Temp-Password-99")
        cl.call("POST", "/api/me/password", {"current_password": "Temp-Password-99", "new_password": "New-Password-4567"})
        return cl

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def new_call(self, units=(), who=None):
        return (who or self.disp).call("POST", "/api/calls", {"call_type": "WELFARE", "location_address": "5 Elm St",
                                                               "assign_units": [self.units[u]["id"] for u in units]})["id"]

    def queue(self, cl, **q):
        qs = "&".join(f"{k}={v}" for k, v in q.items())
        return [k["id"] for k in cl.call("GET", "/api/workqueue" + (f"?{qs}" if qs else ""))["items"]]

    def test_primary_from_signed_on_officer_and_queue_flow(self):
        self.hale.call("POST", f"/api/units/{self.units['P1']['id']}/signon", {})
        cid = self.new_call(["P1"])
        d = self.disp.call("GET", f"/api/calls/{cid}")
        self.assertEqual(d["primary_officer"]["id"], self.ids["hale"])
        self.assertNotIn(cid, self.queue(self.hale))  # open calls aren't in the queue yet
        self.hale.call("POST", f"/api/calls/{cid}/casework", {"done": True}, expect=409)  # still open
        self.disp.call("POST", f"/api/calls/{cid}/close", {"disposition": "ASSISTED"})
        self.assertIn(cid, self.queue(self.hale))
        self.assertGreaterEqual(self.hale.call("GET", "/api/board")["my_queue"], 1)
        self.assertNotIn(cid, self.queue(self.ruiz))
        # Closed calls are also on the Inactive list, with the primary officer.
        inactive = self.disp.call("GET", "/api/calls/search?status=CLOSED")["results"]
        self.assertEqual([k["primary_officer"] for k in inactive if k["id"] == cid], ["Kim Hale"])
        # Case notes: needed before completing; append-only; others can't complete it.
        self.hale.call("POST", f"/api/calls/{cid}/casework", {"done": True}, expect=400)
        self.hale.call("POST", f"/api/calls/{cid}/case-notes", {"text": "Spoke with resident.\nAll OK."})
        self.ruiz.call("POST", f"/api/calls/{cid}/casework", {"done": True}, expect=403)
        self.disp.call("POST", f"/api/calls/{cid}/case-notes", {"text": "Caller called back, all quiet."})  # anyone can
        self.hale.call("POST", f"/api/calls/{cid}/casework", {"done": True})
        self.assertNotIn(cid, self.queue(self.hale))
        self.assertIn(cid, self.queue(self.hale, show="done"))
        d = self.hale.call("GET", f"/api/calls/{cid}")
        self.assertEqual(d["case_notes"][0]["text"], "Spoke with resident.\nAll OK.")
        self.assertTrue(d["call"]["casework_done_at"])
        # Reopen puts it back.
        self.hale.call("POST", f"/api/calls/{cid}/casework", {"done": False})
        self.assertIn(cid, self.queue(self.hale))
        with self.assertRaises(sqlite3.DatabaseError):
            with self.app.db.tx() as c:
                c.execute("DELETE FROM call_case_notes WHERE call_id=?", (cid,))
        # The I: drive copy includes the case notes.
        self.app.archiver.sweep()
        txt = [os.path.join(dp, n) for dp, _, fs in os.walk(self.app.archiver.dir) for n in fs if n.endswith(".txt")
               and n.startswith(d["call"]["call_number"])][0]
        with open(txt, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("ASSIGNED TO (PRIMARY): Kim Hale", body)
        self.assertIn("Spoke with resident.", body)
        self.hale.call("POST", f"/api/units/{self.units['P1']['id']}/signoff", {})

    def test_anyone_writes_notes_only_author_edits(self):
        cid = self.new_call()
        self.disp.call("POST", f"/api/calls/{cid}/case-notes", {"text": "Dispatch note"})
        nid = self.ruiz.call("POST", f"/api/calls/{cid}/case-notes", {"text": "Ruiz first draft"})["id"]
        # Nobody else can edit it - not another officer, a supervisor or the admin.
        for cl in (self.hale, self.sgt, self.a, self.disp):
            cl.call("PUT", f"/api/case-notes/{nid}", {"text": "changed by someone else"}, expect=403)
        self.ruiz.call("PUT", f"/api/case-notes/{nid}", {"text": "Ruiz corrected"})
        self.ruiz.call("PUT", f"/api/case-notes/{nid}", {"text": "Ruiz corrected again"})
        notes = {n["id"]: n for n in self.disp.call("GET", f"/api/calls/{cid}")["case_notes"]}
        n = notes[nid]
        self.assertEqual(n["text"], "Ruiz corrected again")
        self.assertTrue(n["edited_at"])
        self.assertEqual([v["text"] for v in n["versions"]], ["Ruiz first draft", "Ruiz corrected"])
        self.assertEqual(len(notes), 2)
        self.ruiz.call("PUT", "/api/case-notes/999999", {"text": "x"}, expect=404)
        # The history can't be bypassed or altered, even directly in the database.
        with self.assertRaises(sqlite3.DatabaseError):
            with self.app.db.tx() as c:
                c.execute("UPDATE call_case_notes SET user_id=? WHERE id=?", (self.ids["hale"], nid))
        with self.assertRaises(sqlite3.DatabaseError):
            with self.app.db.tx() as c:
                c.execute("DELETE FROM call_case_note_versions WHERE note_id=?", (nid,))
        with self.app.db.tx() as c:
            c.execute("UPDATE call_case_notes SET text='edited behind the app' WHERE id=?", (nid,))
        versions = self.app.db.conn().execute("SELECT text FROM call_case_note_versions WHERE note_id=? ORDER BY id",
                                              (nid,)).fetchall()
        self.assertEqual(versions[-1][0], "Ruiz corrected again")

    def test_setting_primary_officer(self):
        cid = self.new_call()
        self.assertIsNone(self.disp.call("GET", f"/api/calls/{cid}")["primary_officer"])
        # An officer can take an open call, but not assign it to someone else.
        self.ruiz.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["hale"]}, expect=403)
        self.ruiz.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["ruiz"]})
        # Dispatch can reassign while open.
        self.disp.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["hale"]})
        self.disp.call("POST", f"/api/calls/{cid}/close", {"disposition": "ASSISTED"})
        self.assertIn(cid, self.queue(self.hale))
        # After closing, only a supervisor can move it - and it moves to the new officer's queue.
        self.disp.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["ruiz"]}, expect=409)
        self.sgt.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["ruiz"]})
        self.assertNotIn(cid, self.queue(self.hale))
        self.assertIn(cid, self.queue(self.ruiz))
        narrative = " ".join(n["text"] for n in self.disp.call("GET", f"/api/calls/{cid}")["narrative"])
        self.assertIn("Assigned to Sam Ruiz", narrative)

    def test_dispatcher_assigns_to_self(self):
        cid = self.new_call()
        self.disp.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["dana"]})
        self.disp.call("POST", f"/api/calls/{cid}/close", {"disposition": "ASSISTED"})
        self.assertIn(cid, self.queue(self.disp))
        self.disp.call("POST", f"/api/calls/{cid}/case-notes", {"text": "Called RP back, resolved."})
        self.disp.call("POST", f"/api/calls/{cid}/casework", {"done": True})
        self.assertNotIn(cid, self.queue(self.disp))
        # A closed call nobody has can be taken; one someone else has can't (supervisor reassigns).
        free = self.new_call()
        self.disp.call("POST", f"/api/calls/{free}/close", {"disposition": "ASSISTED"})
        self.hale.call("POST", f"/api/calls/{free}/primary-officer", {"user_id": self.ids["hale"]})
        self.disp.call("POST", f"/api/calls/{free}/primary-officer", {"user_id": self.ids["dana"]}, expect=409)
        self.assertIn(free, self.queue(self.hale))

    def test_report_or_field_note_claims_unassigned_call(self):
        a = self.new_call()
        self.ruiz.call("POST", f"/api/calls/{a}/case-notes", {"text": "Field note"})
        self.assertEqual(self.disp.call("GET", f"/api/calls/{a}")["primary_officer"]["id"], self.ids["ruiz"])
        self.hale.call("POST", f"/api/calls/{a}/case-notes", {"text": "Backup note"})  # already assigned: unchanged
        self.assertEqual(self.disp.call("GET", f"/api/calls/{a}")["primary_officer"]["id"], self.ids["ruiz"])
        b = self.new_call()
        rid = self.hale.call("POST", "/api/reports", {"call_id": b})["id"]
        self.assertEqual(self.disp.call("GET", f"/api/calls/{b}")["primary_officer"]["id"], self.ids["hale"])
        # Only the report's author can edit it - not another officer, a supervisor or the admin.
        self.hale.call("PUT", f"/api/reports/{rid}", {"narrative": "Hale's draft"})
        for cl in (self.ruiz, self.sgt, self.a):
            cl.call("PUT", f"/api/reports/{rid}", {"narrative": "someone else"}, expect=403)
        self.assertEqual(self.hale.call("GET", f"/api/reports/{rid}")["report"]["narrative"], "Hale's draft")

    def test_queue_visibility(self):
        cid = self.new_call()
        self.disp.call("POST", f"/api/calls/{cid}/primary-officer", {"user_id": self.ids["ruiz"]})
        self.disp.call("POST", f"/api/calls/{cid}/close", {"disposition": "ASSISTED"})
        self.hale.call("GET", f"/api/workqueue?officer={self.ids['ruiz']}", expect=403)
        self.assertIn(cid, self.queue(self.sgt, officer=self.ids["ruiz"]))
        self.assertIn(cid, self.queue(self.sgt, officer="all"))
        names = [o["name"] for o in self.disp.call("GET", "/api/officers")["officers"]]
        self.assertIn("Kim Hale", names)
        self.assertIn("Dana Disp", names)  # dispatchers can be assigned too
        self.assertLess(names.index("Sam Ruiz"), names.index("Dana Disp"))  # officers listed first

    def test_close_without_officer_and_unsigned_units(self):
        cid = self.new_call(["P2"])  # nobody signed on to P2
        self.disp.call("POST", f"/api/calls/{cid}/close", {"disposition": "ASSISTED"})
        self.assertIsNone(self.disp.call("GET", f"/api/calls/{cid}")["primary_officer"])


if __name__ == "__main__":
    unittest.main()
