"""Import MPD's interim call sheets (fillable PDFs) into CapitalCAD.

Supported forms (recognized by their field names):
  * MPD Call Sheet - Expanded Initial Dispatch   (case info, officers, people, vehicles, arrests, notes)
  * MPD Traffic Stop Call Sheet                  (operator, vehicle, registered owner, timeline, tow)
  * EMS Call Sheet / Fire Call Sheet             (nature, agency, origin, unit times, summary)

Each file becomes one closed, back-entered call with unit times, narrative, people and vehicles (linked to
person/vehicle records, created when not on file) and arrests. A full copy of every filled-in field is also
kept in the call narrative, so nothing on the form is lost even where CapitalCAD has no matching field.
Files are fingerprinted (SHA-256) so the same file can't be imported twice.
"""
import hashlib
import re
from datetime import date, datetime, timedelta

from .api import ApiError, add_narrative, issue_number, local_year, require, s, _r, ROUTES
from .pdfforms import PdfError, read_fields
from .rms import _fields as rms_fields, _insert as rms_insert
from .util import now_iso, plate_key

STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
             "OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC QC ON NB NS".split())
FORM_NAMES = {"MPD": "MPD Call Sheet", "TRAFFIC": "MPD Traffic Stop Call Sheet", "EMS": "EMS Call Sheet",
              "FIRE": "Fire Call Sheet"}

# keyword -> call type code (checked in order; first hit wins)
TYPE_KEYWORDS = [
    ("traffic stop", "TS"), ("structure fire", "STRUCT"), ("vehicle fire", "VEHFIRE"), ("car fire", "VEHFIRE"),
    ("brush", "BRUSH"), ("grass fire", "BRUSH"), ("fire alarm", "FIREALARM"), ("carbon monoxide", "CO"),
    ("co alarm", "CO"), ("co detector", "CO"), ("gas", "GAS"), ("hazmat", "HAZMAT"), ("wires", "WIRES"),
    ("extrication", "EXTRIC"), ("water rescue", "WATERRES"), ("ice rescue", "WATERRES"), ("smoke", "FIRE"),
    ("chest pain", "CARDIAC"), ("cardiac", "CARDIAC"), ("breathing", "BREATH"), ("unconscious", "UNCON"),
    ("unresponsive", "UNCON"), ("stroke", "STROKE"), ("seizure", "SEIZURE"), ("diabetic", "DIABETIC"),
    ("lift assist", "LIFTASSIST"), ("fall", "FALL"), ("overdose", "OVERDOSE"), ("sick", "SICK"),
    ("injury", "TRAUMA"), ("transfer", "IFT"), ("domestic", "DOMESTIC"), ("assault", "ASSAULT"),
    ("burglar", "BURG"), ("break-in", "BURG"), ("larceny", "LARCENY"), ("theft", "LARCENY"), ("shoplift", "LARCENY"),
    ("alarm", "ALARM"), ("crash with injur", "MVAINJ"), ("accident with injur", "MVAINJ"), ("mva", "MVA"),
    ("crash", "MVA"), ("accident", "MVA"), ("dui", "DUI"), ("impaired", "DUI"), ("welfare", "WELFARE"),
    ("suspicious", "SUSP"), ("noise", "DISTURB"), ("disturb", "DISTURB"), ("disorderly", "DISORD"),
    ("mental", "MENTAL"), ("missing", "MISSING"), ("trespass", "TRESPASS"), ("parking", "PARKING"),
    ("animal", "ANIMAL"), ("dog", "ANIMAL"), ("fraud", "FRAUD"), ("scam", "FRAUD"), ("harass", "HARASS"),
    ("threat", "THREAT"), ("weapon", "WEAPON"), ("gun", "WEAPON"), ("911 hang", "911HANG"), ("hang up", "911HANG"),
    ("open line", "911HANG"), ("warrant", "WARRANT"), ("vandal", "PROPDMG"), ("damage", "PROPDMG"),
    ("check", "CHECK"), ("civil", "CIVIL"), ("assist", "ASSIST"), ("medical", "MEDICAL"),
]
DISPO_KEYWORDS = [("arrest", "ARREST"), ("custody", "ARREST"), ("citation", "CITATION"), ("ticket", "CITATION"),
                  ("cited", "CITATION"), ("warning", "WARNING"), ("warned", "WARNING"), ("report", "REPORT"),
                  ("transport", "TRANSPORT"), ("refus", "REFUSAL"), ("extinguish", "EXTINGUISHED"),
                  ("false alarm", "FALSEALARM"), ("unfounded", "UNFOUNDED"), ("gone on arrival", "GOA"), ("goa", "GOA"),
                  ("unable to locate", "UTL"), ("utl", "UTL"), ("advised", "ADVISED"), ("mediat", "ADVISED"),
                  ("assist", "ASSISTED"), ("cancel", "CANCELLED"), ("no action", "NOACTION"), ("referr", "REFERRED")]
