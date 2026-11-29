"""Records management (RMS): master records for people, places and vehicles, linked to calls.

* People   - master name index: identity, description, contact, caution flags.
* Places   - master location index: address, business/common name, keyholder, premise hazard flags.
* Vehicles - plate/VIN, description, owner (a person record), flags.

Calls link to records (call_persons.rms_person_id, call_vehicles.rms_vehicle_id, calls.rms_place_id), which gives
each record a call history. Caution/hazard flags on linked records are shown on the call and the board.
Local flags are not NCIC/VCIC entries: anything like STOLEN or WANTED must be confirmed through NCIC/VCIC.
"""
import re

from . import seed
from .api import (ApiError, add_narrative, can, get_call, like, num, one_of, require, s, touch_call, _r, ROUTES)
from .util import address_key, now_iso, plate_key, row_to_dict, rows_to_list

UPPER = {"state", "dl_state", "plate", "plate_state", "vin", "sex", "dl_number"}

KINDS = {
    "persons": {
        "table": "rms_persons", "label": "person", "flags": seed.PERSON_FLAGS, "required": ["last_name"],
        "fields": {"last_name": 80, "first_name": 80, "middle_name": 80, "suffix": 10, "dob": 10, "sex": 10,
                   "race": 20, "height": 10, "weight": 10, "hair": 20, "eyes": 20, "address": 200, "city": 80,
                   "state": 2, "zip": 10, "phone": 40, "email": 120, "dl_number": 40, "dl_state": 2,
                   "aliases": 300, "marks": 500, "flag_note": 500, "notes": 4000},
    },
    "places": {
        "table": "rms_places", "label": "place", "flags": seed.PLACE_FLAGS, "required": ["address"],
        "fields": {"name": 150, "address": 200, "city": 80, "state": 2, "zip": 10, "contact_name": 150,
                   "contact_phone": 40, "flag_note": 500, "notes": 4000},
    },
    "vehicles": {
        "table": "rms_vehicles", "label": "vehicle", "flags": seed.VEHICLE_FLAGS, "required": [],
        "fields": {"plate": 15, "plate_state": 2, "vin": 17, "year": 4, "make": 30, "model": 40, "style": 20,
                   "color": 30, "flag_note": 500, "notes": 4000},
    },
}
PREFIX = {"persons": "P", "places": "L", "vehicles": "V"}


def flag_label(code):
    return code.replace("_", " ")


def describe(kind, r):
    """One-line human description of a record."""
    if not r:
        return ""
    if kind == "persons":
        name = ", ".join(x for x in (r["last_name"], " ".join(y for y in (r["first_name"], r["middle_name"]) if y)) if x)
        return name + (f" {r['suffix']}" if r["suffix"] else "") + (f" (DOB {r['dob']})" if r["dob"] else "")
    if kind == "places":
        return " - ".join(x for x in (r["name"], ", ".join(y for y in (r["address"], r["city"]) if y)) if x)
    return " ".join(x for x in (r["plate"] or "no plate", r["plate_state"], r["year"], r["color"], r["make"],
                                r["model"]) if x)


def _flags(body, kind):
    raw = body.get("flags")
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = [x for x in re.split(r"[,\s]+", raw) if x]
    if not isinstance(raw, list):
        raise ApiError(400, "'flags' must be a list.")
    out = []
    for f in raw:
        f = str(f).strip().upper()
        one_of(f, KINDS[kind]["flags"], "flags")
        if f not in out:
            out.append(f)
    return ",".join(out)


