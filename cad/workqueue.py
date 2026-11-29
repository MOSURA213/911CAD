"""Primary officer, case notes and the officer work queue.

* Each call can have a primary officer (a user). It is set automatically from the officer signed on to the first
  unit dispatched, and dispatch / supervisors can change it; an officer can take a call themselves.
* Case notes are notes on a call, separate from the dispatch narrative. Anyone can add one; only the person who
  wrote a note can edit it, and the database keeps every earlier version (call_case_note_versions).
* When a call with a primary officer is closed it appears in that officer's work queue (and, like every closed
  call, on the Inactive tab) until the officer marks the case notes complete.
"""
from .api import ApiError, ROUTES, _r, add_narrative, can, get_call, require, s, touch_call
from .util import now_iso, rows_to_list

# Anyone can be assigned a call (dispatchers included); officers are listed first in the picker.
ASSIGNABLE_ROLES = ("officer", "supervisor", "admin", "dispatcher", "records")


def _officer(c, req, user_id):
    r = c.execute("SELECT id, full_name, badge, role, active FROM users WHERE id=? AND agency_id=?",
                  (user_id, req.app.agency_id)).fetchone()
    if not r or not r["active"] or r["role"] not in ASSIGNABLE_ROLES:
        raise ApiError(400, "Pick an active user.")
    return r


def officer_label(r):
    return r["full_name"] + (f" #{r['badge']}" if r["badge"] else "")


def set_primary(c, req, call, user_id, how):
    """Set (or clear, with None) the call's primary officer. A new officer gets a fresh work-queue item."""
    if (call.get("primary_officer_id") or None) == user_id:
        return
    name = officer_label(_officer(c, req, user_id)) if user_id else None
    c.execute("UPDATE calls SET primary_officer_id=?, casework_done_at=NULL, casework_done_by=NULL WHERE id=?",
              (user_id, call["id"]))
    touch_call(c, call["id"])
    add_narrative(c, req, call["id"], f"Assigned to {name} ({how})" if name else "Assignment cleared", "SYSTEM")
    req.app.db.audit(c, req.user, req.ip, "PRIMARY_OFFICER", "call", call["id"],
                     {"from": call.get("primary_officer_id"), "to": user_id, "how": how})


def auto_primary(c, req, call_id):
    """Called after units are dispatched and when a call closes: if the call has no primary officer yet, use the
    officer signed on to the primary unit (or the first unit that has one)."""
    call = dict(c.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone())
    if call.get("primary_officer_id"):
        return
    r = c.execute("SELECT cu.officer_user_id FROM call_units cu JOIN users u ON u.id = cu.officer_user_id"
                  " WHERE cu.call_id=? AND u.active=1"
                  " ORDER BY cu.is_primary DESC, cu.dispatched_at, cu.id LIMIT 1", (call_id,)).fetchone()
    if r:
        set_primary(c, req, call, r[0], "signed on to the primary unit")


def claim_if_unassigned(c, req, call_id, how):
    """Writing a report or field note on a call nobody is assigned to assigns it to you."""
    call = dict(c.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone())
    if not call.get("primary_officer_id"):
        set_primary(c, req, call, req.user["id"], how)


def enrich_call_detail(c, req, out):
    call = out["call"]
    pid = call.get("primary_officer_id")
    r = c.execute("SELECT id, full_name, badge FROM users WHERE id=?", (pid,)).fetchone() if pid else None
    out["primary_officer"] = {"id": r["id"], "name": officer_label(r)} if r else None
    out["case_notes"] = rows_to_list(c.execute(
        "SELECT n.id, n.at, n.text, n.edited_at, n.user_id, u.full_name, u.badge FROM call_case_notes n"
        " JOIN users u ON u.id=n.user_id WHERE n.call_id=? ORDER BY n.at, n.id", (call["id"],)))
    for n in out["case_notes"]:
        n["versions"] = rows_to_list(c.execute(
            "SELECT text, written_at, replaced_at FROM call_case_note_versions WHERE note_id=? ORDER BY id", (n["id"],)))
    if call.get("casework_done_by"):
        d = c.execute("SELECT full_name FROM users WHERE id=?", (call["casework_done_by"],)).fetchone()
        out["casework_done_name"] = d["full_name"] if d else None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
def list_officers(req):
    require(req, "view")
    return {"officers": [{"id": r["id"], "name": officer_label(r), "role": r["role"]} for r in req.app.db.conn().execute(
        "SELECT id, full_name, badge, role FROM users WHERE agency_id=? AND active=1 AND role IN (?,?,?,?,?)"
        " ORDER BY role NOT IN ('officer','supervisor'), full_name COLLATE NOCASE", (req.app.agency_id, *ASSIGNABLE_ROLES))]}


def primary_officer(req, call_id):
    """Body {user_id}. Supervisors set anyone at any time (or null to clear); dispatch sets anyone while the call is
    open; anyone can assign a call to themselves while it's open, or after it's closed if nobody has it."""
    uid = req.body.get("user_id")
    if uid is not None and not isinstance(uid, int):
        raise ApiError(400, "Invalid officer.")
    with req.app.db.tx() as c:
        call = get_call(c, req, call_id)
        closed, taken = call["status"] == "CLOSED", bool(call.get("primary_officer_id"))
        if can(req.user, "report.approve"):
            how = "assigned to self" if uid == req.user["id"] else "set by " + req.user["username"]
        elif uid == req.user["id"] and req.user["id"] is not None:
            if closed and taken:
                raise ApiError(409, "This closed call is already assigned. Ask a supervisor to reassign it.")
            how = "assigned to self"
        elif can(req.user, "call.edit"):
            if closed:
                raise ApiError(409, "The call is closed. A supervisor must change who it's assigned to.")
            how = "set by " + req.user["username"]
        else:
            raise ApiError(403, "You can only assign a call to yourself.")
        set_primary(c, req, call, uid, how)
    return {"ok": True}