PERSON_ROLE_WORDS = [("arrest", "ARRESTEE"), ("suspect", "SUSPECT"), ("victim", "VICTIM"), ("witness", "WITNESS"),
                     ("complain", "COMPLAINANT"), ("reporting", "COMPLAINANT"), ("rp", "COMPLAINANT"), ("caller", "CALLER"),
                     ("driver", "DRIVER"), ("operator", "DRIVER"), ("passenger", "PASSENGER"), ("owner", "OWNER"),
                     ("missing", "MISSING"), ("patient", "PATIENT"), ("subject", "SUBJECT")]
VEHICLE_ROLE_WORDS = [("suspect", "SUSPECT"), ("victim", "VICTIM"), ("stolen", "STOLEN"), ("recover", "RECOVERED"),
                      ("tow", "TOWED"), ("abandon", "ABANDONED")]


# ---------------------------------------------------------------------------
# Value parsing
# ---------------------------------------------------------------------------
def parse_date(v):
    v = (v or "").strip()
    if not v:
        return None
    v = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", v)
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%m-%d-%Y", "%m-%d-%y", "%m.%d.%Y", "%B %d, %Y", "%b %d, %Y",
                "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            pass
    return None


def parse_time(v):
    """'2147', '21:47', '9:05', '3:15 PM', '0812hrs' -> (hour, minute) or None."""
    v = (v or "").strip().lower().replace(".", ":")
    if not v:
        return None
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})(?::\d{2})?\s*(hrs?|hours)?\s*([ap])?\.?m?\.?", v)
    if not m:
        m2 = re.fullmatch(r"(\d{1,2})\s*([ap])\.?m?\.?", v)
        if not m2:
            return None
        h, mi, ap = int(m2.group(1)), 0, m2.group(2)
    else:
        h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(4)
    if ap == "p" and h < 12:
        h += 12
    if ap == "a" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    return h, mi


def to_iso(d, hm, not_before=None):
    """Local date + (h, m) -> UTC ISO. Rolls to the next day when the time is before 'not_before' (midnight)."""
    if not d or not hm:
        return None
    local = datetime(d.year, d.month, d.day, hm[0], hm[1]).astimezone()
    iso = local.astimezone().astimezone(tz=None)
    out = iso.astimezone(__import__("datetime").timezone.utc)
    if not_before:
        nb = datetime.fromisoformat(not_before.replace("Z", "+00:00"))
        while out < nb - timedelta(hours=1):
            out += timedelta(days=1)
    return out.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def split_name(v):
    v = " ".join((v or "").split())
    if not v:
        return None, None
    if "," in v:
        last, first = [x.strip() for x in v.split(",", 1)]
        return last or None, first or None
    parts = v.split(" ")
    if len(parts) == 1:
        return parts[0], None
    return parts[-1], " ".join(parts[:-1])


def split_plate(v):
    """'ABC 123 VT' -> ('ABC 123', 'VT')."""
    v = " ".join((v or "").split()).upper()
    if not v:
        return None, None
    parts = v.split(" ")
    if len(parts) > 1 and parts[-1] in STATES:
        return " ".join(parts[:-1]), parts[-1]
    return v, None


def first_match(text, table, default=None):
    t = (text or "").lower()
    for word, code in table:
        if re.search(r"\b" + re.escape(word), t):
            return code
    return default


# ---------------------------------------------------------------------------
# Form recognition & normalization into one common "plan"
# ---------------------------------------------------------------------------
def detect(fields, filename=""):
    names = set(fields)
    if {"case_number", "person_1_name", "officer_1_1"} <= names:
        return "MPD"
    if {"Plate Number", "Operator Name", "Stop Time"} <= names:
        return "TRAFFIC"
    if {"nature_incident", "unit_1_dispatched", "unit_1_arrived_hospital"} <= names:
        hint = f"{filename} {fields.get('agency', '')} {fields.get('nature_incident', '')}".lower()
        if re.search(r"\b(ems|ambulance|rescue squad|medic)", hint):
            return "EMS"
        if re.search(r"\bfire\b|\bfd\b", hint):
            return "FIRE"
        hit = first_match(fields.get("nature_incident"), TYPE_KEYWORDS)
        if hit in ("CARDIAC", "BREATH", "UNCON", "STROKE", "SEIZURE", "DIABETIC", "FALL", "OVERDOSE", "SICK",
                   "TRAUMA", "IFT", "LIFTASSIST", "MEDICAL"):
            return "EMS"
        return "FIRE"
    return None