def _fields(c, req, kind, body, partial):
    k = KINDS[kind]
    out = {}
    for f, mx in k["fields"].items():
        if not partial or f in body:
            out[f] = s(body, f, mx, required=(f in k["required"]) and not partial, upper=f in UPPER)
    for f in k["required"]:
        if f in out and not out[f]:
            raise ApiError(400, f"'{f}' is required.")
    fl = _flags(body, kind)
    if fl is not None:
        out["flags"] = fl
    elif not partial:
        out["flags"] = ""
    if kind == "persons" and out.get("dob") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", out["dob"]):
        raise ApiError(400, "Date of birth must be YYYY-MM-DD.")
    if kind == "places":
        if not partial or "place_type" in body:
            out["place_type"] = one_of(s(body, "place_type", 20, upper=True) or "OTHER", seed.PLACE_TYPES, "place_type")
        if "address" in out:
            out["address_key"] = address_key(out["address"])
    if kind == "vehicles":
        if "plate" in out:
            out["plate_key"] = plate_key(out["plate"])
        if not partial and not (out.get("plate") or out.get("vin")):
            raise ApiError(400, "Enter a plate or a VIN.")
        if not partial or "owner_person_id" in body:
            oid = num(body, "owner_person_id", integer=True)
            if oid is not None:
                get_record(c, req, "persons", oid)
            out["owner_person_id"] = oid
    return out


def get_record(c, req, kind, rid):
    r = c.execute(f"SELECT * FROM {KINDS[kind]['table']} WHERE id=? AND agency_id=?",
                  (rid, req.app.agency_id)).fetchone()
    if not r:
        raise ApiError(404, f"{KINDS[kind]['label'].title()} record not found.")
    return row_to_dict(r)


# ---------------------------------------------------------------------------
# Search / view / create / update
# ---------------------------------------------------------------------------
def search(req, kind):
    require(req, "rms.view")
    q = req.query
    t = KINDS[kind]["table"]
    where, args = ["agency_id=?"], [req.app.agency_id]
    if q.get("include_inactive") != "1":
        where.append("active=1")
    text = (q.get("q") or "").strip()
    if kind == "persons":
        for tok in [x for x in re.split(r"[,\s]+", text) if x]:
            where.append("(last_name LIKE ? ESCAPE '\\' OR first_name LIKE ? ESCAPE '\\' OR aliases LIKE ? ESCAPE '\\'"
                         " OR dl_number = ? OR phone LIKE ? ESCAPE '\\')")
            args += [tok.replace("%", "") + "%", tok.replace("%", "") + "%", like(tok), tok.upper(), like(tok)]
        if q.get("dob"):
            where.append("dob=?")
            args.append(q["dob"])
    elif kind == "places":
        if text:
            where.append("(address_key LIKE ? ESCAPE '\\' OR name LIKE ? ESCAPE '\\' OR contact_name LIKE ? ESCAPE '\\')")
            args += [like(address_key(text) or text), like(text), like(text)]
    else:
        for tok in [x for x in re.split(r"[\s]+", text) if x]:
            where.append("(plate_key LIKE ? ESCAPE '\\' OR vin LIKE ? ESCAPE '\\' OR make LIKE ? ESCAPE '\\'"
                         " OR model LIKE ? ESCAPE '\\' OR color LIKE ? ESCAPE '\\')")
            args += [like(plate_key(tok) or tok), like(tok.upper()), like(tok), like(tok), like(tok)]
    if q.get("flagged") == "1":
        where.append("flags <> ''")
    order = {"persons": "last_name, first_name", "places": "address_key", "vehicles": "plate_key"}[kind]
    rows = c_rows(req, f"SELECT * FROM {t} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT 100", args)
    with req.app.db.tx() as wc:
        req.app.db.audit(wc, req.user, req.ip, "RMS_SEARCH", t, None,
                         {k: v for k, v in q.items() if v} | {"results": len(rows)})
    return {"results": [summary(kind, r) for r in rows]}


def c_rows(req, sql, args):
    return rows_to_list(req.app.db.conn().execute(sql, args))


def summary(kind, r):
    return {"id": r["id"], "ref": f"{PREFIX[kind]}-{r['id']}", "description": describe(kind, r),
            "flags": [f for f in (r["flags"] or "").split(",") if f], "flag_note": r["flag_note"],
            "active": r["active"]}


