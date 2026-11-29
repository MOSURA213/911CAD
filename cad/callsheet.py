"""Fire / EMS call sheets: fills the department's own "Fire Call Sheet" / "EMS Call Sheet" PDF forms (cad/forms/)
from a CapitalCAD call, so dispatch can send the completed sheet to the fire department or ambulance service.

The filled PDF stays a fillable form, so a crew or dispatcher can still correct it in any PDF reader.
"""
import os
from datetime import datetime

from .pdffill import fill_form

FORMS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forms")
TEMPLATES = {"FIRE": "fire-call-sheet.pdf", "EMS": "ems-call-sheet.pdf"}
TITLES = {"FIRE": "Fire", "EMS": "EMS"}
ORIGIN = {"911": "911", "PHONE": "Phone", "WALK_IN": "In Person"}  # the form's Call Origin choices
MAX_UNITS = 4


def _local(iso, fmt):
    if not iso:
        return ""
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().strftime(fmt)


def load(c, call_id):
    """The call plus its units (with each unit's discipline) and narrative."""
    from .archive import load_call
    rec = load_call(c, call_id)
    disc = {r["id"]: r["discipline"] for r in c.execute(
        "SELECT u.id, u.discipline FROM units u JOIN call_units cu ON cu.unit_id=u.id WHERE cu.call_id=?", (call_id,))}
    for u in rec["units"]:
        u["discipline"] = disc.get(u["unit_id"], "POLICE")
    ct = c.execute("SELECT description FROM call_types WHERE agency_id=? AND code=?",
                   (rec["agency_id"], rec["call_type"])).fetchone()
    rec["call_type_desc"] = ct["description"] if ct else ""
    dp = c.execute("SELECT description FROM dispositions WHERE agency_id=? AND code=?",
                   (rec["agency_id"], rec["disposition"] or "")).fetchone()
    rec["disposition_desc"] = dp["description"] if dp else ""
    return rec


def kinds_for(rec):
    """Which sheets apply: FIRE and/or EMS, from the call's discipline and the units sent."""
    found = {rec.get("discipline") or "POLICE"} | {u["discipline"] for u in rec["units"]}
    return [k for k in ("FIRE", "EMS") if k in found]


def values(rec, kind, agency_name=""):
    units = [u for u in rec["units"] if u["discipline"] == kind] or list(rec["units"])
    shown, extra = units[:MAX_UNITS], units[MAX_UNITS:]
    t = lambda iso: _local(iso, "%H:%M")  # noqa: E731
    first_disp = min((u["dispatched_at"] for u in units if u.get("dispatched_at")), default=None)
    nature = rec["call_type"] + (f" - {rec['call_type_desc']}" if rec["call_type_desc"] else "")
    loc = rec.get("location_address") or rec.get("location_common") or ""
    if rec.get("location_city") and rec["location_city"].lower() not in loc.lower():
        loc += f", {rec['location_city']}"
    v = {
        "nature_incident": nature,
        "agency": agency_name,
        "incident_date": _local(rec["received_at"], "%m/%d/%Y"),
        "call_received_time": t(rec["received_at"]),
        "dispatch_time": t(first_disp),
        "incident_location": loc,
    }
    if rec.get("source") in ORIGIN:
        v["call_origin"] = ORIGIN[rec["source"]]
    for i, u in enumerate(shown, 1):
        p = f"unit_{i}"
        v[p] = u["unit_code"]
        v[p + "_dispatched"] = t(u.get("dispatched_at"))
        v[p + "_enroute"] = t(u.get("enroute_at"))
        v[p + "_on_scene"] = t(u.get("onscene_at"))
        v[p + "_enroute_hospital"] = t(u.get("transport_at"))
        v[p + "_arrived_hospital"] = t(u.get("at_hospital_at"))
        v[p + "_clear_return"] = t(u.get("cleared_at"))
    v["dispatch_summary"] = summary(rec, extra)
    return v


def summary(rec, extra_units=()):
    head = [f"CAD call {rec['call_number']}" + (f"  |  Case {rec['case_number']}" if rec.get("case_number") else "")
            + f"  |  Priority {rec['priority']}"]
    bits = []
    if rec.get("location_common") and rec.get("location_address"):
        bits.append(f"Place: {rec['location_common']}")
    if rec.get("location_cross"):
        bits.append(f"Cross: {rec['location_cross']}")
    if rec.get("caller_name") or rec.get("caller_phone"):
        bits.append("Caller: " + " ".join(x for x in (rec.get("caller_name"), rec.get("caller_phone")) if x))
    if bits:
        head.append("  |  ".join(bits))
    ems = []
    if rec.get("chief_complaint"):
        ems.append(f"Chief complaint: {rec['chief_complaint']}")
    if rec.get("patient_count"):
        ems.append(f"Patients: {rec['patient_count']}")
    if rec.get("destination"):
        ems.append(f"Destination: {rec['destination']}")
    if ems:
        head.append("  |  ".join(ems))
    if rec.get("location_notes"):
        head.append(f"Location notes: {rec['location_notes']}")
    if rec.get("summary"):
        head.append(rec["summary"])
    for u in extra_units:
        head.append(f"Also: {u['unit_code']} disp {_local(u.get('dispatched_at'), '%H:%M') or '-'}, "
                    f"on scene {_local(u.get('onscene_at'), '%H:%M') or '-'}, "
                    f"clear {_local(u.get('cleared_at'), '%H:%M') or '-'}")
    for n in rec["narrative"]:
        if n["entry_type"] == "NOTE":
            head.append(f"{_local(n['at'], '%H:%M')} {n['text']}")
    if rec.get("disposition"):
        head.append(f"Disposition: {rec['disposition']}"
                    + (f" - {rec['disposition_desc']}" if rec.get("disposition_desc") else "")
                    + (f" at {_local(rec['closed_at'], '%H:%M')}" if rec.get("closed_at") else ""))
    return "\n".join(head)


def agency_for(config, kind):
    return config.get("callsheets", "fire_agency" if kind == "FIRE" else "ems_agency")


def render(rec, kind, agency_name=""):
    with open(os.path.join(FORMS_DIR, TEMPLATES[kind]), "rb") as f:
        template = f.read()
    return fill_form(template, values(rec, kind, agency_name))


def filename(rec, kind):
    from .archive import safe_name
    return f"{safe_name(rec['call_number'])}-{TITLES[kind]}-Call-Sheet.pdf"