def _v(f, k):
    v = f.get(k)
    return v.strip() if isinstance(v, str) else v


def normalize(kind, f):
    """Turn the form's fields into a common structure. Times stay as raw text here; resolved later."""
    p = {"kind": kind, "units": [], "notes": [], "persons": [], "vehicles": [], "arrests": [], "warnings": []}
    if kind == "MPD":
        p.update(case_number=_v(f, "case_number"), type_text=_v(f, "call_type"), date=_v(f, "date"), time=_v(f, "time"),
                 location=_v(f, "location"), summary=None, discipline="POLICE", source=None,
                 disposition_text=_v(f, "outcome_stop"))
        if _v(f, "initial_dispatch"):
            p["notes"].append((None, "Initial dispatch: " + _v(f, "initial_dispatch")))
        for i in range(1, 7):
            who = _v(f, f"officer_{i}_1")
            if who:
                p["units"].append({"who": who, "dispatched": _v(f, f"officer_{i}_2"), "enroute": _v(f, f"officer_{i}_3"),
                                   "onscene": _v(f, f"officer_{i}_4"), "cleared": _v(f, f"officer_{i}_5")})
                if _v(f, f"officer_{i}_6"):
                    p["notes"].append((_v(f, f"officer_{i}_4") or _v(f, f"officer_{i}_2"),
                                       f"{who}: secondary location {_v(f, f'officer_{i}_6')}"))
        for i in range(1, 50):
            if f"person_{i}_name" not in f:
                break
            if _v(f, f"person_{i}_name"):
                p["persons"].append({"name": _v(f, f"person_{i}_name"), "dob": _v(f, f"person_{i}_dob"),
                                     "address": _v(f, f"person_{i}_address"), "phone": _v(f, f"person_{i}_phone"),
                                     "role_text": _v(f, f"person_{i}_involvement"), "reason": _v(f, f"person_{i}_mailing"),
                                     "dl": _v(f, f"person_{i}_pid")})
        for i in range(1, 50):
            if f"veh_{i}_plate" not in f:
                break
            if any(_v(f, f"veh_{i}_{k}") for k in ("plate", "vin", "make", "model")):
                plate, st = split_plate(_v(f, f"veh_{i}_plate"))
                p["vehicles"].append({"plate": plate, "state": st, "year": _v(f, f"veh_{i}_year"),
                                      "make": _v(f, f"veh_{i}_make"), "model": _v(f, f"veh_{i}_model"),
                                      "color": _v(f, f"veh_{i}_color"), "vin": _v(f, f"veh_{i}_vin"),
                                      "role_text": _v(f, f"veh_{i}_reason"), "owner": _v(f, f"veh_{i}_owner")})
        for i in range(1, 10):
            if f"arrest_{i}_arrestee" not in f:
                break
            if _v(f, f"arrest_{i}_arrestee"):
                p["arrests"].append({"name": _v(f, f"arrest_{i}_arrestee"), "dob": _v(f, f"arrest_{i}_dob"),
                                     "date": _v(f, f"arrest_{i}_date"), "time": _v(f, f"arrest_{i}_time"),
                                     "location": _v(f, f"arrest_{i}_location"),
                                     "location_type": _v(f, f"arrest_{i}_locationtype"),
                                     "offense": _v(f, f"arrest_{i}_offense"), "statute": _v(f, f"arrest_{i}_charged"),
                                     "court_date": _v(f, f"arrest_{i}_citedate"), "victim": _v(f, f"arrest_{i}_victim"),
                                     "armed": bool(f.get(f"arrest_{i}_armed")), "lodged": bool(f.get(f"arrest_{i}_lodged"))})
        for i in range(1, 100):
            if f"dispatch_note_{i}" not in f:
                break
            if _v(f, f"dispatch_note_{i}"):
                p["notes"].append((_v(f, f"dispatch_timestamp_{i}"), _v(f, f"dispatch_note_{i}")))
    elif kind == "TRAFFIC":
        p.update(case_number=_v(f, "Case Number"), type_text="Traffic Stop", date=_v(f, "Date"), time=_v(f, "Stop Time"),
                 location=_v(f, "Stop Location"), summary=None, discipline="POLICE", source="OFFICER",
                 disposition_text=_v(f, "Disposition"))
        if _v(f, "Officer / Unit"):
            p["units"].append({"who": _v(f, "Officer / Unit"), "dispatched": _v(f, "Stop Time"),
                               "onscene": _v(f, "Stop Time"), "cleared": _v(f, "Clear Time")})
        if _v(f, "Operator Name"):
            p["persons"].append({"name": _v(f, "Operator Name"), "dob": _v(f, "Date of Birth"),
                                 "address": _v(f, "Operator Address"), "role_text": "Driver",
                                 "dl": _v(f, "Driver License Number"), "dl_state": _v(f, "License State"),
                                 "reason": f"Operator status: {_v(f, 'Operator Status')}" if _v(f, "Operator Status") else None})
        if _v(f, "Registered Owner Name") and _v(f, "Registered Owner Name") != _v(f, "Operator Name"):
            p["persons"].append({"name": _v(f, "Registered Owner Name"), "dob": _v(f, "Registered Owner DOB"),
                                 "address": _v(f, "Registered Owner Address"), "role_text": "Owner"})
        if any(_v(f, k) for k in ("Plate Number", "VIN", "Make")):
            towed = _v(f, "Tow Service / Company") or _v(f, "Towed To / Destination")
            p["vehicles"].append({"plate": _v(f, "Plate Number"), "state": _v(f, "Plate State"), "year": _v(f, "Year"),
                                  "make": _v(f, "Make"), "model": _v(f, "Model"), "color": _v(f, "Color"),
                                  "style": _v(f, "Body Type"), "vin": _v(f, "VIN"),
                                  "role_text": "Towed" if towed else "Involved",
                                  "owner": _v(f, "Registered Owner Name"),
                                  "notes": "; ".join(x for x in (
                                      f"Registration: {_v(f, 'Registration Status')}" if _v(f, "Registration Status") else "",
                                      f"Towed by {_v(f, 'Tow Service / Company')}" if _v(f, "Tow Service / Company") else "",
                                      f"to {_v(f, 'Towed To / Destination')}" if _v(f, "Towed To / Destination") else "") if x)})
        for i in range(1, 50):
            if f"Dispatch Note {i}" not in f:
                break
            if _v(f, f"Dispatch Note {i}"):
                p["notes"].append((_v(f, f"Timestamp {i}"), _v(f, f"Dispatch Note {i}")))
        if _v(f, "Dispatcher"):
            p["notes"].append((None, f"Dispatcher on the paper sheet: {_v(f, 'Dispatcher')}"))
    else:  # EMS / FIRE
        origin = (f.get("call_origin") or "")
        if isinstance(origin, list):
            origin = origin[0] if origin else ""
        p.update(case_number=None, type_text=_v(f, "nature_incident"), date=_v(f, "incident_date"),
                 time=_v(f, "call_received_time") or _v(f, "dispatch_time"), location=_v(f, "incident_location"),
                 summary=_v(f, "dispatch_summary"), discipline=kind, disposition_text=_v(f, "dispatch_summary"),
                 source={"911": "911", "phone": "PHONE", "in person": "WALK_IN"}.get(origin.strip().lower()))
        if _v(f, "agency"):
            p["notes"].append((None, f"Agency: {_v(f, 'agency')}"))
        for i in range(1, 20):
            if f"unit_{i}" not in f:
                break
            if _v(f, f"unit_{i}"):
                p["units"].append({"who": _v(f, f"unit_{i}"), "dispatched": _v(f, f"unit_{i}_dispatched") or _v(f, "dispatch_time"),
                                   "enroute": _v(f, f"unit_{i}_enroute"), "onscene": _v(f, f"unit_{i}_on_scene"),
                                   "transport": _v(f, f"unit_{i}_enroute_hospital"),
                                   "at_hospital": _v(f, f"unit_{i}_arrived_hospital"),
                                   "cleared": _v(f, f"unit_{i}_clear_return")})
    return p