def history(c, req, kind, r):
    aid = req.app.agency_id
    if kind == "persons":
        return rows_to_list(c.execute(
            """SELECT k.id, k.call_number, k.received_at, k.call_type, k.discipline, k.disposition, k.status,
                      k.location_address, group_concat(DISTINCT p.role) AS role
               FROM call_persons p JOIN calls k ON k.id = p.call_id
               WHERE p.rms_person_id=? AND p.deleted=0 AND k.agency_id=? GROUP BY k.id
               ORDER BY k.received_at DESC LIMIT 300""", (r["id"], aid)))
    if kind == "vehicles":
        return rows_to_list(c.execute(
            """SELECT k.id, k.call_number, k.received_at, k.call_type, k.discipline, k.disposition, k.status,
                      k.location_address, group_concat(DISTINCT v.role) AS role
               FROM call_vehicles v JOIN calls k ON k.id = v.call_id
               WHERE v.rms_vehicle_id=? AND v.deleted=0 AND k.agency_id=? GROUP BY k.id
               ORDER BY k.received_at DESC LIMIT 300""", (r["id"], aid)))
    return rows_to_list(c.execute(
        """SELECT id, call_number, received_at, call_type, discipline, disposition, status, location_address,
                  NULL AS role FROM calls
           WHERE agency_id=? AND (rms_place_id=? OR location_key=?) ORDER BY received_at DESC LIMIT 300""",
        (aid, r["id"], r["address_key"])))


def view(req, kind, rid):
    require(req, "rms.view")
    c = req.app.db.conn()
    r = get_record(c, req, kind, rid)
    out = {"record": r, "ref": f"{PREFIX[kind]}-{rid}", "description": describe(kind, r), "history": history(c, req, kind, r)}
    if kind == "persons":
        out["vehicles"] = [summary("vehicles", v) for v in c.execute(
            "SELECT * FROM rms_vehicles WHERE owner_person_id=? AND agency_id=? ORDER BY id", (rid, req.app.agency_id))]
    if kind == "vehicles" and r["owner_person_id"]:
        out["owner"] = summary("persons", get_record(c, req, "persons", r["owner_person_id"]))
    if can(req.user, "report.view"):
        if kind == "persons":
            out["reports"] = rows_to_list(c.execute(
                "SELECT r.id, r.report_number, r.title, r.status, r.occurred_from, group_concat(DISTINCT x.role) AS role"
                " FROM rpt_persons x JOIN rpt_reports r ON r.id=x.report_id WHERE x.rms_person_id=? GROUP BY r.id"
                " ORDER BY r.occurred_from DESC", (rid,)))
            out["arrests"] = rows_to_list(c.execute(
                "SELECT a.id, a.arrest_number, a.arrested_at, (SELECT group_concat(description, '; ') FROM rpt_charges"
                " WHERE arrest_id=a.id) AS charges FROM rpt_arrests a WHERE a.rms_person_id=? ORDER BY a.arrested_at DESC",
                (rid,)))
            out["property"] = rows_to_list(c.execute(
                "SELECT id, item_number, description, status FROM rpt_property WHERE owner_person_id=? ORDER BY id", (rid,)))
        elif kind == "vehicles":
            out["reports"] = rows_to_list(c.execute(
                "SELECT r.id, r.report_number, r.title, r.status, r.occurred_from, x.role FROM rpt_vehicles x"
                " JOIN rpt_reports r ON r.id=x.report_id WHERE x.rms_vehicle_id=? ORDER BY r.occurred_from DESC", (rid,)))
        else:
            out["reports"] = rows_to_list(c.execute(
                "SELECT id, report_number, title, status, occurred_from, NULL AS role FROM rpt_reports"
                " WHERE rms_place_id=? ORDER BY occurred_from DESC", (rid,)))
    with req.app.db.tx() as wc:
        req.app.db.audit(wc, req.user, req.ip, "RMS_VIEW", KINDS[kind]["table"], rid)
    return out


