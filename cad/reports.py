"""Incident reports, arrests, and property & evidence (with chain of custody), plus the NIBRS export.

Report workflow: DRAFT -> SUBMITTED -> APPROVED, or SUBMITTED -> RETURNED -> (fix) -> SUBMITTED.
Drafts and returned reports can be edited only by their author. Submitted and approved
reports are locked; later information goes in supplements, which are append-only. A supervisor cannot approve their
own report. Submitting and approving require the report to pass the NIBRS data-quality checks.
"""
import io
import json
import zipfile
from datetime import datetime

from . import nibrs
from .api import (ApiError, RawResponse, add_narrative, can, get_call, issue_number, local_year, num, one_of, require,
                  s, touch_call, ts, _r, ROUTES)
from .rms import _fields as rms_fields, _insert as rms_insert, describe, get_record, summary
from .util import now_iso, parse_iso, row_to_dict, rows_to_list

REPORT_TYPES = ["INCIDENT", "OFFENSE", "TRAFFIC_CRASH", "MISSING_PERSON", "DEATH_INVESTIGATION", "FOUND_PROPERTY",
                "INFORMATION", "OTHER"]
REPORT_ROLES = ["VICTIM", "SUSPECT", "OFFENDER", "ARRESTEE", "WITNESS", "COMPLAINANT", "REPORTING_PARTY", "MISSING",
                "DECEASED", "OTHER"]
VEHICLE_ROLES = ["INVOLVED", "SUSPECT", "VICTIM", "STOLEN", "RECOVERED", "TOWED", "OTHER"]
CLEARANCES = ["OPEN", "ARREST", "EXCEPTIONAL", "UNFOUNDED", "INACTIVE"]
PROPERTY_CLASSES = ["EVIDENCE", "FOUND", "SAFEKEEPING", "STOLEN_RECOVERED", "REPORTED_ONLY", "OTHER"]
CUSTODY_ACTIONS = ["COLLECTED", "TRANSFERRED", "MOVED", "CHECKED_OUT", "CHECKED_IN", "RELEASED", "DISPOSED"]
CHARGE_LEVELS = ["FELONY", "MISDEMEANOR", "CIVIL", "OTHER"]
CUSTODY_STATUSES = ["IN_CUSTODY", "RELEASED_CITATION", "RELEASED_CONDITIONS", "RELEASED_BAIL", "LODGED", "TRANSFERRED",
                    "OTHER"]
CALL_ROLE_MAP = {"VICTIM": "VICTIM", "SUSPECT": "SUSPECT", "ARRESTEE": "ARRESTEE", "WITNESS": "WITNESS",
                 "COMPLAINANT": "COMPLAINANT", "CALLER": "REPORTING_PARTY", "MISSING": "MISSING"}


def reference():
    return nibrs.reference() | {
        "report_types": REPORT_TYPES, "report_roles": REPORT_ROLES, "report_vehicle_roles": VEHICLE_ROLES,
        "clearances": CLEARANCES, "property_classes": PROPERTY_CLASSES, "custody_actions": CUSTODY_ACTIONS,
        "charge_levels": CHARGE_LEVELS, "custody_statuses": CUSTODY_STATUSES,
    }


def _code(body, key, table, label=None):
    v = s(body, key, 10, upper=True)
    if v and v not in table:
        raise ApiError(400, f"Unknown {label or key} code '{v}'.")
    return v


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def get_report(c, req, rid):
    r = c.execute("SELECT * FROM rpt_reports WHERE id=? AND agency_id=?", (rid, req.app.agency_id)).fetchone()
    if not r:
        raise ApiError(404, "Report not found.")
    return row_to_dict(r)


def _is_editor(req, r):
    """A report belongs to whoever started it: only they can change its contents (supervisors approve or return it)."""
    return r["author_id"] == req.user["id"]


def _require_editable(req, r):
    require(req, "report.write")
    if r["status"] not in ("DRAFT", "RETURNED"):
        raise ApiError(409, "This report has been submitted and is locked. Add a supplement, or ask a supervisor to "
                            "return it for changes.")
    if not _is_editor(req, r):
        raise ApiError(403, "Only the person who started this report can change it.")


def _touch_report(c, rid):
    c.execute("UPDATE rpt_reports SET updated_at=?, version=version+1 WHERE id=?", (now_iso(), rid))