# ---------------------------------------------------------------------------
# Matching against what's already in CapitalCAD
# ---------------------------------------------------------------------------
def match_call_type(c, agency_id, text, discipline):
    types = c.execute("SELECT code, description, discipline FROM call_types WHERE agency_id=? AND active=1",
                      (agency_id,)).fetchall()
    codes = {t["code"]: t for t in types}
    t = (text or "").strip()
    if t.upper() in codes:
        return t.upper(), True
    for tt in types:
        if t and tt["description"].lower() == t.lower():
            return tt["code"], True
    hit = first_match(t, TYPE_KEYWORDS)
    if hit == "ALARM" and discipline == "FIRE":
        hit = "FIREALARM"
    if hit in codes:
        return hit, True
    return "OTHER", False


def find_unit(c, agency_id, who):
    """Return (unit_row or None, code to create, officer name)."""
    toks = re.split(r"[\s,/]+", who.strip())
    for tok in toks:
        u = c.execute("SELECT * FROM units WHERE agency_id=? AND unit_code=? COLLATE NOCASE", (agency_id, tok.upper())).fetchone()
        if u:
            rest = who.replace(tok, "", 1).strip(" ,-/")
            return u, u["unit_code"], rest or None
    if re.fullmatch(r"[A-Za-z0-9-]{1,8}", who.strip()):
        return None, who.strip().upper(), None
    last = re.sub(r"[^A-Z0-9]", "", (toks[-1] if toks else "X").upper())[:8] or "UNIT"
    return None, f"IMP-{last}", who.strip()