def add_case_note(req, call_id):
    require(req, "view")  # anyone signed in
    text = s(req.body, "text", 20000, required=True)
    with req.app.db.tx() as c:
        call = get_call(c, req, call_id)
        nid = c.execute("INSERT INTO call_case_notes(call_id, user_id, at, text) VALUES (?,?,?,?)",
                        (call_id, req.user["id"], now_iso(), text)).lastrowid
        touch_call(c, call_id)
        claim_if_unassigned(c, req, call_id, "wrote a field note")
        req.app.db.audit(c, req.user, req.ip, "CASE_NOTE_ADD", "call", call_id, {"note_id": nid, "length": len(text)})
    req.app.archiver.poke()
    return {"ok": True, "id": nid}


def edit_case_note(req, note_id):
    """Only the note's author can change it - not a supervisor or admin. The previous text is kept."""
    require(req, "view")
    text = s(req.body, "text", 20000, required=True)
    with req.app.db.tx() as c:
        n = c.execute("SELECT n.* FROM call_case_notes n JOIN calls k ON k.id=n.call_id WHERE n.id=? AND k.agency_id=?",
                      (note_id, req.app.agency_id)).fetchone()
        if not n:
            raise ApiError(404, "Case note not found.")
        if n["user_id"] != req.user["id"]:
            raise ApiError(403, "You can only edit your own case notes.")
        if n["text"] == text:
            return {"ok": True}
        c.execute("UPDATE call_case_notes SET text=?, edited_at=? WHERE id=?", (text, now_iso(), note_id))
        touch_call(c, n["call_id"])
        req.app.db.audit(c, req.user, req.ip, "CASE_NOTE_EDIT", "call", n["call_id"],
                         {"note_id": note_id, "length": len(text)})
    req.app.archiver.poke()
    return {"ok": True}


def casework(req, call_id):
    """Body {done: true|false}. The primary officer (or a supervisor) marks the case notes complete / not complete."""
    done = bool(req.body.get("done"))
    with req.app.db.tx() as c:
        call = get_call(c, req, call_id)
        if call.get("primary_officer_id") != req.user["id"] and not can(req.user, "report.approve"):
            raise ApiError(403, "Only the primary officer or a supervisor can do that.")
        if done and call["status"] != "CLOSED":
            raise ApiError(409, "The call is still open. Case notes can be completed once it's closed.")
        if done and not call.get("primary_officer_id"):
            raise ApiError(409, "Assign the call to someone first.")
        if done and not c.execute("SELECT 1 FROM call_case_notes WHERE call_id=? LIMIT 1", (call_id,)).fetchone():
            raise ApiError(400, "Write at least one case note first.")
        c.execute("UPDATE calls SET casework_done_at=?, casework_done_by=? WHERE id=?",
                  (now_iso() if done else None, req.user["id"] if done else None, call_id))
        touch_call(c, call_id)
        add_narrative(c, req, call_id, "Case notes marked complete" if done else "Case notes reopened", "SYSTEM")
        req.app.db.audit(c, req.user, req.ip, "CASEWORK_DONE" if done else "CASEWORK_REOPEN", "call", call_id)
    req.app.archiver.poke()
    return {"ok": True}


QUEUE_SQL = """SELECT k.id, k.call_number, k.case_number, k.received_at, k.closed_at, k.call_type, k.discipline,
       k.location_address, k.location_city, k.location_common, k.disposition, k.casework_done_at,
       k.primary_officer_id, u.full_name AS officer_name, u.badge AS officer_badge,
       (SELECT count(*) FROM call_case_notes n WHERE n.call_id = k.id) AS notes,
       (SELECT max(at) FROM call_case_notes n WHERE n.call_id = k.id) AS last_note_at
  FROM calls k JOIN users u ON u.id = k.primary_officer_id
 WHERE k.agency_id = ? AND k.status = 'CLOSED'"""


def work_queue(req):
    """?officer=ID|all (supervisors; default: yourself) &show=open|done"""
    require(req, "view")
    q = req.query
    who = q.get("officer") or str(req.user["id"])
    if who != str(req.user["id"]) and not can(req.user, "report.approve"):
        raise ApiError(403, "You can see only your own work queue.")
    sql, args = QUEUE_SQL, [req.app.agency_id]
    if who != "all":
        if not who.isdigit():
            raise ApiError(400, "Invalid officer.")
        sql += " AND k.primary_officer_id = ?"
        args.append(int(who))
    if q.get("show") == "done":
        sql += " AND k.casework_done_at IS NOT NULL ORDER BY k.casework_done_at DESC LIMIT 200"
    else:
        sql += " AND k.casework_done_at IS NULL ORDER BY k.closed_at"
    return {"items": rows_to_list(req.app.db.conn().execute(sql, args))}


def my_queue_count(c, req):
    return c.execute("SELECT count(*) FROM calls WHERE agency_id=? AND status='CLOSED' AND primary_officer_id=?"
                     " AND casework_done_at IS NULL", (req.app.agency_id, req.user["id"])).fetchone()[0]


ROUTES.extend([
    _r("GET", r"/api/officers", list_officers),
    _r("GET", r"/api/workqueue", work_queue),
    _r("POST", r"/api/calls/(\d+)/primary-officer", primary_officer),
    _r("POST", r"/api/calls/(\d+)/case-notes", add_case_note),
    _r("PUT", r"/api/case-notes/(\d+)", edit_case_note),
    _r("POST", r"/api/calls/(\d+)/casework", casework),
])