def create_report(req):
    require(req, "report.write")
    b = req.body
    db = req.app.db
    with db.tx() as c:
        rtype = one_of(s(b, "report_type", 30, upper=True) or "INCIDENT", REPORT_TYPES, "report_type")
        call = None
        if b.get("call_id"):
            call = get_call(c, req, int(b["call_id"]))
        now = now_iso()
        year = local_year(call["received_at"] if call else now)
        number = None
        if call and call["case_number"] and not c.execute(
                "SELECT 1 FROM rpt_reports WHERE agency_id=? AND report_number=?",
                (req.app.agency_id, call["case_number"])).fetchone():
            number = call["case_number"]
        if not number:
            number = issue_number(c, req.app, year, "case")
            if call and not call["case_number"]:
                c.execute("UPDATE calls SET case_number=? WHERE id=?", (number, call["id"]))
                add_narrative(c, req, call["id"], f"Case number assigned: {number}", "SYSTEM")
        title = s(b, "title", 150)
        if call and not title:
            t = c.execute("SELECT description FROM call_types WHERE agency_id=? AND code=?",
                          (req.app.agency_id, call["call_type"])).fetchone()
            title = t[0] if t else call["call_type"]
        rid = c.execute(
            "INSERT INTO rpt_reports(agency_id, report_number, call_id, report_type, title, occurred_from, reported_at,"
            " location_address, location_city, rms_place_id, author_id, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (req.app.agency_id, number, call["id"] if call else None, rtype, title,
             call["received_at"] if call else None, call["received_at"] if call else now,
             call["location_address"] if call else None, call["location_city"] if call else None,
             call["rms_place_id"] if call else None, req.user["id"], now, now)).lastrowid
        unlinked = 0
        if call:
            for p in c.execute("SELECT * FROM call_persons WHERE call_id=? AND deleted=0", (call["id"],)).fetchall():
                if not p["rms_person_id"]:
                    unlinked += 1
                    continue
                role = CALL_ROLE_MAP.get(p["role"], "OTHER")
                c.execute("INSERT INTO rpt_persons(report_id, rms_person_id, role, victim_type) VALUES (?,?,?,?)",
                          (rid, p["rms_person_id"], role, "I" if role == "VICTIM" else None))
            for v in c.execute("SELECT * FROM call_vehicles WHERE call_id=? AND deleted=0 AND rms_vehicle_id IS NOT NULL",
                               (call["id"],)).fetchall():
                c.execute("INSERT INTO rpt_vehicles(report_id, rms_vehicle_id, role) VALUES (?,?,?)",
                          (rid, v["rms_vehicle_id"], v["role"] if v["role"] in VEHICLE_ROLES else "INVOLVED"))
            add_narrative(c, req, call["id"], f"Report {number} started by {req.user['username']}", "SYSTEM")
            touch_call(c, call["id"])
            from .workqueue import claim_if_unassigned
            claim_if_unassigned(c, req, call["id"], "started a report")
        db.audit(c, req.user, req.ip, "REPORT_CREATE", "rpt_reports", rid, {"report_number": number,
                                                                             "call_id": call["id"] if call else None})
    return {"id": rid, "report_number": number, "people_not_linked": unlinked}


CLEARANCE_FIELDS = {"clearance", "exceptional_code", "cleared_at"}


def update_report(req, rid):
    b = req.body
    db = req.app.db
    with db.tx() as c:
        r = get_report(c, req, rid)
        only_clearance = set(b) - {"version"} <= CLEARANCE_FIELDS
        if only_clearance and r["status"] in ("SUBMITTED", "APPROVED"):
            if not (can(req.user, "report.approve") or req.user["role"] == "records"):
                raise ApiError(403, "Only a supervisor or records staff can change the clearance of a submitted report.")
        else:
            _require_editable(req, r)
        if b.get("version") is not None and int(b["version"]) != r["version"]:
            raise ApiError(409, "This report was changed by someone else. Reload and try again.")
        f = {}
        for k, mx in (("title", 150), ("location_address", 200), ("location_city", 80), ("narrative", 50000)):
            if k in b:
                f[k] = s(b, k, mx)
        for k in ("occurred_from", "occurred_to", "reported_at", "cleared_at"):
            if k in b:
                f[k] = ts(b, k)
        if "report_type" in b:
            f["report_type"] = one_of(s(b, "report_type", 30, upper=True), REPORT_TYPES, "report_type")
        if "offender_unknown" in b:
            f["offender_unknown"] = 1 if b["offender_unknown"] else 0
        if "clearance" in b:
            f["clearance"] = one_of(s(b, "clearance", 20, upper=True) or "OPEN", CLEARANCES, "clearance")
        if "exceptional_code" in b:
            f["exceptional_code"] = _code(b, "exceptional_code", nibrs.EXCEPTIONAL, "exceptional clearance")
        if "rms_place_id" in b:
            pid = num(b, "rms_place_id", integer=True)
            if pid:
                get_record(c, req, "places", pid)
            f["rms_place_id"] = pid
        changes = {k: {"from": r[k], "to": v} for k, v in f.items() if r[k] != v}
        if changes:
            c.execute(f"UPDATE rpt_reports SET {', '.join(k + '=?' for k in changes)} WHERE id=?",
                      [f[k] for k in changes] + [rid])
            _touch_report(c, rid)
            db.audit(c, req.user, req.ip, "REPORT_UPDATE", "rpt_reports", rid,
                     {k: (v if k != "narrative" else {"length": len(v["to"] or "")}) for k, v in changes.items()})
        return {"ok": True, "version": r["version"] + (1 if changes else 0)}


def _offense_fields(b, partial):
    f = {}
    if not partial or "offense_code" in b:
        code = s(b, "offense_code", 5, required=True, upper=True)
        if code not in nibrs.OFFENSES:
            raise ApiError(400, f"Unknown NIBRS offense code '{code}'.")
        f["offense_code"] = code
    if "statute" in b or not partial:
        f["statute"] = s(b, "statute", 120)
    if "attempted" in b or not partial:
        f["attempted"] = one_of(s(b, "attempted", 1, upper=True) or "C", ["A", "C"], "attempted")
    if "location_type" in b or not partial:
        f["location_type"] = _code(b, "location_type", nibrs.LOCATION_TYPES, "location type")
    if "weapons" in b or not partial:
        w = b.get("weapons") or []
        if isinstance(w, str):
            w = [x for x in w.replace(" ", "").split(",") if x]
        w = [str(x).strip() for x in w][:3]
        for x in w:
            if x not in nibrs.WEAPONS:
                raise ApiError(400, f"Unknown weapon/force code '{x}'.")
        f["weapons"] = ",".join(w) or None
    if "notes" in b or not partial:
        f["notes"] = s(b, "notes", 1000)
    return f


def _child(c, req, table, cid):
    row = c.execute(f"SELECT x.* FROM {table} x JOIN rpt_reports r ON r.id = x.report_id WHERE x.id=? AND r.agency_id=?",
                    (cid, req.app.agency_id)).fetchone()
    if not row:
        raise ApiError(404, "Not found.")
    return row_to_dict(row)