# ---------------------------------------------------------------------------
# Build the import plan (preview) and commit it
# ---------------------------------------------------------------------------
def build_plan(c, req, fields, filename, kind=None):
    kind = kind or detect(fields, filename)
    if not kind:
        raise ApiError(400, "This PDF isn't one of the recognized call sheets (MPD, Traffic Stop, EMS or Fire).")
    p = normalize(kind, fields)
    aid = req.app.agency_id
    d = parse_date(p["date"])
    if not d:
        raise ApiError(400, f"The form's date '{p['date'] or ''}' couldn't be read. Use a format like 11/24/2026.")
    hm = parse_time(p["time"])
    if not hm:
        p["warnings"].append(f"No readable call time ('{p['time'] or ''}'); midnight was used.")
        hm = (0, 0)
    received = to_iso(d, hm)
    if datetime.fromisoformat(received.replace("Z", "+00:00")) > datetime.now().astimezone() + timedelta(minutes=10):
        raise ApiError(400, "The form's date and time are in the future.")
    p["received_at"] = received
    p["call_type"], matched = match_call_type(c, aid, p["type_text"], p["discipline"])
    if not matched and p["type_text"]:
        p["warnings"].append(f"Call type '{p['type_text']}' didn't match a CapitalCAD type; it will be OTHER "
                             f"(the original wording is kept in the narrative).")
    times = []
    for u in p["units"]:
        row, code, officer = find_unit(c, aid, u["who"])
        u["unit_code"], u["officer_name"], u["exists"] = code, officer or (row["officer_name"] if row else None), bool(row)
        if not row:
            p["warnings"].append(f"Unit '{u['who']}' isn't set up in CapitalCAD; it will be added as inactive unit {code}.")
        prev = received
        for k in ("dispatched", "enroute", "onscene", "transport", "at_hospital", "cleared"):
            raw = u.get(k)
            if not raw:
                u[k + "_at"] = None
                continue
            t = parse_time(raw)
            if not t:
                p["warnings"].append(f"{code}: time '{raw}' couldn't be read and was left out.")
                u[k + "_at"] = None
                continue
            u[k + "_at"] = to_iso(d, t, not_before=prev)
            prev = u[k + "_at"]
            times.append(prev)
    notes = []
    for ts_raw, text_ in p["notes"]:
        t = parse_time(ts_raw) if ts_raw else None
        notes.append((to_iso(d, t, not_before=received) if t else received, text_))
    p["notes"] = notes
    p["closed_at"] = max(times + [received])
    p["disposition"] = first_match(p.get("disposition_text"), DISPO_KEYWORDS)
    if p["arrests"] and not p["disposition"]:
        p["disposition"] = "ARREST"
    if not p["disposition"]:
        p["disposition"] = "IMPORTED"
    for per in p["persons"]:
        per["last_name"], per["first_name"] = split_name(per["name"])
        per["dob_iso"] = parse_date(per.get("dob")).isoformat() if parse_date(per.get("dob")) else None
        if per.get("dob") and not per["dob_iso"]:
            p["warnings"].append(f"{per['name']}: date of birth '{per['dob']}' couldn't be read; kept in notes.")
        per["role"] = first_match(per.get("role_text"), PERSON_ROLE_WORDS, "OTHER" if per.get("role_text") else "SUBJECT")
    for v in p["vehicles"]:
        v["role"] = first_match(v.get("role_text"), VEHICLE_ROLE_WORDS, "INVOLVED")
        if v.get("state"):
            v["state"] = v["state"].strip().upper()[:2]
    for a in p["arrests"]:
        a["last_name"], a["first_name"] = split_name(a["name"])
        ad = parse_date(a.get("date")) or d
        at = parse_time(a.get("time"))
        a["arrested_at"] = to_iso(ad, at or hm, not_before=received if ad == d else None)
        a["dob_iso"] = parse_date(a.get("dob")).isoformat() if parse_date(a.get("dob")) else None
        cd = parse_date(a.get("court_date"))
        a["court_date_iso"] = cd.isoformat() if cd else None
    if p.get("case_number"):
        dup = c.execute("SELECT call_number FROM calls WHERE agency_id=? AND case_number=?", (aid, p["case_number"])).fetchone()
        if dup:
            p["warnings"].append(f"Case number {p['case_number']} is already on call {dup[0]}; it will still be recorded.")
    p["form"] = FORM_NAMES[kind]
    p["fields"] = {k: v for k, v in fields.items() if v not in ("", None, False, [])}
    return p


