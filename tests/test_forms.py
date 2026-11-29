"""Interim paper-form import (MPD / traffic stop / Fire / EMS call sheets) and Fire/EMS call sheet generation.

The filled fixtures in tests/fixtures/forms were produced by a different PDF library (pypdf), one as an
incremental update, so the reader is tested against files it did not write itself. They hold made-up data only.
"""
import base64
import os
import sys
import tempfile
import threading
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import ADMIN_PW, Client  # noqa: E402

from cad import auth, callsheet  # noqa: E402
from cad.config import Config  # noqa: E402
from cad.pdffill import fill_form  # noqa: E402
from cad.pdfforms import PdfError, read_fields  # noqa: E402
from cad.server import make_server  # noqa: E402
from cad.util import now_iso  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "forms")
FORMS = os.path.join(os.path.dirname(HERE), "cad", "forms")


def fixture(name):
    with open(os.path.join(FIX, name), "rb") as f:
        return f.read()


def template(name):
    with open(os.path.join(FORMS, name), "rb") as f:
        return f.read()


def b64(data):
    return base64.b64encode(data).decode()


class ReaderWriterTest(unittest.TestCase):
    def test_reads_forms_filled_by_other_software(self):
        f = read_fields(fixture("mpd-filled.pdf"))
        self.assertEqual(f["case_number"], "26MPD-00117")
        self.assertEqual(f["dispatch_note_2"], "P1 advises one in custody — café détente")
        self.assertIs(f["arrest_1_lodged"], True)
        self.assertEqual(f["arrest_1_charged"], "13 V.S.A. § 1042")
        t = read_fields(fixture("traffic-filled-incremental.pdf"))  # values live in an incremental update
        self.assertEqual(t["Plate Number"], "XYZ789")
        self.assertEqual(t["Operator Name"], "Dee Driver")
        e = read_fields(fixture("ems-filled.pdf"))
        self.assertEqual(e["call_origin"], "911")
        self.assertEqual(e["unit_1_arrived_hospital"], "0847")

    def test_blank_form_and_garbage(self):
        blank = read_fields(template("ems-call-sheet.pdf"))
        self.assertEqual(len(blank), 36)
        self.assertFalse(any(blank.values()))
        with self.assertRaises(PdfError):
            read_fields(b"not a pdf at all")
        with self.assertRaises(PdfError):
            read_fields(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF")

    def test_fill_round_trip(self):
        vals = {"nature_incident": "STRUCT - Structure fire (attic)", "agency": "Montpelier Fire Department",
                "call_origin": "Phone", "unit_1": "E1", "unit_1_dispatched": "23:59",
                "incident_location": "100 Main St \\ rear (alley)",
                "dispatch_summary": "Line one\nLine two — smoke showing, crew « inside ». " + "More text. " * 200}
        out = fill_form(template("fire-call-sheet.pdf"), vals)
        self.assertTrue(out.startswith(template("fire-call-sheet.pdf")))  # incremental: original bytes untouched
        got = read_fields(out)
        for k, v in vals.items():
            self.assertEqual(got[k], v, k)
        self.assertEqual(got["unit_2"], "")
        # Filling an already-filled sheet again replaces the values.
        again = read_fields(fill_form(out, {"unit_1": "E2"}))
        self.assertEqual(again["unit_1"], "E2")
        self.assertEqual(again["nature_incident"], vals["nature_incident"])
        with self.assertRaises(PdfError):
            fill_form(template("fire-call-sheet.pdf"), {"no_such_field": "x"})

    def test_reads_compressed_object_streams(self):
        """Forms saved by newer software keep fields inside compressed object streams + an xref stream."""
        objs = {
            1: b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R 5 0 R] >> >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Annots [4 0 R 5 0 R] >>",
            4: b"<< /FT /Tx /T (nature_incident) /V (CARDIAC \\(arrest\\)) /Subtype /Widget /Rect [0 0 1 1] >>",
            5: b"<< /FT /Tx /T <FEFF0075006E00690074005F0031> /V <FEFF0041003120AC> /Subtype /Widget /Rect [0 0 1 1] >>",
        }
        header, body = [], b""
        for n, o in objs.items():
            header.append(b"%d %d" % (n, len(body)))
            body += o + b"\n"
        hdr = b" ".join(header) + b"\n"
        content = zlib.compress(hdr + body)
        out = bytearray(b"%PDF-1.5\n")
        ostm_off = len(out)
        out += (b"6 0 obj\n<< /Type /ObjStm /N 5 /First %d /Filter /FlateDecode /Length %d >>\nstream\n"
                % (len(hdr), len(content))) + content + b"\nendstream\nendobj\n"
        xref_off = len(out)
        rows = [b"\x00\x00\x00\x00\xff\xff"] + [bytes([2]) + (6).to_bytes(4, "big") + bytes([i]) for i in range(5)]
        rows.append(bytes([1]) + ostm_off.to_bytes(4, "big") + b"\x00")
        rows.append(bytes([1]) + xref_off.to_bytes(4, "big") + b"\x00")
        data = zlib.compress(b"".join(rows))
        out += (b"7 0 obj\n<< /Type /XRef /Size 8 /W [1 4 1] /Root 1 0 R /Filter /FlateDecode /Length %d >>\nstream\n"
                % len(data)) + data + b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % xref_off
        f = read_fields(bytes(out))
        self.assertEqual(f, {"nature_incident": "CARDIAC (arrest)", "unit_1": "A1€"})


class FormsApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cfg = Config(None, {
            "server": {"host": "127.0.0.1", "port": "0", "allow_insecure_http": "true"},
            "storage": {"db_path": os.path.join(cls.tmp.name, "f.sqlite3"), "backup_dir": ""},
            "archive": {"dir": os.path.join(cls.tmp.name, "Calls")},
            "security": {"require_mfa": "false"},
            "agency": {"name": "Montpelier Police Department", "case_prefix": "MPD"},
            "callsheets": {"fire_agency": "Montpelier Fire Department", "ems_agency": "Montpelier Ambulance"},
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
        for code, typ in (("E1", "ENGINE"), ("A1", "AMBULANCE_ALS"), ("A2", "AMBULANCE_ALS"), ("P1", "PATROL")):
            cls.a.call("POST", "/api/admin/units", {"unit_code": code, "unit_type": typ})
        cls.units = {u["unit_code"]: u for u in cls.a.call("GET", "/api/admin/units")["units"]}

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def imp(self, name, commit, expect=200, data=None):
        return self.a.call("POST", "/api/import/forms", {"filename": name, "data": b64(data or fixture(name)),
                                                         "commit": commit}, expect=expect)

    # --- import -----------------------------------------------------------------------------------------------
    def test_preview_writes_nothing_then_commit_and_duplicate(self):
        before = len(self.a.call("GET", "/api/import/history")["imports"])
        r = self.imp("mpd-filled.pdf", False)
        p = r["preview"]
        self.assertEqual(p["form"], "MPD Call Sheet")
        self.assertEqual(p["case_number"], "26MPD-00117")
        self.assertEqual(p["call_type"], "DOMESTIC")
        self.assertEqual({x["role"] for x in p["persons"]} >= {"VICTIM"}, True)
        self.assertEqual(len(p["arrests"]), 1)
        self.assertNotIn("call_id", r)
        self.assertEqual(len(self.a.call("GET", "/api/import/history")["imports"]), before)  # preview only
        r = self.imp("mpd-filled.pdf", True)
        d = self.a.call("GET", f"/api/calls/{r['call_id']}")
        self.assertEqual(d["call"]["status"], "CLOSED")
        self.assertEqual(d["call"]["case_number"], "26MPD-00117")
        self.assertEqual(d["call"]["location_address"], "12 Barre Street, Apt 2")
        self.assertTrue(any(v["plate"] == "ABC 123" and v["plate_state"] == "VT" for v in d["vehicles"]))
        self.assertTrue(any("P1 advises one in custody" in n["text"] for n in d["narrative"]))
        self.assertEqual(len(self.a.call("GET", "/api/import/history")["imports"]), before + 1)
        dup = self.imp("mpd-filled.pdf", True, expect=409)
        self.assertIn(r["call_number"], dup["error"])

    def test_import_ems_and_traffic(self):
        r = self.imp("ems-filled.pdf", True)
        d = self.a.call("GET", f"/api/calls/{r['call_id']}")
        self.assertEqual(d["call"]["discipline"], "EMS")
        self.assertEqual(d["call"]["source"], "911")
        u = d["units"][0]
        self.assertEqual(u["unit_code"], "A1")
        self.assertTrue(all(u[k] for k in ("dispatched_at", "enroute_at", "onscene_at", "transport_at",
                                           "at_hospital_at", "cleared_at")))
        t = self.imp("traffic-filled-incremental.pdf", True)
        d = self.a.call("GET", f"/api/calls/{t['call_id']}")
        self.assertEqual(d["call"]["call_type"], "TS")
        self.assertTrue(any(v["plate"] == "XYZ789" and v["plate_state"] == "NH" for v in d["vehicles"]))

    def test_import_rejects_non_forms_and_needs_permission(self):
        self.imp("x.pdf", False, expect=400, data=b"%PDF-1.4 nothing here")
        self.a.call("POST", "/api/import/forms", {"filename": "x.pdf", "data": "***", "commit": False}, expect=400)
        self.a.call("POST", "/api/admin/users", {"username": "disp1", "full_name": "Disp", "role": "dispatcher",
                                                 "password": "Temp-Password-99"})
        cl = Client(self.base)
        cl.login("disp1", "Temp-Password-99")
        cl.call("POST", "/api/me/password", {"current_password": "Temp-Password-99", "new_password": "New-Password-4567"})
        cl.call("POST", "/api/import/forms", {"filename": "ems-filled.pdf", "data": b64(fixture("ems-filled.pdf"))},
                expect=403)

    # --- call sheets ------------------------------------------------------------------------------------------
    def status(self, code, status, call_id=None):
        self.a.call("POST", f"/api/units/{self.units[code]['id']}/status", {"status": status, "call_id": call_id})

    def test_ems_call_sheet_from_call(self):
        r = self.a.call("POST", "/api/calls", {
            "call_type": "MEDICAL", "source": "911", "location_address": "18 Spring St", "caller_name": "Pat Caller",
            "narrative": "68 y/o male, chest pain (radiating).", "assign_units": [self.units["A1"]["id"], self.units["P1"]["id"]]})
        cid = r["id"]
        for st in ("ENROUTE", "ONSCENE", "TRANSPORT", "AT_HOSPITAL"):
            self.status("A1", st, cid)
        d = self.a.call("GET", f"/api/calls/{cid}")
        self.assertEqual(d["callsheets"], ["EMS"])
        self.a.call("POST", f"/api/calls/{cid}/close", {"disposition": "TRANSPORT"})
        pdf = self.a.call("GET", f"/api/calls/{cid}/callsheet/ems", raw=True)
        if os.environ.get("CAD_SAVE_SHEET"):
            with open(os.environ["CAD_SAVE_SHEET"], "wb") as fh:
                fh.write(pdf)
        f = read_fields(pdf)
        self.assertEqual(f["unit_1"], "A1")  # only the ambulance, not the police unit
        self.assertEqual(f["unit_2"], "")
        self.assertTrue(f["unit_1_enroute_hospital"] and f["unit_1_arrived_hospital"] and f["unit_1_clear_return"])
        self.assertTrue(f["nature_incident"].startswith("MEDICAL"))
        self.assertEqual(f["agency"], "Montpelier Ambulance")
        self.assertEqual(f["call_origin"], "911")
        self.assertEqual(f["incident_location"].split(",")[0], "18 Spring St")
        self.assertIn(r["call_number"], f["dispatch_summary"])
        self.assertIn("chest pain (radiating)", f["dispatch_summary"])
        self.assertIn("Disposition: TRANSPORT", f["dispatch_summary"])
        self.assertRegex(f["dispatch_time"], r"^\d\d:\d\d$")
        # A Fire sheet is available too on request, but not offered for this call.
        self.a.call("GET", f"/api/calls/{cid}/callsheet/fire", raw=True)
        self.a.call("GET", f"/api/calls/{cid}/callsheet/police", expect=404)
        # The archive saves the filled sheet next to the call once it's closed.
        self.app.archiver.sweep()
        files = [os.path.join(dp, n) for dp, _, fs in os.walk(self.app.archiver.dir) for n in fs]
        sheet = [x for x in files if x.endswith(f"{r['call_number']}-EMS-Call-Sheet.pdf")]
        self.assertEqual(len(sheet), 1)
        with open(sheet[0], "rb") as fh:
            self.assertEqual(read_fields(fh.read())["unit_1"], "A1")
        self.assertFalse(any(x.endswith(f"{r['call_number']}-Fire-Call-Sheet.pdf") for x in files))

    def test_fire_sheet_lists_more_than_four_units_in_summary(self):
        codes = ["E1"] + [f"E{i}" for i in range(2, 7)]
        for code in codes[1:]:
            self.a.call("POST", "/api/admin/units", {"unit_code": code, "unit_type": "ENGINE"})
        self.units = {u["unit_code"]: u for u in self.a.call("GET", "/api/admin/units")["units"]}
        r = self.a.call("POST", "/api/calls", {"call_type": "STRUCT", "location_address": "100 Main St",
                                               "assign_units": [self.units[c]["id"] for c in codes]})
        f = read_fields(self.a.call("GET", f"/api/calls/{r['id']}/callsheet/fire", raw=True))
        self.assertEqual([f[f"unit_{i}"] for i in range(1, 5)], codes[:4])
        self.assertIn("Also: E5", f["dispatch_summary"])
        self.assertIn("Also: E6", f["dispatch_summary"])
        self.assertEqual(f["agency"], "Montpelier Fire Department")
        self.assertEqual(self.a.call("GET", f"/api/calls/{r['id']}")["callsheets"], ["FIRE"])

    def test_summary_without_units(self):
        rec = {"call_number": "26MPD0009", "priority": 2, "narrative": [], "units": [], "call_type": "X",
               "call_type_desc": "", "received_at": "2026-11-29T12:00:00Z", "discipline": "FIRE"}
        v = callsheet.values(rec, "FIRE")
        self.assertEqual(v["dispatch_time"], "")
        self.assertNotIn("unit_1", v)


if __name__ == "__main__":
    unittest.main()