def add_offense(req, rid):
    with req.app.db.tx() as c:
        r = get_report(c, req, rid)
        _require_editable(req, r)
        f = _offense_fields(req.body, False)
        oid = c.execute(f"INSERT INTO rpt_offenses(report_id, {', '.join(f)}) VALUES (?{', ?' * len(f)})",
                        [rid] + list(f.values())).lastrowid
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_OFFENSE_ADD", "rpt_reports", rid, f)
    return {"id": oid}


def change_offense(req, oid):
    with req.app.db.tx() as c:
        o = _child(c, req, "rpt_offenses", oid)
        r = get_report(c, req, o["report_id"])
        _require_editable(req, r)
        if req.method == "DELETE":
            c.execute("DELETE FROM rpt_offenses WHERE id=?", (oid,))
            detail = {"removed": o["offense_code"]}
        else:
            f = _offense_fields(req.body, True)
            if f:
                c.execute(f"UPDATE rpt_offenses SET {', '.join(k + '=?' for k in f)} WHERE id=?", list(f.values()) + [oid])
            detail = f
        _touch_report(c, r["id"])
        req.app.db.audit(c, req.user, req.ip, "REPORT_OFFENSE_" + ("DELETE" if req.method == "DELETE" else "UPDATE"),
                         "rpt_reports", r["id"], detail)
    return {"ok": True}


def _person_from_body(c, req, b):
    """Existing record (rms_person_id) or a new record created from b['person']."""
    if b.get("rms_person_id"):
        return get_record(c, req, "persons", int(b["rms_person_id"]))["id"]
    if isinstance(b.get("person"), dict):
        require(req, "rms.edit")
        return rms_insert(c, req, "persons", rms_fields(c, req, "persons", b["person"], partial=False))
    return None


def _report_person_fields(c, req, b, partial):
    f = {}
    if not partial or "role" in b:
        f["role"] = one_of(s(b, "role", 20, required=True, upper=True), REPORT_ROLES, "role")
    if not partial or "victim_type" in b:
        f["victim_type"] = _code(b, "victim_type", nibrs.VICTIM_TYPES, "victim type")
    if not partial or "injury" in b:
        f["injury"] = _code(b, "injury", nibrs.INJURIES, "injury")
    if not partial or "relationship" in b:
        f["relationship"] = _code(b, "relationship", nibrs.RELATIONSHIPS, "relationship")
    for k, mx in (("victim_name", 150), ("notes", 1000)):
        if not partial or k in b:
            f[k] = s(b, k, mx)
    return f


def add_report_person(req, rid):
    with req.app.db.tx() as c:
        r = get_report(c, req, rid)
        _require_editable(req, r)
        f = _report_person_fields(c, req, req.body, False)
        pid = _person_from_body(c, req, req.body)
        if not pid and not f.get("victim_name"):
            raise ApiError(400, "Choose or create a person record (or, for a business/society victim, enter a name).")
        if f["role"] == "VICTIM" and not f.get("victim_type"):
            f["victim_type"] = "I" if pid else "S"
        xid = c.execute(f"INSERT INTO rpt_persons(report_id, rms_person_id, {', '.join(f)}) VALUES (?, ?{', ?' * len(f)})",
                        [rid, pid] + list(f.values())).lastrowid
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_PERSON_ADD", "rpt_reports", rid, f | {"rms_person_id": pid})
    return {"id": xid, "rms_person_id": pid}


def change_report_person(req, xid):
    with req.app.db.tx() as c:
        x = _child(c, req, "rpt_persons", xid)
        r = get_report(c, req, x["report_id"])
        _require_editable(req, r)
        if req.method == "DELETE":
            c.execute("DELETE FROM rpt_persons WHERE id=?", (xid,))
            detail = {"removed": x["rms_person_id"] or x["victim_name"]}
        else:
            f = _report_person_fields(c, req, req.body, True)
            if f:
                c.execute(f"UPDATE rpt_persons SET {', '.join(k + '=?' for k in f)} WHERE id=?", list(f.values()) + [xid])
            detail = f
        _touch_report(c, r["id"])
        req.app.db.audit(c, req.user, req.ip, "REPORT_PERSON_" + ("DELETE" if req.method == "DELETE" else "UPDATE"),
                         "rpt_reports", r["id"], detail)
    return {"ok": True}


def add_report_vehicle(req, rid):
    b = req.body
    with req.app.db.tx() as c:
        r = get_report(c, req, rid)
        _require_editable(req, r)
        role = one_of(s(b, "role", 20, upper=True) or "INVOLVED", VEHICLE_ROLES, "role")
        if b.get("rms_vehicle_id"):
            vid = get_record(c, req, "vehicles", int(b["rms_vehicle_id"]))["id"]
        elif isinstance(b.get("vehicle"), dict):
            require(req, "rms.edit")
            vid = rms_insert(c, req, "vehicles", rms_fields(c, req, "vehicles", b["vehicle"], partial=False))
        else:
            raise ApiError(400, "Choose or create a vehicle record.")
        xid = c.execute("INSERT INTO rpt_vehicles(report_id, rms_vehicle_id, role, notes) VALUES (?,?,?,?)",
                        (rid, vid, role, s(b, "notes", 1000))).lastrowid
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_VEHICLE_ADD", "rpt_reports", rid, {"rms_vehicle_id": vid, "role": role})
    return {"id": xid}


def delete_report_vehicle(req, xid):
    with req.app.db.tx() as c:
        x = _child(c, req, "rpt_vehicles", xid)
        r = get_report(c, req, x["report_id"])
        _require_editable(req, r)
        c.execute("DELETE FROM rpt_vehicles WHERE id=?", (xid,))
        _touch_report(c, r["id"])
        req.app.db.audit(c, req.user, req.ip, "REPORT_VEHICLE_DELETE", "rpt_reports", r["id"], {"removed": x["rms_vehicle_id"]})
    return {"ok": True}