def _person_record(c, req, per):
    last, first = per.get("last_name"), per.get("first_name")
    if not last:
        return None
    r = c.execute("SELECT id FROM rms_persons WHERE agency_id=? AND active=1 AND last_name=? COLLATE NOCASE"
                  " AND COALESCE(first_name,'')=? COLLATE NOCASE AND COALESCE(dob,'')=COALESCE(?, COALESCE(dob,''))"
                  " ORDER BY id LIMIT 1", (req.app.agency_id, last, first or "", per.get("dob_iso"))).fetchone()
    if r:
        return r[0]
    body = {"last_name": last, "first_name": first, "dob": per.get("dob_iso"), "address": per.get("address"),
            "phone": per.get("phone"), "dl_number": per.get("dl"), "dl_state": per.get("dl_state")}
    return rms_insert(c, req, "persons", rms_fields(c, req, "persons", {k: v for k, v in body.items() if v}, partial=False))


def _vehicle_record(c, req, v):
    pk = plate_key(v.get("plate"))
    if pk:
        r = c.execute("SELECT id FROM rms_vehicles WHERE agency_id=? AND active=1 AND plate_key=?"
                      " AND (? IS NULL OR plate_state IS NULL OR plate_state=?) LIMIT 1",
                      (req.app.agency_id, pk, v.get("state"), v.get("state"))).fetchone()
        if r:
            return r[0]
    elif v.get("vin"):
        r = c.execute("SELECT id FROM rms_vehicles WHERE agency_id=? AND vin=? LIMIT 1", (req.app.agency_id, v["vin"])).fetchone()
        if r:
            return r[0]
    else:
        return None
    body = {"plate": v.get("plate"), "plate_state": v.get("state"), "vin": (v.get("vin") or "")[:17] or None,
            "year": (v.get("year") or "")[:4] or None, "make": v.get("make"), "model": v.get("model"),
            "style": v.get("style"), "color": v.get("color")}
    return rms_insert(c, req, "vehicles", rms_fields(c, req, "vehicles", {k: x for k, x in body.items() if x}, partial=False))