def _insert(c, req, kind, f):
    now = now_iso()
    cols = ["agency_id", "created_at", "created_by", "updated_at", "updated_by"] + list(f)
    vals = [req.app.agency_id, now, req.user["id"], now, req.user["id"]] + list(f.values())
    rid = c.execute(f"INSERT INTO {KINDS[kind]['table']}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    vals).lastrowid
    req.app.db.audit(c, req.user, req.ip, "RMS_CREATE", KINDS[kind]["table"], rid,
                     {k: v for k, v in f.items() if k not in ("address_key", "plate_key")})
    return rid


def create(req, kind):
    require(req, "rms.edit")
    with req.app.db.tx() as c:
        f = _fields(c, req, kind, req.body, partial=False)
        if kind == "places":
            dup = c.execute("SELECT id FROM rms_places WHERE agency_id=? AND address_key=? AND active=1",
                            (req.app.agency_id, f["address_key"])).fetchone()
            if dup:
                raise ApiError(409, f"A place record already exists for this address (L-{dup[0]}).", {"id": dup[0]})
        rid = _insert(c, req, kind, f)
    return {"id": rid, "ref": f"{PREFIX[kind]}-{rid}"}


def update(req, kind, rid):
    require(req, "rms.edit")
    with req.app.db.tx() as c:
        r = get_record(c, req, kind, rid)
        ver = req.body.get("version")
        if ver is not None and int(ver) != r["version"]:
            raise ApiError(409, "This record was changed by someone else. Reload and try again.")
        f = _fields(c, req, kind, req.body, partial=True)
        if "active" in req.body:
            f["active"] = 1 if req.body["active"] else 0
        changes = {k: {"from": r[k], "to": v} for k, v in f.items() if r[k] != v}
        if not changes:
            return {"ok": True, "version": r["version"]}
        c.execute(f"UPDATE {KINDS[kind]['table']} SET {', '.join(k + '=?' for k in changes)}, updated_at=?,"
                  f" updated_by=?, version=version+1 WHERE id=?",
                  [f[k] for k in changes] + [now_iso(), req.user["id"], rid])
        req.app.db.audit(c, req.user, req.ip, "RMS_UPDATE", KINDS[kind]["table"], rid,
                         {k: v for k, v in changes.items() if k not in ("address_key", "plate_key")})
        return {"ok": True, "version": r["version"] + 1}


# ---------------------------------------------------------------------------
# Linking calls to records
# ---------------------------------------------------------------------------
def caution_text(kind, r):
    fl = [flag_label(f) for f in (r["flags"] or "").split(",") if f]
    if not fl:
        return None
    what = {"persons": "person", "places": "premises", "vehicles": "vehicle"}[kind]
    return f"CAUTION on file for {what} {describe(kind, r)}: {', '.join(fl)}" + (f" - {r['flag_note']}" if r["flag_note"] else "")


def _link_entity(req, kind, entity_id):
    """Link a person/vehicle on a call to a master record, creating the record from it if asked."""
    if not (can(req.user, "rms.edit") or can(req.user, "entity.edit")):
        raise ApiError(403, "You do not have permission for this action.")
    tbl, col = ("call_persons", "rms_person_id") if kind == "persons" else ("call_vehicles", "rms_vehicle_id")
    with req.app.db.tx() as c:
        e = c.execute(f"SELECT e.* FROM {tbl} e JOIN calls k ON k.id=e.call_id WHERE e.id=? AND k.agency_id=?"
                      " AND e.deleted=0", (entity_id, req.app.agency_id)).fetchone()
        if not e:
            raise ApiError(404, "Not found.")
        e = row_to_dict(e)
        if req.body.get("unlink"):
            c.execute(f"UPDATE {tbl} SET {col}=NULL WHERE id=?", (entity_id,))
            add_narrative(c, req, e["call_id"], f"{KINDS[kind]['label'].title()} record link removed", "SYSTEM")
            touch_call(c, e["call_id"])
            req.app.db.audit(c, req.user, req.ip, "RMS_UNLINK", tbl, entity_id, {"was": e[col]})
            return {"ok": True}
        if req.body.get("create"):
            require(req, "rms.edit")
            src = {k: e.get(k) for k in KINDS[kind]["fields"] if e.get(k)}
            if kind == "persons" and not src.get("last_name"):
                raise ApiError(400, "Enter at least a last name on the call before creating a record.")
            if kind == "vehicles" and not (src.get("plate") or src.get("vin")):
                raise ApiError(400, "Enter a plate or VIN on the call before creating a record.")
            f = _fields(c, req, kind, src, partial=False)
            rid = _insert(c, req, kind, f)
        else:
            rid = num(req.body, "rms_id", integer=True, required=True)
        r = get_record(c, req, kind, rid)
        c.execute(f"UPDATE {tbl} SET {col}=? WHERE id=?", (rid, entity_id))
        add_narrative(c, req, e["call_id"],
                      f"{KINDS[kind]['label'].title()} linked to record {PREFIX[kind]}-{rid}: {describe(kind, r)}", "SYSTEM")
        warn = caution_text(kind, r)
        if warn:
            add_narrative(c, req, e["call_id"], warn, "SYSTEM")
        touch_call(c, e["call_id"])
        req.app.db.audit(c, req.user, req.ip, "RMS_LINK", tbl, entity_id, {"record": rid, "created": bool(req.body.get("create"))})
    return {"ok": True, "id": rid}


def link_place(req, call_id):
    if not (can(req.user, "rms.edit") or can(req.user, "call.edit")):
        raise ApiError(403, "You do not have permission for this action.")
    with req.app.db.tx() as c:
        call = get_call(c, req, call_id)
        if req.body.get("unlink"):
            c.execute("UPDATE calls SET rms_place_id=NULL WHERE id=?", (call_id,))
            add_narrative(c, req, call_id, "Place record link removed", "SYSTEM")
            touch_call(c, call_id)
            req.app.db.audit(c, req.user, req.ip, "RMS_UNLINK", "calls", call_id, {"was": call["rms_place_id"]})
            return {"ok": True}
        if req.body.get("create"):
            require(req, "rms.edit")
            if not call["location_address"]:
                raise ApiError(400, "The call has no address to create a place record from.")
            existing = c.execute("SELECT id FROM rms_places WHERE agency_id=? AND address_key=? AND active=1",
                                 (req.app.agency_id, address_key(call["location_address"]))).fetchone()
            if existing:
                rid = existing[0]
            else:
                f = _fields(c, req, "places", {"address": call["location_address"], "city": call["location_city"],
                                               "name": call["location_common"]}, partial=False)
                rid = _insert(c, req, "places", f)
        else:
            rid = num(req.body, "rms_id", integer=True, required=True)
        r = get_record(c, req, "places", rid)
        c.execute("UPDATE calls SET rms_place_id=? WHERE id=?", (rid, call_id))
        add_narrative(c, req, call_id, f"Location linked to place record L-{rid}: {describe('places', r)}", "SYSTEM")
        warn = caution_text("places", r)
        if warn:
            add_narrative(c, req, call_id, warn, "SYSTEM")
        touch_call(c, call_id)
        req.app.db.audit(c, req.user, req.ip, "RMS_LINK", "calls", call_id, {"place": rid})
    return {"ok": True, "id": rid}


def auto_link_place(c, req, call_id):
    """Called when a call's address is set: link the matching place record and announce any hazards."""
    call = c.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
    key = address_key(call["location_address"])
    c.execute("UPDATE calls SET location_key=? WHERE id=?", (key, call_id))
    if not key:
        return
    r = c.execute("SELECT * FROM rms_places WHERE agency_id=? AND address_key=? AND active=1 ORDER BY id LIMIT 1",
                  (call["agency_id"], key)).fetchone()
    if not r or call["rms_place_id"] == r["id"]:
        return
    c.execute("UPDATE calls SET rms_place_id=? WHERE id=?", (r["id"], call_id))
    add_narrative(c, req, call_id, f"Address matches place record L-{r['id']}: {describe('places', r)}", "SYSTEM")
    warn = caution_text("places", r)
    if warn:
        add_narrative(c, req, call_id, warn, "SYSTEM")


def call_cautions(c, call_id):
    """All flags on records linked to a call: [{kind, id, ref, description, flags, note}]."""
    out = []
    for kind, sql in (
        ("places", "SELECT p.* FROM rms_places p JOIN calls k ON k.rms_place_id = p.id WHERE k.id=?"),
        ("persons", "SELECT DISTINCT r.* FROM rms_persons r JOIN call_persons e ON e.rms_person_id = r.id"
                    " WHERE e.call_id=? AND e.deleted=0"),
        ("vehicles", "SELECT DISTINCT r.* FROM rms_vehicles r JOIN call_vehicles e ON e.rms_vehicle_id = r.id"
                     " WHERE e.call_id=? AND e.deleted=0"),
    ):
        for r in c.execute(sql, (call_id,)).fetchall():
            if r["flags"]:
                out.append(summary(kind, r) | {"kind": kind})
    return out


def enrich_call_detail(c, req, out):
    """Adds linked-record summaries, match suggestions and cautions to the call view."""
    aid = req.app.agency_id
    call = out["call"]
    if call.get("rms_place_id"):
        r = c.execute("SELECT * FROM rms_places WHERE id=?", (call["rms_place_id"],)).fetchone()
        out["place"] = summary("places", r) | {"contact": " ".join(x for x in (r["contact_name"], r["contact_phone"]) if x),
                                               "notes": r["notes"]} if r else None
    else:
        out["place"] = None
    for p in out["persons"]:
        if p.get("rms_person_id"):
            r = c.execute("SELECT * FROM rms_persons WHERE id=?", (p["rms_person_id"],)).fetchone()
            p["record"] = summary("persons", r) if r else None
        elif p.get("last_name"):
            cands = c.execute(
                "SELECT * FROM rms_persons WHERE agency_id=? AND active=1 AND last_name=? COLLATE NOCASE"
                " AND (? IS NULL OR dob IS NULL OR dob=?) AND (? IS NULL OR first_name IS NULL OR first_name LIKE ?)"
                " ORDER BY (dob=?) DESC, id LIMIT 3",
                (aid, p["last_name"], p["dob"], p["dob"], p["first_name"], (p["first_name"] or "")[:1] + "%", p["dob"]))
            p["suggest"] = [summary("persons", r) for r in cands]
    for v in out["vehicles"]:
        if v.get("rms_vehicle_id"):
            r = c.execute("SELECT * FROM rms_vehicles WHERE id=?", (v["rms_vehicle_id"],)).fetchone()
            v["record"] = summary("vehicles", r) if r else None
        else:
            pk = plate_key(v.get("plate"))
            cands = c.execute(
                "SELECT * FROM rms_vehicles WHERE agency_id=? AND active=1 AND ((plate_key=? AND (? IS NULL OR"
                " plate_state IS NULL OR plate_state=?)) OR (vin IS NOT NULL AND vin=?)) LIMIT 3",
                (aid, pk, v.get("plate_state"), v.get("plate_state"), v.get("vin"))) if (pk or v.get("vin")) else []
            v["suggest"] = [summary("vehicles", r) for r in cands]
    out["cautions"] = call_cautions(c, call["id"])
    out["reports"] = rows_to_list(c.execute(
        "SELECT id, report_number, title, status FROM rpt_reports WHERE call_id=? ORDER BY id", (call["id"],)))
    out["arrests"] = rows_to_list(c.execute(
        "SELECT a.id, a.arrest_number, p.last_name, p.first_name FROM rpt_arrests a JOIN rms_persons p"
        " ON p.id=a.rms_person_id WHERE a.call_id=? ORDER BY a.id", (call["id"],)))
    return out


def link_entity_person(req, eid):
    return _link_entity(req, "persons", eid)


def link_entity_vehicle(req, eid):
    return _link_entity(req, "vehicles", eid)


for _kind in KINDS:
    ROUTES.extend([
        _r("GET", rf"/api/rms/{_kind}", (lambda k: lambda req: search(req, k))(_kind)),
        _r("POST", rf"/api/rms/{_kind}", (lambda k: lambda req: create(req, k))(_kind)),
        _r("GET", rf"/api/rms/{_kind}/(\d+)", (lambda k: lambda req, i: view(req, k, i))(_kind)),
        _r("PUT", rf"/api/rms/{_kind}/(\d+)", (lambda k: lambda req, i: update(req, k, i))(_kind)),
    ])
ROUTES.extend([
    _r("POST", r"/api/persons/(\d+)/link", link_entity_person),
    _r("POST", r"/api/vehicles/(\d+)/link", link_entity_vehicle),
    _r("POST", r"/api/calls/(\d+)/place-link", link_place),
])