def add_supplement(req, rid):
    require(req, "report.write")
    text = s(req.body, "text", 50000, required=True)
    with req.app.db.tx() as c:
        get_report(c, req, rid)
        c.execute("INSERT INTO rpt_supplements(report_id, at, user_id, username, text) VALUES (?,?,?,?,?)",
                  (rid, now_iso(), req.user["id"], req.user["username"], text))
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_SUPPLEMENT", "rpt_reports", rid, {"length": len(text)})
    return {"ok": True}


def submit_report(req, rid):
    with req.app.db.tx() as c:
        r = get_report(c, req, rid)
        _require_editable(req, r)
        if not (r["narrative"] or "").strip():
            raise ApiError(400, "Write the narrative before submitting.", {"problems": ["The narrative is empty."]})
        problems = nibrs.validate(c, rid)
        if problems:
            raise ApiError(400, f"Fix {len(problems)} item(s) before submitting.", {"problems": problems})
        c.execute("UPDATE rpt_reports SET status='SUBMITTED', submitted_at=?, return_reason=NULL WHERE id=?", (now_iso(), rid))
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_SUBMIT", "rpt_reports", rid)
    return {"ok": True}


def approve_report(req, rid):
    require(req, "report.approve")
    with req.app.db.tx() as c:
        r = get_report(c, req, rid)
        if r["status"] != "SUBMITTED":
            raise ApiError(409, "Only submitted reports can be approved.")
        if r["author_id"] == req.user["id"]:
            raise ApiError(403, "You can't approve your own report. Another supervisor must approve it.")
        problems = nibrs.validate(c, rid)
        if problems:
            raise ApiError(400, f"Fix {len(problems)} item(s) first.", {"problems": problems})
        c.execute("UPDATE rpt_reports SET status='APPROVED', approved_by=?, approved_at=? WHERE id=?",
                  (req.user["id"], now_iso(), rid))
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_APPROVE", "rpt_reports", rid)
    return {"ok": True}


def return_report(req, rid):
    require(req, "report.approve")
    reason = s(req.body, "reason", 2000, required=True)
    with req.app.db.tx() as c:
        r = get_report(c, req, rid)
        if r["status"] not in ("SUBMITTED", "APPROVED"):
            raise ApiError(409, "Only submitted or approved reports can be returned.")
        c.execute("UPDATE rpt_reports SET status='RETURNED', return_reason=?, approved_by=NULL, approved_at=NULL WHERE id=?",
                  (reason, rid))
        _touch_report(c, rid)
        req.app.db.audit(c, req.user, req.ip, "REPORT_RETURN", "rpt_reports", rid, {"reason": reason, "was": r["status"]})
    return {"ok": True}


def _user_name(c, uid):
    if not uid:
        return None
    u = c.execute("SELECT full_name, badge FROM users WHERE id=?", (uid,)).fetchone()
    return (u["full_name"] + (f" #{u['badge']}" if u["badge"] else "")) if u else None


def report_detail(req, rid):
    require(req, "report.view")
    c = req.app.db.conn()
    r = get_report(c, req, rid)
    people = []
    for x in c.execute("SELECT * FROM rpt_persons WHERE report_id=? ORDER BY id", (rid,)).fetchall():
        x = row_to_dict(x)
        if x["rms_person_id"]:
            p = c.execute("SELECT * FROM rms_persons WHERE id=?", (x["rms_person_id"],)).fetchone()
            x["record"] = summary("persons", p) | {"age": nibrs.age_on(p["dob"], r["occurred_from"] or r["created_at"]),
                                                    "sex": p["sex"], "race": p["race"]}
        people.append(x)
    vehicles = []
    for x in c.execute("SELECT * FROM rpt_vehicles WHERE report_id=? ORDER BY id", (rid,)).fetchall():
        x = row_to_dict(x)
        x["record"] = summary("vehicles", c.execute("SELECT * FROM rms_vehicles WHERE id=?", (x["rms_vehicle_id"],)).fetchone())
        vehicles.append(x)
    out = {
        "report": r,
        "author": _user_name(c, r["author_id"]), "approver": _user_name(c, r["approved_by"]),
        "call": None,
        "offenses": [row_to_dict(o) | {"description": nibrs.OFFENSES.get(o["offense_code"], ("?",))[0],
                                        "group": nibrs.OFFENSES.get(o["offense_code"], ("", "?"))[1]}
                     for o in c.execute("SELECT * FROM rpt_offenses WHERE report_id=? ORDER BY id", (rid,))],
        "persons": people, "vehicles": vehicles,
        "supplements": rows_to_list(c.execute("SELECT * FROM rpt_supplements WHERE report_id=? ORDER BY id", (rid,))),
        "arrests": rows_to_list(c.execute(
            "SELECT a.id, a.arrest_number, a.arrested_at, a.arrest_type, p.last_name, p.first_name FROM rpt_arrests a"
            " JOIN rms_persons p ON p.id=a.rms_person_id WHERE a.report_id=? ORDER BY a.arrested_at", (rid,))),
        "property": rows_to_list(c.execute(
            "SELECT id, item_number, property_class, loss_type, category, description, value, status FROM rpt_property"
            " WHERE report_id=? ORDER BY id", (rid,))),
        "problems": nibrs.validate(c, rid),
        "place": summary("places", c.execute("SELECT * FROM rms_places WHERE id=?", (r["rms_place_id"],)).fetchone())
        if r["rms_place_id"] else None,
    }
    if r["call_id"]:
        k = c.execute("SELECT id, call_number, call_type, received_at FROM calls WHERE id=?", (r["call_id"],)).fetchone()
        out["call"] = row_to_dict(k)
    editable = r["status"] in ("DRAFT", "RETURNED") and can(req.user, "report.write") and _is_editor(req, r)
    out["can"] = {"edit": editable, "submit": editable,
                  "approve": can(req.user, "report.approve") and r["status"] == "SUBMITTED" and r["author_id"] != req.user["id"],
                  "return": can(req.user, "report.approve") and r["status"] in ("SUBMITTED", "APPROVED"),
                  "supplement": can(req.user, "report.write"),
                  "clearance": editable or can(req.user, "report.approve") or req.user["role"] == "records"}
    with req.app.db.tx() as wc:
        req.app.db.audit(wc, req.user, req.ip, "REPORT_VIEW", "rpt_reports", rid)
    return out