def commit_plan(c, req, p, filename, sha):
    aid = req.app.agency_id
    now = now_iso()
    if not c.execute("SELECT 1 FROM dispositions WHERE agency_id=? AND code='IMPORTED'", (aid,)).fetchone():
        c.execute("INSERT INTO dispositions(agency_id, code, description) VALUES (?, 'IMPORTED',"
                  " 'Imported from a paper/PDF call sheet')", (aid,))
    year = local_year(p["received_at"])
    number = issue_number(c, req.app, year, "call")
    summary = p.get("summary")
    if p["call_type"] == "OTHER" and p.get("type_text"):
        summary = (f"Original call type: {p['type_text']}. " + (summary or "")).strip()
    call_id = c.execute(
        "INSERT INTO calls(agency_id, call_number, case_number, status, received_at, call_type, priority, source,"
        " location_address, summary, disposition, closed_at, closed_by, created_by, created_at, updated_at,"
        " discipline, location_key) VALUES (?,?,?, 'CLOSED', ?,?,?,?,?,?,?,?,?,?,?,?,?, NULL)",
        (aid, number, p.get("case_number") or None, p["received_at"], p["call_type"],
         (c.execute("SELECT default_priority FROM call_types WHERE agency_id=? AND code=?", (aid, p["call_type"])).fetchone()
          or [3])[0], p.get("source") or "PHONE", p.get("location"), summary, p["disposition"], p["closed_at"],
         req.user["id"], req.user["id"], now, now, p["discipline"])).lastrowid
    from .rms import auto_link_place
    if p.get("location"):
        auto_link_place(c, req, call_id)
    add_narrative(c, req, call_id, f"Imported from {p['form']} ({filename}) by {req.user['username']}", "SYSTEM",
                  p["received_at"])
    for u in p["units"]:
        row = c.execute("SELECT * FROM units WHERE agency_id=? AND unit_code=? COLLATE NOCASE", (aid, u["unit_code"])).fetchone()
        if not row:
            from . import seed
            utype = {"FIRE": "ENGINE", "EMS": "AMBULANCE_ALS"}.get(p["discipline"], "PATROL")
            uid = c.execute("INSERT INTO units(agency_id, unit_code, description, unit_type, discipline, status, status_at,"
                            " active, officer_name) VALUES (?,?,?,?,?, 'OFF_DUTY', ?, 0, ?)",
                            (aid, u["unit_code"], "Added by form import", utype, seed.UNIT_TYPE_DISCIPLINE[utype], now,
                             u.get("officer_name"))).lastrowid
        else:
            uid = row["id"]
        c.execute("INSERT INTO call_units(call_id, unit_id, unit_code, officer_name, is_primary, dispatched_at, enroute_at,"
                  " onscene_at, transport_at, at_hospital_at, cleared_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (call_id, uid, u["unit_code"], u.get("officer_name"), 1 if u is p["units"][0] else 0,
                   u.get("dispatched_at") or p["received_at"], u.get("enroute_at"), u.get("onscene_at"),
                   u.get("transport_at"), u.get("at_hospital_at"), u.get("cleared_at") or p["closed_at"]))
    for at, text_ in p["notes"]:
        add_narrative(c, req, call_id, text_, "NOTE", at)
    for per in p["persons"]:
        rid = _person_record(c, req, per)
        notes = "; ".join(x for x in (per.get("reason"), f"Involvement on form: {per['role_text']}" if per.get("role_text") else "",
                                      f"DOB on form: {per['dob']}" if per.get("dob") and not per.get("dob_iso") else "") if x)
        c.execute("INSERT INTO call_persons(call_id, role, last_name, first_name, dob, address, phone, dl_number, dl_state,"
                  " notes, created_by, created_at, updated_at, rms_person_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (call_id, per["role"], per.get("last_name"), per.get("first_name"), per.get("dob_iso"), per.get("address"),
                   per.get("phone"), per.get("dl"), per.get("dl_state"), notes or None, req.user["id"], now, now, rid))
    for v in p["vehicles"]:
        rid = _vehicle_record(c, req, v)
        notes = "; ".join(x for x in (v.get("notes"), f"Owner: {v['owner']}" if v.get("owner") else "",
                                      f"Reason on form: {v['role_text']}" if v.get("role_text") else "") if x)
        c.execute("INSERT INTO call_vehicles(call_id, role, plate, plate_state, year, make, model, style, color, vin, notes,"
                  " created_by, created_at, updated_at, rms_vehicle_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (call_id, v["role"], (v.get("plate") or "").upper() or None, v.get("state"), (v.get("year") or "")[:4] or None,
                   v.get("make"), v.get("model"), v.get("style"), v.get("color"), (v.get("vin") or "").upper()[:17] or None,
                   notes or None, req.user["id"], now, now, rid))
    arrests = []
    for a in p["arrests"]:
        rid = _person_record(c, req, {"last_name": a["last_name"], "first_name": a["first_name"], "dob_iso": a["dob_iso"]})
        if not rid:
            continue
        anum = issue_number(c, req.app, local_year(a["arrested_at"]), "arrest")
        notes = "; ".join(x for x in (f"Location type: {a['location_type']}" if a.get("location_type") else "",
                                      f"Victim: {a['victim']}" if a.get("victim") else "",
                                      f"Cite/court date on form: {a['court_date']}" if a.get("court_date") and not a.get("court_date_iso") else "",
                                      "Armed (type not recorded on form)" if a.get("armed") else "") if x)
        aid_ = c.execute("INSERT INTO rpt_arrests(agency_id, arrest_number, call_id, rms_person_id, arrested_at, location,"
                         " arrest_type, armed_with, custody_status, court_date, notes, created_by, created_at, updated_at)"
                         " VALUES (?,?,?,?,?,?, 'O', ?, ?, ?, ?, ?, ?, ?)",
                         (aid, anum, call_id, rid, a["arrested_at"], a.get("location"), "90" if a.get("armed") else "01",
                          "LODGED" if a.get("lodged") else None, a.get("court_date_iso"), notes or None, req.user["id"],
                          now, now)).lastrowid
        if a.get("offense") or a.get("statute"):
            c.execute("INSERT INTO rpt_charges(arrest_id, statute, description) VALUES (?,?,?)",
                      (aid_, a.get("statute"), a.get("offense") or a.get("statute")))
        add_narrative(c, req, call_id, f"Arrest {anum}: {a['name']}", "SYSTEM", a["arrested_at"])
        arrests.append(anum)
    # Complete copy of the form, so nothing is lost
    lines = []
    for k, v in p["fields"].items():
        lines.append(f"{k}: {'Yes' if v is True else ', '.join(v) if isinstance(v, list) else v}")
    add_narrative(c, req, call_id, f"Original {p['form']} contents ({len(lines)} filled fields):\n" + "\n".join(lines),
                  "NOTE", p["received_at"])
    add_narrative(c, req, call_id, f"Call closed (imported). Disposition: {p['disposition']}", "SYSTEM", p["closed_at"])
    c.execute("INSERT INTO form_imports(agency_id, sha256, filename, form, call_id, imported_at, user_id)"
              " VALUES (?,?,?,?,?,?,?)", (aid, sha, filename, p["form"], call_id, now, req.user["id"]))
    req.app.db.audit(c, req.user, req.ip, "FORM_IMPORT", "call", call_id,
                     {"file": filename, "sha256": sha, "form": p["form"], "call_number": number, "arrests": arrests})
    return call_id, number, arrests


