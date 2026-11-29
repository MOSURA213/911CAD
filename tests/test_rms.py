"""Records management: people, places and vehicle records, linked to calls."""
import io
import json
import os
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
from cad.util import address_key, now_iso, plate_key  # noqa: E402


class RmsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cfg = Config(None, {
            "server": {"host": "127.0.0.1", "port": "0"},
            "storage": {"db_path": os.path.join(cls.tmp.name, "r.sqlite3"), "backup_dir": ""},
            "archive": {"dir": os.path.join(cls.tmp.name, "Calls"), "pdf": "false"},
            "security": {"require_mfa": "false"},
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

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def user(self, name, role):
        self.a.call("POST", "/api/admin/users", {"username": name, "full_name": name, "role": role,
                                                 "password": "Temp-Password-99"})
        c = Client(self.base)
        c.login(name, "Temp-Password-99")
        c.call("POST", "/api/me/password", {"current_password": "Temp-Password-99", "new_password": "New-Password-4567"})
        return c

    def test_normalizers(self):
        self.assertEqual(address_key("12 Barre Street, Apt. 2"), "12 BARRE ST APT 2")
        self.assertEqual(address_key("12 barre st apt 2"), "12 BARRE ST APT 2")
        self.assertEqual(plate_key("abc-123 "), "ABC123")

    def test_person_record_crud_search_and_validation(self):
        a = self.a
        r = a.call("POST", "/api/rms/persons", {"last_name": "Example", "first_name": "Jordan", "dob": "1988-04-02",
                                                "sex": "m", "dl_number": "vt1234", "aliases": "JJ",
                                                "flags": ["ARMED", "VIOLENT"], "flag_note": "Known to carry a knife"})
        self.assertEqual(r["ref"], f"P-{r['id']}")
        a.call("POST", "/api/rms/persons", {"first_name": "No Last"}, expect=400)
        a.call("POST", "/api/rms/persons", {"last_name": "X", "dob": "04/02/1988"}, expect=400)
        a.call("POST", "/api/rms/persons", {"last_name": "X", "flags": ["NOT_A_FLAG"]}, expect=400)
        for q in ("example", "Example, Jordan", "jordan example", "JJ", "VT1234"):
            res = a.call("GET", "/api/rms/persons?q=" + q.replace(" ", "+"))["results"]
            self.assertTrue(any(x["id"] == r["id"] for x in res), q)
        v = a.call("GET", f"/api/rms/persons/{r['id']}")
        self.assertEqual(v["record"]["sex"], "M")
        self.assertEqual(v["record"]["flags"], "ARMED,VIOLENT")
        ver = v["record"]["version"]
        a.call("PUT", f"/api/rms/persons/{r['id']}", {"phone": "555-0100", "version": ver})
        a.call("PUT", f"/api/rms/persons/{r['id']}", {"phone": "555-0199", "version": ver}, expect=409)
        audit = a.call("GET", f"/api/audit?entity=rms_persons&entity_id={r['id']}")["entries"]
        self.assertTrue({"RMS_CREATE", "RMS_VIEW", "RMS_UPDATE"} <= {e["action"] for e in audit})

    def test_place_hazards_flow_onto_calls_automatically(self):
        a = self.a
        p = a.call("POST", "/api/rms/places", {"address": "40 Elm Street", "name": "Elm St Apartments",
                                               "place_type": "residence", "contact_name": "Landlord Lee",
                                               "flags": ["DOG", "WEAPONS"], "flag_note": "Pit bull in yard"})
        a.call("POST", "/api/rms/places", {"address": "40 ELM ST"}, expect=409)  # same address, different spelling
        call = a.call("POST", "/api/calls", {"call_type": "DISTURB", "location_address": "40 elm st"})
        d = a.call("GET", f"/api/calls/{call['id']}")
        self.assertEqual(d["call"]["rms_place_id"], p["id"])
        self.assertEqual(d["place"]["flags"], ["DOG", "WEAPONS"])
        self.assertEqual(d["cautions"][0]["kind"], "places")
        narr = " | ".join(n["text"] for n in d["narrative"])
        self.assertIn("CAUTION on file for premises", narr)
        self.assertIn("DOG, WEAPONS - Pit bull in yard", narr)
        board = a.call("GET", "/api/board")["calls"]
        self.assertEqual([c for c in board if c["id"] == call["id"]][0]["caution"], 1)
        # The place's history includes calls at the address, linked or not
        old = a.call("POST", "/api/calls", {"call_type": "PARKING", "location_address": "40 Elm St."})
        hist = a.call("GET", f"/api/rms/places/{p['id']}")["history"]
        self.assertTrue({call["id"], old["id"]} <= {h["id"] for h in hist})
        # Changing the call's address drops the link
        a.call("PUT", f"/api/calls/{call['id']}", {"location_address": "99 Other Rd"})
        self.assertIsNone(a.call("GET", f"/api/calls/{call['id']}")["place"])

    def test_link_call_person_and_vehicle_to_records(self):
        a = self.a
        call = a.call("POST", "/api/calls", {"call_type": "TS", "location_address": "Main St & State St"})
        cp = a.call("POST", f"/api/calls/{call['id']}/persons", {"role": "DRIVER", "last_name": "Rivers",
                                                                  "first_name": "Sam", "dob": "1990-01-01"})
        cv = a.call("POST", f"/api/calls/{call['id']}/vehicles", {"role": "INVOLVED", "plate": "xyz 789",
                                                                   "plate_state": "VT", "make": "Ford"})
        # Create records straight from what was entered on the call
        rp = a.call("POST", f"/api/persons/{cp['id']}/link", {"create": True})
        rv = a.call("POST", f"/api/vehicles/{cv['id']}/link", {"create": True})
        a.call("PUT", f"/api/rms/vehicles/{rv['id']}", {"owner_person_id": rp["id"], "flags": ["STOLEN"]})
        d = a.call("GET", f"/api/calls/{call['id']}")
        self.assertEqual(d["persons"][0]["record"]["id"], rp["id"])
        self.assertEqual(d["vehicles"][0]["record"]["flags"], ["STOLEN"])
        self.assertTrue(any(k["kind"] == "vehicles" for k in d["cautions"]))
        # A later call suggests the existing records (same name + DOB, same plate)
        call2 = a.call("POST", "/api/calls", {"call_type": "SUSP"})
        a.call("POST", f"/api/calls/{call2['id']}/persons", {"role": "SUBJECT", "last_name": "rivers", "first_name": "S",
                                                              "dob": "1990-01-01"})
        a.call("POST", f"/api/calls/{call2['id']}/vehicles", {"role": "SUSPECT", "plate": "XYZ-789", "plate_state": "VT"})
        d2 = a.call("GET", f"/api/calls/{call2['id']}")
        self.assertEqual(d2["persons"][0]["suggest"][0]["id"], rp["id"])
        self.assertEqual(d2["vehicles"][0]["suggest"][0]["id"], rv["id"])
        a.call("POST", f"/api/persons/{d2['persons'][0]['id']}/link", {"rms_id": rp["id"]})
        # Person history shows both calls with roles; owned vehicles listed
        v = a.call("GET", f"/api/rms/persons/{rp['id']}")
        self.assertEqual({h["id"] for h in v["history"]}, {call["id"], call2["id"]})
        self.assertEqual(v["vehicles"][0]["id"], rv["id"])
        self.assertEqual(a.call("GET", f"/api/rms/vehicles/{rv['id']}")["owner"]["id"], rp["id"])
        # Unlink
        a.call("POST", f"/api/persons/{d2['persons'][0]['id']}/link", {"unlink": True})
        self.assertNotIn("record", a.call("GET", f"/api/calls/{call2['id']}")["persons"][0])
        # Records appear in the export
        z = zipfile.ZipFile(io.BytesIO(a.call("GET", "/api/export", raw=True)))
        doc = json.loads(z.read("export.json"))
        self.assertTrue(any(p["id"] == rp["id"] for p in doc["records"]["persons"]))
        self.assertIn("csv/rms_vehicles.csv", z.namelist())
        # Cautions are printed on the archived call record
        self.app.archiver.sweep()
        txt = [os.path.join(dp, f) for dp, _, fs in os.walk(self.app.archiver.dir) for f in fs
               if f == d["call"]["call_number"] + ".txt"][0]
        self.assertIn("CAUTIONS ON FILE", open(txt, encoding="utf-8").read())

    def test_vehicle_needs_plate_or_vin_and_search(self):
        a = self.a
        a.call("POST", "/api/rms/vehicles", {"make": "Honda"}, expect=400)
        r = a.call("POST", "/api/rms/vehicles", {"plate": "gmc 4x4", "plate_state": "vt", "make": "GMC", "color": "Red"})
        self.assertTrue(any(x["id"] == r["id"] for x in a.call("GET", "/api/rms/vehicles?q=GMC4X4")["results"]))
        self.assertTrue(any(x["id"] == r["id"] for x in a.call("GET", "/api/rms/vehicles?q=red+gmc")["results"]))

    def test_roles(self):
        rec = self.user("rms_records", "records")
        off = self.user("rms_officer", "officer")
        r = rec.call("POST", "/api/rms/persons", {"last_name": "Clerk-Made"})
        off.call("PUT", f"/api/rms/persons/{r['id']}", {"flags": ["MENTAL_HEALTH"]})
        off.call("GET", "/api/rms/persons?q=clerk")
        rec.call("POST", "/api/calls", {"call_type": "SUSP"}, expect=403)  # records still can't run calls

    def test_inactive_records_hidden_from_search(self):
        a = self.a
        r = a.call("POST", "/api/rms/persons", {"last_name": "Duplicateperson"})
        a.call("PUT", f"/api/rms/persons/{r['id']}", {"active": False})
        self.assertFalse(a.call("GET", "/api/rms/persons?q=duplicateperson")["results"])
        self.assertTrue(a.call("GET", "/api/rms/persons?q=duplicateperson&include_inactive=1")["results"])


if __name__ == "__main__":
    unittest.main()