def list_reports(req):
    require(req, "report.view")
    q = req.query
    where, args = ["r.agency_id=?"], [req.app.agency_id]
    if q.get("q"):
        v = f"%{q['q']}%"
        where.append("(r.report_number LIKE ? OR r.title LIKE ? OR r.location_address LIKE ? OR r.narrative LIKE ?)")
        args += [v, v, v, v]
    if q.get("status"):
        where.append("r.status=?")
        args.append(q["status"].upper())
    if q.get("mine") == "1":
        where.append("r.author_id=?")
        args.append(req.user["id"])
    rows = rows_to_list(req.app.db.conn().execute(
        f"""SELECT r.id, r.report_number, r.report_type, r.title, r.status, r.occurred_from, r.location_address,
                   r.clearance, r.updated_at, u.full_name AS author,
                   (SELECT group_concat(offense_code, ', ') FROM rpt_offenses o WHERE o.report_id=r.id) AS offenses
            FROM rpt_reports r LEFT JOIN users u ON u.id=r.author_id WHERE {' AND '.join(where)}
            ORDER BY CASE r.status WHEN 'SUBMITTED' THEN 0 WHEN 'RETURNED' THEN 1 WHEN 'DRAFT' THEN 2 ELSE 3 END,
                     r.updated_at DESC LIMIT 300""", args))
    return {"results": rows}


# ---------------------------------------------------------------------------
# Arrests
# ---------------------------------------------------------------------------
ARREST_TEXT = {"location": 200, "arresting_officer": 150, "custody_status": 30, "release_type": 60, "bail": 60,
               "court": 120, "citation_number": 40, "notes": 4000}


def get_arrest(c, req, aid):
    a = c.execute("SELECT * FROM rpt_arrests WHERE id=? AND agency_id=?", (aid, req.app.agency_id)).fetchone()
    if not a:
        raise ApiError(404, "Arrest not found.")
    return row_to_dict(a)


def _arrest_fields(c, req, b, partial):
    f = {}
    for k, mx in ARREST_TEXT.items():
        if not partial or k in b:
            f[k] = s(b, k, mx)
    if f.get("custody_status"):
        f["custody_status"] = one_of(f["custody_status"].upper(), CUSTODY_STATUSES, "custody_status")
    if not partial or "arrested_at" in b:
        f["arrested_at"] = ts(b, "arrested_at") or now_iso()
    if not partial or "arrest_type" in b:
        f["arrest_type"] = one_of(s(b, "arrest_type", 1, upper=True) or "O", list(nibrs.ARREST_TYPES), "arrest_type")
    if not partial or "armed_with" in b:
        f["armed_with"] = one_of(s(b, "armed_with", 2) or "01", list(nibrs.ARMED_WITH), "armed_with")
    if not partial or "court_date" in b:
        f["court_date"] = s(b, "court_date", 10)
    if not partial or "juvenile_disposition" in b:
        f["juvenile_disposition"] = one_of(s(b, "juvenile_disposition", 1, upper=True) or "", ["", "H", "R"],
                                           "juvenile_disposition") or None
    for k in ("report_id", "call_id"):
        if not partial or k in b:
            v = num(b, k, integer=True)
            if v and k == "report_id":
                get_report(c, req, v)
            if v and k == "call_id":
                get_call(c, req, v)
            f[k] = v
    return f


def _charge_fields(b, partial):
    f = {}
    if not partial or "description" in b:
        f["description"] = s(b, "description", 300, required=True)
    if not partial or "statute" in b:
        f["statute"] = s(b, "statute", 120)
    if not partial or "offense_code" in b:
        code = s(b, "offense_code", 5, upper=True)
        if code and code not in nibrs.OFFENSES:
            raise ApiError(400, f"Unknown NIBRS offense code '{code}'.")
        f["offense_code"] = code
    if not partial or "level" in b:
        f["level"] = one_of(s(b, "level", 20, upper=True) or "MISDEMEANOR", CHARGE_LEVELS, "level")
    if not partial or "counts" in b:
        f["counts"] = num(b, "counts", 1, 999, integer=True) or 1
    return f