def preview_dict(p):
    return {"form": p["form"], "received_at": p["received_at"], "call_type": p["call_type"], "type_text": p.get("type_text"),
            "discipline": p["discipline"], "location": p.get("location"), "case_number": p.get("case_number"),
            "disposition": p["disposition"], "closed_at": p["closed_at"],
            "units": [{"code": u["unit_code"], "exists": u["exists"], "officer": u.get("officer_name"),
                       "times": {k: u.get(k + "_at") for k in ("dispatched", "enroute", "onscene", "transport",
                                                                "at_hospital", "cleared") if u.get(k + "_at")}}
                      for u in p["units"]],
            "persons": [{"name": x["name"], "role": x["role"], "dob": x.get("dob_iso")} for x in p["persons"]],
            "vehicles": [{"plate": x.get("plate"), "state": x.get("state"), "desc": " ".join(
                y for y in (x.get("year"), x.get("color"), x.get("make"), x.get("model")) if y), "role": x["role"]}
                for x in p["vehicles"]],
            "arrests": [{"name": a["name"], "offense": a.get("offense"), "at": a["arrested_at"]} for a in p["arrests"]],
            "notes": len(p["notes"]), "fields": len(p["fields"]), "warnings": p["warnings"]}


def import_file(req, data, filename, commit, kind=None):
    """Shared by the web page and the command line. Returns a dict describing the result."""
    sha = hashlib.sha256(data).hexdigest()
    db = req.app.db
    try:
        fields = read_fields(data)
    except PdfError as e:
        raise ApiError(400, f"Couldn't read {filename}: {e}")
    with db.tx() as c:
        prev = c.execute("SELECT f.imported_at, k.call_number FROM form_imports f JOIN calls k ON k.id=f.call_id"
                         " WHERE f.agency_id=? AND f.sha256=?", (req.app.agency_id, sha)).fetchone()
        if prev:
            raise ApiError(409, f"{filename} was already imported as call {prev['call_number']}.",
                           {"call_number": prev["call_number"]})
        p = build_plan(c, req, fields, filename, kind)
        out = {"file": filename, "sha256": sha, "preview": preview_dict(p)}
        if commit:
            call_id, number, arrests = commit_plan(c, req, p, filename, sha)
            out.update(call_id=call_id, call_number=number, arrests=arrests)
        else:
            raise _Rollback(out)
    return out


class _Rollback(Exception):
    """Preview runs inside a transaction that is always rolled back (nothing is written)."""

    def __init__(self, out):
        super().__init__("preview")
        self.out = out


def api_import(req):
    require(req, "import")
    import base64
    name = s(req.body, "filename", 200, required=True)
    try:
        data = base64.b64decode(req.body.get("data") or "", validate=True)
    except (ValueError, TypeError):
        raise ApiError(400, "The file couldn't be uploaded. Try again.")
    if len(data) > 20_000_000:
        raise ApiError(413, "That file is too large.")
    kind = s(req.body, "form", 10, upper=True)
    if kind and kind not in FORM_NAMES:
        raise ApiError(400, "Unknown form type.")
    try:
        return import_file(req, data, name, bool(req.body.get("commit")), kind)
    except _Rollback as rb:
        return rb.out


def api_import_history(req):
    require(req, "import")
    from .util import rows_to_list
    return {"imports": rows_to_list(req.app.db.conn().execute(
        "SELECT f.imported_at, f.filename, f.form, k.id AS call_id, k.call_number, u.username FROM form_imports f"
        " JOIN calls k ON k.id=f.call_id LEFT JOIN users u ON u.id=f.user_id WHERE f.agency_id=?"
        " ORDER BY f.id DESC LIMIT 500", (req.app.agency_id,)))}


ROUTES.extend([
    _r("POST", r"/api/import/forms", api_import),
    _r("GET", r"/api/import/history", api_import_history),
])
