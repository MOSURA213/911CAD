"""Incident reports, arrests, property & evidence, and the NIBRS export."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import ADMIN_PW, Client  # noqa: E402

from cad import auth  # noqa: E402
from cad.config import Config  # noqa: E402
from cad.server import make_server  # noqa: E402
from cad.util import now_iso  # noqa: E402


class ReportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cfg = Config(None, {
            "server": {"host": "127.0.0.1", "port": "0"},
            "storage": {"db_path": os.path.join(cls.tmp.name, "rep.sqlite3"), "backup_dir": ""},
            "security": {"require_mfa": "false"},
            "agency": {"case_prefix": "MPD"},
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
        cls.officer = cls.user("rofficer", "officer")
        cls.sgt = cls.user("rsgt", "supervisor")
        cls.disp = cls.user("rdisp", "dispatcher")

    @classmethod
    def user(cls, name, role):
        cls.a.call("POST", "/api/admin/users", {"username": name, "full_name": name.title(), "role": role,
                                                "password": "Temp-Password-99"})
        c = Client(cls.base)
        c.login(name, "Temp-Password-99")
        c.call("POST", "/api/me/password", {"current_password": "Temp-Password-99", "new_password": "New-Password-4567"})
        return c

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def test_assault_report_workflow_and_nibrs(self):
        o, sgt = self.officer, self.sgt
        call = self.disp.call("POST", "/api/calls", {"call_type": "ASSAULT", "location_address": "5 Court St"})
        victim = self.disp.call("POST", f"/api/calls/{call['id']}/persons", {"role": "VICTIM", "last_name": "Vance",
                                                                               "first_name": "Ana", "dob": "1990-02-03",
                                                                               "sex": "F", "race": "W"})
        self.disp.call("POST", f"/api/persons/{victim['id']}/link", {"create": True})
        self.disp.call("POST", f"/api/calls/{call['id']}/persons", {"role": "WITNESS", "last_name": "Unlinked"})
        r = o.call("POST", "/api/reports", {"call_id": call["id"]})
        self.assertRegex(r["report_number"], r"^\d\dMPD-\d{5}$")
        self.assertEqual(r["people_not_linked"], 1)
        d = self.disp.call("GET", f"/api/calls/{call['id']}")
        self.assertEqual(d["call"]["case_number"], r["report_number"])  # the call gets the report's case number
        self.assertEqual(d["reports"][0]["id"], r["id"])
        rep = o.call("GET", f"/api/reports/{r['id']}")
        self.assertEqual(rep["persons"][0]["role"], "VICTIM")
        self.assertEqual(rep["persons"][0]["record"]["age"] is not None, True)
        # Dispatchers can read but not write reports
        self.disp.call("GET", f"/api/reports/{r['id']}")
        self.disp.call("PUT", f"/api/reports/{r['id']}", {"narrative": "x"}, expect=403)
        # Add an offense and try to submit: NIBRS checks list what's missing
        o.call("POST", f"/api/reports/{r['id']}/offenses", {"offense_code": "13B", "statute": "13 V.S.A. § 1023"})
        o.call("PUT", f"/api/reports/{r['id']}", {"narrative": "Victim reports being punched by a known suspect."})
        res = o.call("POST", f"/api/reports/{r['id']}/submit", expect=400)
        text = " | ".join(res["problems"])
        for needle in ("location type", "weapon/force", "injury", "suspect/offender"):
            self.assertIn(needle, text)
        # Fix the problems
        off = o.call("GET", f"/api/reports/{r['id']}")["offenses"][0]
        o.call("PUT", f"/api/report-offenses/{off['id']}", {"location_type": "20", "weapons": ["40"]})
        vic = rep["persons"][0]
        o.call("PUT", f"/api/report-persons/{vic['id']}", {"injury": "M", "relationship": "BG"})
        o.call("POST", f"/api/reports/{r['id']}/persons", {"role": "SUSPECT", "person": {"last_name": "Stone",
                                                                                         "first_name": "Cole",
                                                                                         "dob": "1988-07-01", "sex": "M"}})
        self.assertEqual(o.call("GET", f"/api/reports/{r['id']}")["problems"], [])
        o.call("POST", f"/api/reports/{r['id']}/submit")
        # Locked once submitted
        o.call("PUT", f"/api/reports/{r['id']}", {"narrative": "changed"}, expect=409)
        o.call("POST", f"/api/reports/{r['id']}/offenses", {"offense_code": "13C"}, expect=409)
        # Officer can't approve; supervisor returns, officer fixes, resubmits, supervisor approves
        o.call("POST", f"/api/reports/{r['id']}/approve", expect=403)
        sgt.call("POST", f"/api/reports/{r['id']}/return", {}, expect=400)
        sgt.call("POST", f"/api/reports/{r['id']}/return", {"reason": "Add the victim's statement."})
        self.assertEqual(o.call("GET", f"/api/reports/{r['id']}")["report"]["return_reason"], "Add the victim's statement.")
        o.call("PUT", f"/api/reports/{r['id']}", {"narrative": "Victim reports being punched. Statement: ..."})
        o.call("POST", f"/api/reports/{r['id']}/submit")
        sgt.call("POST", f"/api/reports/{r['id']}/approve")
        self.assertEqual(o.call("GET", f"/api/reports/{r['id']}")["report"]["status"], "APPROVED")
        # Supplements are allowed after approval and are permanent
        o.call("POST", f"/api/reports/{r['id']}/supplements", {"text": "Follow-up: suspect located."})
        with self.assertRaises(sqlite3.DatabaseError):
            self.app.db.conn().execute("DELETE FROM rpt_supplements")
        with self.assertRaises(sqlite3.DatabaseError):
            self.app.db.conn().execute("DELETE FROM rpt_reports")
        # Clearance can still be updated by a supervisor
        sgt.call("PUT", f"/api/reports/{r['id']}", {"clearance": "EXCEPTIONAL", "exceptional_code": "D",
                                                    "cleared_at": "2026-11-20T12:00:00Z"})
        # NIBRS export
        z = zipfile.ZipFile(io.BytesIO(sgt.call("GET", "/api/nibrs/export", raw=True)))
        data = json.loads(z.read("nibrs.json"))
        inc = [i for i in data["group_a_incidents"] if i["incident_number"] == r["report_number"]][0]
        self.assertEqual(inc["offenses"][0], {"code": "13B", "attempted_completed": "C", "location_type": "20",
                                              "weapons": ["40"], "statute": "13 V.S.A. § 1023"})
        self.assertEqual(inc["victims"][0]["type"], "I")
        self.assertEqual(inc["victims"][0]["sex"], "F")
        self.assertEqual(inc["victims"][0]["relationships"], [{"offender_seq": 1, "code": "BG"}])
        self.assertEqual(inc["offenders"][0]["sex"], "M")
        self.assertEqual(inc["cleared_exceptionally"], "D")
        o.call("GET", "/api/nibrs/export", expect=403, raw=True)
        # Person record shows the report
        pv = o.call("GET", f"/api/rms/persons/{rep['persons'][0]['rms_person_id']}")
        self.assertEqual(pv["reports"][0]["id"], r["id"])

    def test_larceny_needs_property_and_custody_chain(self):
        o, sgt = self.officer, self.sgt
        r = o.call("POST", "/api/reports", {"report_type": "OFFENSE", "title": "Bike theft"})
        o.call("PUT", f"/api/reports/{r['id']}", {"narrative": "Bike stolen from porch.",
                                                  "occurred_from": "2026-11-20T10:00:00Z", "offender_unknown": True})
        o.call("POST", f"/api/reports/{r['id']}/offenses", {"offense_code": "23H", "location_type": "20"})
        o.call("POST", f"/api/reports/{r['id']}/persons", {"role": "VICTIM", "person": {"last_name": "Owner", "first_name": "Bo"}})
        probs = o.call("GET", f"/api/reports/{r['id']}")["problems"]
        self.assertTrue(any("property" in p for p in probs))
        stolen = o.call("POST", "/api/property", {"report_id": r["id"], "property_class": "REPORTED_ONLY",
                                                  "description": "Blue Trek bicycle", "serial": "WTU123",
                                                  "loss_type": "7", "category": "04", "value": 650})
        self.assertRegex(stolen["item_number"], r"^\d\dMPD-E\d{4}$")
        self.assertEqual(o.call("GET", f"/api/property/{stolen['id']}")["item"]["status"], "NOT_IN_CUSTODY")
        self.assertEqual(o.call("GET", f"/api/reports/{r['id']}")["problems"], [])
        o.call("POST", f"/api/reports/{r['id']}/submit")
        sgt.call("POST", f"/api/reports/{r['id']}/approve")
        # Evidence item: chain of custody
        ev = o.call("POST", "/api/property", {"report_id": r["id"], "description": "Bolt cutters", "loss_type": "6",
                                              "category": "36", "storage_location": "Evidence locker 3"})
        o.call("POST", f"/api/property/{ev['id']}/custody", {"action": "CHECKED_OUT"}, expect=400)
        o.call("POST", f"/api/property/{ev['id']}/custody", {"action": "CHECKED_OUT", "to_party": "VT Forensic Lab"})
        self.assertEqual(o.call("GET", f"/api/property/{ev['id']}")["item"]["status"], "CHECKED_OUT")
        o.call("POST", f"/api/property/{ev['id']}/custody", {"action": "CHECKED_IN", "location": "Evidence room shelf B2"})
        o.call("POST", f"/api/property/{ev['id']}/custody", {"action": "DISPOSED"}, expect=400)
        o.call("POST", f"/api/property/{ev['id']}/custody", {"action": "DISPOSED", "note": "Destroyed per court order 26-123"})
        o.call("POST", f"/api/property/{ev['id']}/custody", {"action": "MOVED", "location": "x"}, expect=409)
        chain = o.call("GET", f"/api/property/{ev['id']}")["custody"]
        self.assertEqual([x["action"] for x in chain], ["COLLECTED", "CHECKED_OUT", "CHECKED_IN", "DISPOSED"])
        self.assertEqual(chain[2]["from_party"], "VT Forensic Lab")
        with self.assertRaises(sqlite3.DatabaseError):
            self.app.db.conn().execute("UPDATE rpt_custody SET action='X'")
        self.disp.call("POST", "/api/property", {"description": "x"}, expect=403)

    def test_arrests_juvenile_and_group_b(self):
        o = self.officer
        r = o.call("POST", "/api/reports", {"title": "Shoplifting"})
        o.call("POST", "/api/arrests", {"person": {"last_name": "Young", "first_name": "Kid", "dob": "2012-05-05"},
                                        "report_id": r["id"], "charges": [{"description": "Retail theft",
                                                                           "offense_code": "23C"}]}, expect=400)
        a = o.call("POST", "/api/arrests", {"person": {"last_name": "Young", "first_name": "Kid", "dob": "2012-05-05"},
                                            "report_id": r["id"], "juvenile_disposition": "R", "arrest_type": "S",
                                            "charges": [{"description": "Retail theft", "offense_code": "23C",
                                                         "statute": "13 V.S.A. § 2577"}]})
        self.assertRegex(a["arrest_number"], r"^\d\dMPD-A\d{4}$")
        rep = o.call("GET", f"/api/reports/{r['id']}")
        self.assertEqual(rep["persons"][0]["role"], "ARRESTEE")
        self.assertEqual(rep["arrests"][0]["id"], a["id"])
        det = o.call("GET", f"/api/arrests/{a['id']}")
        self.assertEqual(det["charges"][0]["offense_code"], "23C")
        self.assertLess(det["person"]["age"], 18)
        o.call("POST", f"/api/arrests/{a['id']}/charges", {"description": "Bad code", "offense_code": "ZZZ"}, expect=400)
        # Group B arrest (DUI) appears in the NIBRS export's Group B section
        dui = o.call("POST", "/api/arrests", {"person": {"last_name": "Driver", "first_name": "Dee", "dob": "1980-01-01",
                                                         "sex": "F"}, "custody_status": "RELEASED_CITATION",
                                              "citation_number": "VT123", "charges": [{"description": "DUI #1",
                                                                                       "offense_code": "90D"}]})
        data = json.loads(zipfile.ZipFile(io.BytesIO(self.sgt.call("GET", "/api/nibrs/export", raw=True))).read("nibrs.json"))
        b = [x for x in data["group_b_arrests"] if x["arrest_number"] == dui["arrest_number"]][0]
        self.assertEqual((b["charge_code"], b["sex"]), ("90D", "F"))
        self.assertTrue(o.call("GET", "/api/arrests?q=driver")["results"])
        self.disp.call("POST", "/api/arrests", {"person": {"last_name": "x"}}, expect=403)

    def test_self_approval_blocked_and_export_tables(self):
        sgt = self.sgt
        r = sgt.call("POST", "/api/reports", {"report_type": "INFORMATION", "title": "Info only"})
        sgt.call("PUT", f"/api/reports/{r['id']}", {"narrative": "For information."})
        sgt.call("POST", f"/api/reports/{r['id']}/submit")  # no offenses: no NIBRS requirements
        sgt.call("POST", f"/api/reports/{r['id']}/approve", expect=403)
        self.a.call("POST", f"/api/reports/{r['id']}/approve")
        z = zipfile.ZipFile(io.BytesIO(self.a.call("GET", "/api/export", raw=True)))
        for t in ("rpt_reports", "rpt_offenses", "rpt_persons", "rpt_arrests", "rpt_charges", "rpt_property", "rpt_custody"):
            self.assertIn(f"csv/{t}.csv", z.namelist())
        doc = json.loads(z.read("export.json"))
        self.assertTrue(any(x["id"] == r["id"] for x in doc["reports"]["reports"]))


if __name__ == "__main__":
    unittest.main()