def create_arrest(req):
    require(req, "arrest.write")
    b = req.body
    with req.app.db.tx() as c:
        pid = _person_from_body(c, req, b)
        if not pid:
            raise ApiError(400, "Choose or create the arrestee's person record.")
        person = get_record(c, req, "persons", pid)
        f = _arrest_fields(c, req, b, False)
        if not f.get("arresting_officer"):
            f["arresting_officer"] = req.user["full_name"] + (f" #{req.user['badge']}" if req.user["badge"] else "")
        age = nibrs.age_on(person["dob"], f["arrested_at"])
        if age is not None and age < 18 and not f.get("juvenile_disposition"):
            raise ApiError(400, "The arrestee is a juvenile: choose a juvenile disposition (handled within department "
                                "or referred).")
        charges = [_charge_fields(ch, False) for ch in (b.get("charges") or [])]
        number = issue_number(c, req.app, local_year(f["arrested_at"]), "arrest")
        now = now_iso()
        cols = ["agency_id", "arrest_number", "rms_person_id", "created_by", "created_at", "updated_at"] + list(f)
        aid = c.execute(f"INSERT INTO rpt_arrests({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [req.app.agency_id, number, pid, req.user["id"], now, now] + list(f.values())).lastrowid
        for ch in charges:
            c.execute(f"INSERT INTO rpt_charges(arrest_id, {', '.join(ch)}) VALUES (?{', ?' * len(ch)})",
                      [aid] + list(ch.values()))
        if f.get("report_id"):
            rep = get_report(c, req, f["report_id"])
            if rep["status"] in ("DRAFT", "RETURNED") and not c.execute(
                    "SELECT 1 FROM rpt_persons WHERE report_id=? AND rms_person_id=? AND role='ARRESTEE'",
                    (rep["id"], pid)).fetchone():
                c.execute("INSERT INTO rpt_persons(report_id, rms_person_id, role) VALUES (?,?, 'ARRESTEE')", (rep["id"], pid))
                _touch_report(c, rep["id"])
        if f.get("call_id"):
            add_narrative(c, req, f["call_id"], f"Arrest {number}: {describe('persons', person)}", "SYSTEM")
            touch_call(c, f["call_id"])
        req.app.db.audit(c, req.user, req.ip, "ARREST_CREATE", "rpt_arrests", aid,
                         {"arrest_number": number, "rms_person_id": pid, "charges": len(charges)})
    return {"id": aid, "arrest_number": number}


def update_arrest(req, aid):
    require(req, "arrest.write")
    with req.app.db.tx() as c:
        a = get_arrest(c, req, aid)
        if req.body.get("version") is not None and int(req.body["version"]) != a["version"]:
            raise ApiError(409, "This arrest was changed by someone else. Reload and try again.")
        f = _arrest_fields(c, req, req.body, True)
        changes = {k: {"from": a[k], "to": v} for k, v in f.items() if a[k] != v}
        if changes:
            c.execute(f"UPDATE rpt_arrests SET {', '.join(k + '=?' for k in changes)}, updated_at=?, version=version+1"
                      f" WHERE id=?", [f[k] for k in changes] + [now_iso(), aid])
            req.app.db.audit(c, req.user, req.ip, "ARREST_UPDATE", "rpt_arrests", aid, changes)
    return {"ok": True}


def add_charge(req, aid):
    require(req, "arrest.write")
    with req.app.db.tx() as c:
        get_arrest(c, req, aid)
        f = _charge_fields(req.body, False)
        cid = c.execute(f"INSERT INTO rpt_charges(arrest_id, {', '.join(f)}) VALUES (?{', ?' * len(f)})",
                        [aid] + list(f.values())).lastrowid
        c.execute("UPDATE rpt_arrests SET updated_at=?, version=version+1 WHERE id=?", (now_iso(), aid))
        req.app.db.audit(c, req.user, req.ip, "ARREST_CHARGE_ADD", "rpt_arrests", aid, f)
    return {"id": cid}


def change_charge(req, cid):
    require(req, "arrest.write")
    with req.app.db.tx() as c:
        ch = c.execute("SELECT x.* FROM rpt_charges x JOIN rpt_arrests a ON a.id=x.arrest_id WHERE x.id=? AND a.agency_id=?",
                       (cid, req.app.agency_id)).fetchone()
        if not ch:
            raise ApiError(404, "Not found.")
        if req.method == "DELETE":
            c.execute("DELETE FROM rpt_charges WHERE id=?", (cid,))
            detail = {"removed": ch["description"]}
        else:
            f = _charge_fields(req.body, True)
            if f:
                c.execute(f"UPDATE rpt_charges SET {', '.join(k + '=?' for k in f)} WHERE id=?", list(f.values()) + [cid])
            detail = f
        c.execute("UPDATE rpt_arrests SET updated_at=?, version=version+1 WHERE id=?", (now_iso(), ch["arrest_id"]))
        req.app.db.audit(c, req.user, req.ip, "ARREST_CHARGE_" + ("DELETE" if req.method == "DELETE" else "UPDATE"),
                         "rpt_arrests", ch["arrest_id"], detail)
    return {"ok": True}


def arrest_detail(req, aid):
    require(req, "report.view")
    c = req.app.db.conn()
    a = get_arrest(c, req, aid)
    p = c.execute("SELECT * FROM rms_persons WHERE id=?", (a["rms_person_id"],)).fetchone()
    out = {"arrest": a, "person": summary("persons", p) | {"age": nibrs.age_on(p["dob"], a["arrested_at"])},
           "charges": rows_to_list(c.execute("SELECT * FROM rpt_charges WHERE arrest_id=? ORDER BY id", (aid,))),
           "report": None, "call": None}
    if a["report_id"]:
        out["report"] = row_to_dict(c.execute("SELECT id, report_number, title, status FROM rpt_reports WHERE id=?",
                                              (a["report_id"],)).fetchone())
    if a["call_id"]:
        out["call"] = row_to_dict(c.execute("SELECT id, call_number, call_type FROM calls WHERE id=?",
                                            (a["call_id"],)).fetchone())
    with req.app.db.tx() as wc:
        req.app.db.audit(wc, req.user, req.ip, "ARREST_VIEW", "rpt_arrests", aid)
    return out


def list_arrests(req):
    require(req, "report.view")
    q = req.query
    where, args = ["a.agency_id=?"], [req.app.agency_id]
    if q.get("q"):
        v = f"%{q['q']}%"
        where.append("(a.arrest_number LIKE ? OR p.last_name LIKE ? OR p.first_name LIKE ? OR a.citation_number LIKE ?)")
        args += [v, v, v, v]
    rows = rows_to_list(req.app.db.conn().execute(
        f"""SELECT a.id, a.arrest_number, a.arrested_at, a.arrest_type, a.custody_status, a.citation_number,
                   p.last_name, p.first_name, p.dob, p.flags,
                   (SELECT group_concat(description, '; ') FROM rpt_charges x WHERE x.arrest_id=a.id) AS charges
            FROM rpt_arrests a JOIN rms_persons p ON p.id=a.rms_person_id WHERE {' AND '.join(where)}
            ORDER BY a.arrested_at DESC LIMIT 300""", args))
    return {"results": rows}


# ---------------------------------------------------------------------------
# Property & evidence
# ---------------------------------------------------------------------------
PROPERTY_TEXT = {"description": 300, "make": 60, "model": 60, "serial": 60, "storage_location": 120, "notes": 4000}


def get_property(c, req, pid):
    p = c.execute("SELECT * FROM rpt_property WHERE id=? AND agency_id=?", (pid, req.app.agency_id)).fetchone()
    if not p:
        raise ApiError(404, "Property item not found.")
    return row_to_dict(p)


def _property_fields(c, req, b, partial):
    f = {}
    for k, mx in PROPERTY_TEXT.items():
        if not partial or k in b:
            f[k] = s(b, k, mx, required=(k == "description" and not partial))
    if not partial or "property_class" in b:
        f["property_class"] = one_of(s(b, "property_class", 20, upper=True) or "EVIDENCE", PROPERTY_CLASSES, "property_class")
    if not partial or "loss_type" in b:
        f["loss_type"] = _code(b, "loss_type", nibrs.LOSS_TYPES, "loss type")
    if not partial or "category" in b:
        f["category"] = _code(b, "category", nibrs.PROPERTY_CATEGORIES, "property category")
    if not partial or "quantity" in b:
        f["quantity"] = num(b, "quantity", 1, 1000000, integer=True) or 1
    if not partial or "value" in b:
        f["value"] = num(b, "value", 0, 1e9)
    if not partial or "recovered_at" in b:
        f["recovered_at"] = ts(b, "recovered_at")
    for k in ("report_id", "owner_person_id"):
        if not partial or k in b:
            v = num(b, k, integer=True)
            if v and k == "report_id":
                get_report(c, req, v)
            if v and k == "owner_person_id":
                get_record(c, req, "persons", v)
            f[k] = v
    return f


def create_property(req):
    require(req, "property.write")
    b = req.body
    with req.app.db.tx() as c:
        f = _property_fields(c, req, b, False)
        in_custody = b.get("in_custody", f["property_class"] not in ("REPORTED_ONLY",))
        f["status"] = "IN_CUSTODY" if in_custody else "NOT_IN_CUSTODY"
        now = now_iso()
        number = issue_number(c, req.app, local_year(now), "property")
        cols = ["agency_id", "item_number", "created_by", "created_at", "updated_at"] + list(f)
        pid = c.execute(f"INSERT INTO rpt_property({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [req.app.agency_id, number, req.user["id"], now, now] + list(f.values())).lastrowid
        if in_custody:
            c.execute("INSERT INTO rpt_custody(property_id, at, action, from_party, to_party, location, user_id, username,"
                      " note) VALUES (?,?,?,?,?,?,?,?,?)",
                      (pid, now, "COLLECTED", s(b, "collected_from", 150), req.user["full_name"], f.get("storage_location"),
                       req.user["id"], req.user["username"], "Item logged"))
        req.app.db.audit(c, req.user, req.ip, "PROPERTY_CREATE", "rpt_property", pid,
                         {"item_number": number, "class": f["property_class"], "report_id": f.get("report_id")})
    return {"id": pid, "item_number": number}


def update_property(req, pid):
    require(req, "property.write")
    with req.app.db.tx() as c:
        p = get_property(c, req, pid)
        if req.body.get("version") is not None and int(req.body["version"]) != p["version"]:
            raise ApiError(409, "This item was changed by someone else. Reload and try again.")
        body = {k: v for k, v in req.body.items() if k != "storage_location"}  # location changes go through custody
        f = _property_fields(c, req, body, True)
        changes = {k: {"from": p[k], "to": v} for k, v in f.items() if p[k] != v}
        if changes:
            c.execute(f"UPDATE rpt_property SET {', '.join(k + '=?' for k in changes)}, updated_at=?, version=version+1"
                      f" WHERE id=?", [f[k] for k in changes] + [now_iso(), pid])
            req.app.db.audit(c, req.user, req.ip, "PROPERTY_UPDATE", "rpt_property", pid, changes)
    return {"ok": True}


def custody_action(req, pid):
    require(req, "property.write")
    b = req.body
    with req.app.db.tx() as c:
        p = get_property(c, req, pid)
        action = one_of(s(b, "action", 20, required=True, upper=True), CUSTODY_ACTIONS, "action")
        if p["status"] in ("RELEASED", "DISPOSED"):
            raise ApiError(409, f"This item was {p['status'].lower()}; no further custody changes are possible.")
        to_party = s(b, "to_party", 150)
        location = s(b, "location", 120)
        if action in ("TRANSFERRED", "CHECKED_OUT", "RELEASED") and not to_party:
            raise ApiError(400, "Enter who the item is going to.")
        if action in ("MOVED", "CHECKED_IN") and not location:
            raise ApiError(400, "Enter the storage location.")
        if action == "DISPOSED" and not s(b, "note", 1000):
            raise ApiError(400, "Enter how the item was disposed of, and the authority for it.")
        last = c.execute("SELECT to_party, location FROM rpt_custody WHERE property_id=? ORDER BY id DESC LIMIT 1",
                         (pid,)).fetchone()
        c.execute("INSERT INTO rpt_custody(property_id, at, action, from_party, to_party, location, user_id, username, note)"
                  " VALUES (?,?,?,?,?,?,?,?,?)",
                  (pid, now_iso(), action, last["to_party"] if last else None, to_party or (last["to_party"] if last else None),
                   location or (last["location"] if last else p["storage_location"]), req.user["id"], req.user["username"],
                   s(b, "note", 1000)))
        status = {"CHECKED_OUT": "CHECKED_OUT", "RELEASED": "RELEASED", "DISPOSED": "DISPOSED"}.get(action, "IN_CUSTODY")
        c.execute("UPDATE rpt_property SET status=?, storage_location=COALESCE(?, storage_location), updated_at=?,"
                  " version=version+1 WHERE id=?", (status, location, now_iso(), pid))
        req.app.db.audit(c, req.user, req.ip, "PROPERTY_CUSTODY", "rpt_property", pid,
                         {"action": action, "to": to_party, "location": location})
    return {"ok": True}


def property_detail(req, pid):
    require(req, "report.view")
    c = req.app.db.conn()
    p = get_property(c, req, pid)
    out = {"item": p, "custody": rows_to_list(c.execute("SELECT * FROM rpt_custody WHERE property_id=? ORDER BY id", (pid,))),
           "owner": summary("persons", c.execute("SELECT * FROM rms_persons WHERE id=?", (p["owner_person_id"],)).fetchone())
           if p["owner_person_id"] else None,
           "report": row_to_dict(c.execute("SELECT id, report_number, title, status FROM rpt_reports WHERE id=?",
                                           (p["report_id"],)).fetchone()) if p["report_id"] else None}
    with req.app.db.tx() as wc:
        req.app.db.audit(wc, req.user, req.ip, "PROPERTY_VIEW", "rpt_property", pid)
    return out


def list_property(req):
    require(req, "report.view")
    q = req.query
    where, args = ["p.agency_id=?"], [req.app.agency_id]
    if q.get("q"):
        v = f"%{q['q']}%"
        where.append("(p.item_number LIKE ? OR p.description LIKE ? OR p.serial LIKE ? OR p.make LIKE ? OR p.model LIKE ?"
                     " OR p.storage_location LIKE ?)")
        args += [v] * 6
    if q.get("status"):
        where.append("p.status=?")
        args.append(q["status"].upper())
    rows = rows_to_list(req.app.db.conn().execute(
        f"""SELECT p.id, p.item_number, p.property_class, p.description, p.serial, p.status, p.storage_location,
                   p.value, r.report_number FROM rpt_property p LEFT JOIN rpt_reports r ON r.id=p.report_id
            WHERE {' AND '.join(where)} ORDER BY p.id DESC LIMIT 300""", args))
    return {"results": rows}


# ---------------------------------------------------------------------------
# NIBRS export
# ---------------------------------------------------------------------------
NIBRS_README = """NIBRS-ready data from CapitalCAD
================================

nibrs.json holds incident-based crime data for APPROVED reports (Group A incidents: offenses, property,
victims, offenders, arrestees) and Group B arrests in the selected period, using FBI NIBRS code values.
Ages are computed from date of birth; sex/race use NIBRS codes (U when unknown).

This is structured data for the state's incident-based reporting program or an RMS vendor to load.
It is NOT a certified NIBRS submission file. Confirm the format and code tables with the state program
before submitting anything officially.
"""


def nibrs_export(req):
    require(req, "nibrs")
    df = parse_iso(req.query["from"]) if req.query.get("from") else None
    dt = parse_iso(req.query["to"]) if req.query.get("to") else None
    data = nibrs.build_export(req.app.db.conn(), req.app.agency_id, df, dt)
    data["generated_at"] = now_iso()
    data["agency"] = {"name": req.app.config.get("agency", "name"), "ori": req.app.config.get("agency", "ori")}
    data["range"] = {"from": df, "to": dt}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", NIBRS_README)
        z.writestr("nibrs.json", json.dumps(data, indent=1))
    with req.app.db.tx() as c:
        req.app.db.audit(c, req.user, req.ip, "NIBRS_EXPORT", "export", None,
                         {"from": df, "to": dt, "incidents": len(data["group_a_incidents"]),
                          "group_b_arrests": len(data["group_b_arrests"])})
    return RawResponse(buf.getvalue(), "application/zip", f"nibrs-{datetime.now():%Y%m%d-%H%M%S}.zip")


ROUTES.extend([
    _r("GET", r"/api/reports", list_reports),
    _r("POST", r"/api/reports", create_report),
    _r("GET", r"/api/reports/(\d+)", report_detail),
    _r("PUT", r"/api/reports/(\d+)", update_report),
    _r("POST", r"/api/reports/(\d+)/offenses", add_offense),
    _r("PUT", r"/api/report-offenses/(\d+)", change_offense),
    _r("DELETE", r"/api/report-offenses/(\d+)", change_offense),
    _r("POST", r"/api/reports/(\d+)/persons", add_report_person),
    _r("PUT", r"/api/report-persons/(\d+)", change_report_person),
    _r("DELETE", r"/api/report-persons/(\d+)", change_report_person),
    _r("POST", r"/api/reports/(\d+)/vehicles", add_report_vehicle),
    _r("DELETE", r"/api/report-vehicles/(\d+)", delete_report_vehicle),
    _r("POST", r"/api/reports/(\d+)/supplements", add_supplement),
    _r("POST", r"/api/reports/(\d+)/submit", submit_report),
    _r("POST", r"/api/reports/(\d+)/approve", approve_report),
    _r("POST", r"/api/reports/(\d+)/return", return_report),
    _r("GET", r"/api/arrests", list_arrests),
    _r("POST", r"/api/arrests", create_arrest),
    _r("GET", r"/api/arrests/(\d+)", arrest_detail),
    _r("PUT", r"/api/arrests/(\d+)", update_arrest),
    _r("POST", r"/api/arrests/(\d+)/charges", add_charge),
    _r("PUT", r"/api/arrest-charges/(\d+)", change_charge),
    _r("DELETE", r"/api/arrest-charges/(\d+)", change_charge),
    _r("GET", r"/api/property", list_property),
    _r("POST", r"/api/property", create_property),
    _r("GET", r"/api/property/(\d+)", property_detail),
    _r("PUT", r"/api/property/(\d+)", update_property),
    _r("POST", r"/api/property/(\d+)/custody", custody_action),
    _r("GET", r"/api/nibrs/export", nibrs_export),
])
