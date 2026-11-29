/* Browser-only stand-in for the CapitalCAD server, used by the public demo page.
   Fictional agency and data only. Everything lives in memory and resets on reload. */
"use strict";
(function () {
  const PASSWORD = "demo";
  window.CAD_DEMO = {
    loginHint: [
      "Demo accounts (password for all: demo):",
      "dispatch · officer · sergeant · records · admin",
    ],
  };

  const iso = (d = new Date()) => new Date(Math.floor(d.getTime() / 1000) * 1000).toISOString().replace(".000Z", "Z");
  const ago = (min) => iso(new Date(Date.now() - min * 60000));
  const yy = String(new Date().getFullYear()).slice(2);

  const BASE = ["view", "call.create", "call.edit", "call.close", "narrative", "unit.status.any", "unit.crew", "entity.edit", "time.edit", "alert.send", "rms.view", "rms.edit", "report.view"];
  const REPORTING = ["report.view", "report.write", "arrest.write", "property.write"];
  const PERMS = {
    admin: [...BASE, ...REPORTING, "call.reopen", "unit.manage", "export", "audit", "admin", "report.approve", "nibrs"],
    supervisor: [...BASE, ...REPORTING, "call.reopen", "unit.manage", "export", "audit", "report.approve", "nibrs"],
    dispatcher: BASE,
    officer: ["view", "call.create", "narrative", "unit.status.own", "entity.edit", "rms.view", "rms.edit", ...REPORTING],
    records: ["view", "export", "rms.view", "rms.edit", "nibrs", ...REPORTING],
  };
  const REF = {
    call_types: [
      ["ALARM", "Alarm - Burglary/Panic", 2], ["ANIMAL", "Animal Complaint", 4], ["ASSAULT", "Assault", 1],
      ["ASSIST", "Assist Other Agency", 3], ["BURG", "Burglary", 2], ["CHECK", "Building/Area Check", 5],
      ["DISTURB", "Disturbance / Noise", 3], ["DOMESTIC", "Domestic Disturbance", 1], ["DUI", "DUI / Impaired Driver", 2],
      ["FRAUD", "Fraud / Scam", 4], ["LARCENY", "Larceny / Theft", 3], ["MENTAL", "Mental Health Crisis", 1],
      ["MISSING", "Missing Person", 2], ["MVA", "Motor Vehicle Crash", 2], ["MVAINJ", "Motor Vehicle Crash - Injury", 1],
      ["PARKING", "Parking Complaint", 5], ["SUSP", "Suspicious Person/Vehicle", 3], ["TRAFFIC", "Traffic Complaint / Hazard", 3],
      ["TS", "Traffic Stop", 3], ["WELFARE", "Welfare Check", 2], ["911HANG", "911 Hang-up / Open Line", 2], ["OTHER", "Other", 4],
      ["STRUCT", "Structure Fire", 1, "FIRE"], ["FIREALARM", "Fire Alarm Activation", 2, "FIRE"], ["CO", "CO Alarm / Detector", 2, "FIRE"],
      ["VEHFIRE", "Vehicle Fire", 2, "FIRE"], ["GAS", "Gas Leak / Odor", 2, "FIRE"], ["EXTRIC", "Extrication / Entrapment", 1, "FIRE"],
      ["CARDIAC", "Cardiac / Chest Pain", 1, "EMS"], ["BREATH", "Breathing Problem", 1, "EMS"], ["FALL", "Fall", 2, "EMS"],
      ["UNCON", "Unconscious / Unresponsive", 1, "EMS"], ["SICK", "Sick Person", 3, "EMS"], ["LIFTASSIST", "Lift Assist", 4, "EMS"],
    ].map(([code, description, default_priority, discipline], i) => ({ id: i + 1, code, description, default_priority, active: 1, discipline: discipline || (code === "MVAINJ" ? "EMS" : "POLICE") })),
    dispositions: [
      ["REPORT", "Report Taken"], ["ARREST", "Arrest"], ["CITATION", "Citation Issued"], ["WARNING", "Warning Issued"],
      ["ADVISED", "Advised / Mediated"], ["ASSISTED", "Assisted"], ["GOA", "Gone on Arrival"], ["UTL", "Unable to Locate"],
      ["UNFOUNDED", "Unfounded"], ["CANCELLED", "Cancelled"], ["TRANSPORT", "Transported"], ["EXTINGUISHED", "Fire Extinguished"],
      ["FALSEALARM", "False Alarm"], ["TREATED", "Treated, Not Transported"], ["REFUSAL", "Patient Refused Care / Transport"],
    ].map(([code, description], i) => ({ id: i + 1, code, description, active: 1 })),
    priorities: [1, 2, 3, 4, 5],
    sources: ["911", "PHONE", "RADIO", "WALK_IN", "OFFICER", "ALARM_CO", "OTHER_AGENCY", "OTHER"],
    unit_statuses: ["AVAILABLE", "IN_QUARTERS", "DISPATCHED", "ENROUTE", "ONSCENE", "TRANSPORT", "AT_HOSPITAL", "BUSY", "OUT_OF_SERVICE", "OFF_DUTY"],
    call_statuses: ["DISPATCHED", "ENROUTE", "ONSCENE", "TRANSPORT", "AT_HOSPITAL"],
    unit_types: ["PATROL", "SUPERVISOR", "DETECTIVE", "K9", "TRAFFIC", "ENGINE", "LADDER", "TANKER", "RESCUE", "FIRE_CHIEF", "AMBULANCE_ALS", "AMBULANCE_BLS", "EMS_SUPERVISOR", "OTHER"],
    unit_type_discipline: { PATROL: "POLICE", SUPERVISOR: "POLICE", DETECTIVE: "POLICE", K9: "POLICE", TRAFFIC: "POLICE", ENGINE: "FIRE", LADDER: "FIRE", TANKER: "FIRE", RESCUE: "FIRE", FIRE_CHIEF: "FIRE", AMBULANCE_ALS: "EMS", AMBULANCE_BLS: "EMS", EMS_SUPERVISOR: "EMS", OTHER: "POLICE" },
    disciplines: ["POLICE", "FIRE", "EMS"],
    active911: { enabled: true, disciplines: ["FIRE", "EMS"] },
    person_flags: ["ARMED", "VIOLENT", "OFFICER_SAFETY", "MENTAL_HEALTH", "SUICIDE_RISK", "MEDICAL", "PROTECTION_ORDER", "TRESPASS_NOTICE", "ESCAPE_RISK", "DO_NOT_CONTACT_ALONE", "OTHER"],
    place_flags: ["DOG", "WEAPONS", "VIOLENT_OCCUPANT", "OXYGEN_IN_USE", "HAZMAT", "KNOX_BOX", "ALARM_SYSTEM", "ACCESS_ISSUE", "VACANT", "NO_TRESPASS", "OTHER"],
    vehicle_flags: ["STOLEN", "WANTED", "OFFICER_SAFETY", "IMPOUNDED", "OTHER"],
    place_types: ["RESIDENCE", "BUSINESS", "SCHOOL", "GOVERNMENT", "MEDICAL", "PUBLIC_SPACE", "INTERSECTION", "OTHER"],
    ...((window.CAD_DEMO_REF || {}).ref || {}),
    person_roles: ["COMPLAINANT", "CALLER", "VICTIM", "SUSPECT", "WITNESS", "ARRESTEE", "DRIVER", "PASSENGER", "OWNER", "SUBJECT", "MISSING", "PATIENT", "OTHER"],
    vehicle_roles: ["INVOLVED", "SUSPECT", "VICTIM", "TOWED", "STOLEN", "RECOVERED", "ABANDONED", "OTHER"],
    roles: ["admin", "supervisor", "dispatcher", "officer", "records"],
  };

  // ------------------------------------------------------------------ state
  const db = { seq: 1, users: [], units: [], calls: [], narrative: [], callUnits: [], persons: [], vehicles: [], usl: [], audit: [], alerts: [], caseNotes: [], rms: { persons: [], places: [], vehicles: [] }, rpt: { reports: [], offenses: [], persons: [], vehicles: [], supps: [], arrests: [], charges: [], property: [], custody: [] }, counters: { call: 0, case: 0, arrest: 0, property: 0 }, ids: {} };
  const nextId = (t) => (db.ids[t] = (db.ids[t] || 0) + 1);
  let session = null;

  const mkUser = (username, full_name, role, badge) => db.users.push({
    id: nextId("users"), username, full_name, role, badge, active: 1, totp_enabled: 1, must_change_pw: 0, locked: false,
    last_login_at: ago(60 * 20), created_at: ago(60 * 24 * 10),
  });
  mkUser("dispatch", "Dana Dispatcher", "dispatcher", "D12");
  mkUser("officer", "Ofc. Pat Rowe", "officer", "214");
  mkUser("sergeant", "Sgt. Lee Marsh", "supervisor", "105");
  mkUser("records", "Robin Records", "records", null);
  mkUser("admin", "Alex Admin", "admin", null);

  const mkUnit = (unit_code, unit_type, officer_name, status, officer_user_id = null) => db.units.push({
    id: nextId("units"), unit_code, description: null, unit_type, status, status_at: ago(40), current_call_id: null,
    officer_user_id, officer_name, active: 1, discipline: REF.unit_type_discipline[unit_type] || "POLICE",
  });
  mkUnit("P1", "PATROL", "Ofc. Kim Hale #211", "AVAILABLE");
  mkUnit("P2", "PATROL", "Ofc. Pat Rowe #214", "AVAILABLE", 2);
  mkUnit("P3", "PATROL", "Ofc. Sam Ortiz #220", "AVAILABLE");
  mkUnit("P4", "PATROL", null, "OFF_DUTY");
  mkUnit("S1", "SUPERVISOR", "Sgt. Lee Marsh #105", "AVAILABLE", 3);
  mkUnit("E1", "ENGINE", "Lt. R. Cole + 2", "IN_QUARTERS");
  mkUnit("L1", "LADDER", "Capt. J. Hart + 1", "IN_QUARTERS");
  mkUnit("A1", "AMBULANCE_ALS", "Medic D. Shaw / EMT T. Ray", "AVAILABLE");
  mkUnit("A2", "AMBULANCE_BLS", "EMT K. Lund / EMT M. Ito", "IN_QUARTERS");

  const user = () => session;
  const sysUser = () => session || db.users[0];
  function audit(action, entity, entity_id, detail) {
    const u = session;
    db.audit.push({ id: db.audit.length + 1, at: iso(), user_id: u ? u.id : null, username: u ? u.username : null, ip: "demo",
      action, entity: entity || null, entity_id: entity_id == null ? null : String(entity_id), detail: detail ? JSON.stringify(detail) : null });
  }
  function narr(call_id, text, entry_type = "NOTE", at = iso(), u = sysUser()) {
    db.narrative.push({ id: nextId("narr"), call_id, at, user_id: u.id, username: u.username, entry_type, text });
  }
  const touch = (c) => { c.updated_at = iso(); c.version += 1; };
  const bump = () => { db.seq += 1; };
  const fmtCall = (n) => `${yy}DPD${String(n).padStart(4, "0")}`;
  const fmtCase = (n) => `${yy}DPD-${String(n).padStart(5, "0")}`;

  class E extends Error { constructor(status, msg) { super(msg); this.status = status; } }
  const can = (p) => session && PERMS[session.role].includes(p);
  const need = (p) => { if (!can(p)) { audit("ACCESS_DENIED", "path", p); throw new E(403, "You do not have permission for this action."); } };
  const getCall = (id) => { const c = db.calls.find((x) => x.id === id); if (!c) throw new E(404, "Call not found."); return c; };
  const getUnit = (id) => { const u = db.units.find((x) => x.id === id); if (!u) throw new E(404, "Unit not found."); return u; };
  const clean = (v, upper) => (v === undefined || v === null || String(v).trim() === "" ? null : (upper ? String(v).trim().toUpperCase() : String(v).trim()));

  // ------------------------------------------------------------------ unit status (mirrors server rules)
  const TIME = { DISPATCHED: "dispatched_at", ENROUTE: "enroute_at", ONSCENE: "onscene_at", TRANSPORT: "transport_at", AT_HOSPITAL: "at_hospital_at" };
  const LABEL = { DISPATCHED: "dispatched", ENROUTE: "en route", ONSCENE: "on scene", TRANSPORT: "transporting", AT_HOSPITAL: "at hospital" };
  function page(callId, discipline, kind, note) {
    if (!REF.active911.disciplines.includes(discipline)) return;
    if (kind === "AUTO" && db.alerts.some((a) => a.call_id === callId && a.discipline === discipline && a.kind === "AUTO")) return;
    const a = { id: nextId("alerts"), call_id: callId, discipline, kind, status: "SENT", created_at: iso(), sent_at: iso(), attempts: 1, note: note || null };
    db.alerts.push(a);
    const units = db.callUnits.filter((x) => x.call_id === callId && !x.cleared_at && (getUnit(x.unit_id).discipline === discipline)).map((x) => x.unit_code);
    narr(callId, `Active911 alert sent (${discipline})${units.length ? ": " + units.join(", ") : ""} [simulated in demo]`, "SYSTEM");
  }
  function clearFromCall(unit, reason, at) {
    if (!unit.current_call_id) return;
    const cu = db.callUnits.find((x) => x.call_id === unit.current_call_id && x.unit_id === unit.id && !x.cleared_at);
    if (cu) cu.cleared_at = at;
    narr(unit.current_call_id, `${unit.unit_code} cleared${reason ? ` (${reason})` : ""}`, "SYSTEM", at);
    touch(getCall(unit.current_call_id));
  }
  function setStatus(unit, status, callId, note, at = iso()) {
    if (!REF.unit_statuses.includes(status)) throw new E(400, "Unknown status.");
    let newCall = null;
    if (TIME[status]) {
      const target = callId || unit.current_call_id;
      if (!target) throw new E(400, `${status} requires a call.`);
      const call = getCall(target);
      if (call.status === "CLOSED") throw new E(409, `Call ${call.call_number} is closed.`);
      if (unit.current_call_id && unit.current_call_id !== target) clearFromCall(unit, `reassigned to ${call.call_number}`, at);
      let cu = db.callUnits.find((x) => x.call_id === target && x.unit_id === unit.id && !x.cleared_at);
      if (!cu) {
        const primary = !db.callUnits.some((x) => x.call_id === target && !x.cleared_at);
        cu = { id: nextId("cu"), call_id: target, unit_id: unit.id, unit_code: unit.unit_code, officer_name: unit.officer_name, officer_user_id: unit.officer_user_id,
          is_primary: primary ? 1 : 0, dispatched_at: at, enroute_at: null, onscene_at: null, transport_at: null, at_hospital_at: null, cleared_at: null };
        db.callUnits.push(cu);
        autoPrimary(call, at);
      }
      if (!cu[TIME[status]]) cu[TIME[status]] = at;
      if (call.status === "PENDING") call.status = "ACTIVE";
      narr(target, `${unit.unit_code} ${LABEL[status]}${note ? ": " + note : ""}`, "SYSTEM", at);
      touch(call);
      newCall = target;
      if (status === "DISPATCHED") pendingPages.push([target, unit.discipline]);
    } else if (unit.current_call_id) {
      clearFromCall(unit, note || status.replace(/_/g, " ").toLowerCase(), at);
    }
    db.usl.push({ id: nextId("usl"), unit_id: unit.id, unit_code: unit.unit_code, call_id: newCall || unit.current_call_id, status, at, note: note || null });
    unit.status = status; unit.status_at = at; unit.current_call_id = newCall;
    audit("UNIT_STATUS", "unit", unit.id, { unit: unit.unit_code, to: status });
  }

  // ------------------------------------------------------------------ calls
  const CALL_FIELDS = ["location_address", "location_city", "location_cross", "location_common", "location_notes",
    "caller_name", "caller_phone", "caller_address", "summary", "case_number", "chief_complaint", "destination"];
  let pendingPages = [];
  const flushPages = () => { const p = pendingPages; pendingPages = []; for (const [cid, d] of p) page(cid, d, "AUTO"); };
  function createCall(b, at = iso()) {
    const type = REF.call_types.find((t) => t.code === clean(b.call_type, true));
    if (!type) throw new E(400, "'call_type' is required.");
    const received = b.received_at || at;
    if (new Date(received) > new Date(Date.now() + 600000)) throw new E(400, "'received_at' cannot be in the future.");
    db.counters.call += 1;
    const c = { id: nextId("calls"), call_number: fmtCall(db.counters.call), case_number: null, status: "PENDING",
      received_at: received, call_type: type.code, priority: Number(b.priority) || type.default_priority, source: b.source || "PHONE",
      location_lat: null, location_lon: null, disposition: null, closed_at: null, closed_by: null,
      created_by: sysUser().id, created_at: at, updated_at: at, version: 1 };
    for (const f of CALL_FIELDS) c[f] = clean(b[f]);
    c.discipline = b.discipline || type.discipline;
    c.rms_place_id = null;
    c.patient_count = b.patient_count === "" || b.patient_count == null ? null : Number(b.patient_count);
    db.calls.push(c);
    narr(c.id, `Call created: ${c.call_type} P${c.priority}${received !== at ? ` (back-entered, received ${received})` : ""}`, "SYSTEM", received);
    if (clean(b.narrative)) narr(c.id, clean(b.narrative), "NOTE", received);
    audit("CALL_CREATE", "call", c.id, { call_number: c.call_number });
    if (c.location_address) autoPlace(c);
    for (const uid of b.assign_units || []) setStatus(getUnit(Number(uid)), "DISPATCHED", c.id, null, at);
    flushPages();
    return c;
  }
  // ------------------------------------------------------------------ primary officer / case notes / work queue
  const OFFICER_ROLES = ["officer", "supervisor", "admin", "dispatcher", "records"];  // anyone can be assigned
  const offLabel = (u) => u.full_name + (u.badge ? ` #${u.badge}` : "");
  function setPrimary(c, uid, how, at = iso()) {
    if ((c.primary_officer_id || null) === uid) return;
    const u = uid ? db.users.find((x) => x.id === uid && x.active && OFFICER_ROLES.includes(x.role)) : null;
    if (uid && !u) throw new E(400, "Pick an active user.");
    Object.assign(c, { primary_officer_id: uid, casework_done_at: null, casework_done_by: null });
    narr(c.id, u ? `Assigned to ${offLabel(u)} (${how})` : "Assignment cleared", "SYSTEM", at);
    touch(c);
  }
  function autoPrimary(c, at) {
    if (c.primary_officer_id) return;
    const cu = db.callUnits.filter((x) => x.call_id === c.id && x.officer_user_id && OFFICER_ROLES.includes((db.users.find((u) => u.id === x.officer_user_id) || {}).role))
      .sort((a, b2) => b2.is_primary - a.is_primary || (a.dispatched_at < b2.dispatched_at ? -1 : 1))[0];
    if (cu) setPrimary(c, cu.officer_user_id, "signed on to the primary unit", at);
  }
  function closeCall(c, disp, note, at = iso()) {
    if (!REF.dispositions.some((d) => d.code === disp)) throw new E(400, "'disposition' is required.");
    autoPrimary(c, at);
    for (const u of db.units.filter((x) => x.current_call_id === c.id)) setStatus(u, "AVAILABLE", null, "cleared when call closed", at);
    Object.assign(c, { status: "CLOSED", disposition: disp, closed_at: at, closed_by: sysUser().id });
    if (note) narr(c.id, note, "NOTE", at);
    narr(c.id, `Call closed. Disposition: ${disp}`, "SYSTEM", at);
    touch(c);
  }

  // ------------------------------------------------------------------ records (RMS)
  const AW = { STREET: "ST", AVENUE: "AVE", AV: "AVE", ROAD: "RD", DRIVE: "DR", LANE: "LN", COURT: "CT", PLACE: "PL", SQUARE: "SQ", NORTH: "N", SOUTH: "S", EAST: "E", WEST: "W", APARTMENT: "APT" };
  const akey = (a) => a ? String(a).toUpperCase().replace(/[^A-Z0-9 ]/g, " ").split(/\s+/).filter(Boolean).map((w) => AW[w] || w).join(" ") || null : null;
  const pkey = (p) => p ? String(p).toUpperCase().replace(/[^A-Z0-9]/g, "") || null : null;
  const PFX = { persons: "P", places: "L", vehicles: "V" };
  const RFIELDS = {
    persons: ["last_name", "first_name", "middle_name", "suffix", "dob", "sex", "race", "height", "weight", "hair", "eyes", "address", "city", "state", "zip", "phone", "email", "dl_number", "dl_state", "aliases", "marks", "flag_note", "notes"],
    places: ["name", "address", "city", "state", "zip", "place_type", "contact_name", "contact_phone", "flag_note", "notes"],
    vehicles: ["plate", "plate_state", "vin", "year", "make", "model", "style", "color", "flag_note", "notes"],
  };
  function rdesc(kind, r) {
    if (kind === "persons") return [r.last_name, [r.first_name, r.middle_name].filter(Boolean).join(" ")].filter(Boolean).join(", ") + (r.dob ? ` (DOB ${r.dob})` : "");
    if (kind === "places") return [r.name, [r.address, r.city].filter(Boolean).join(", ")].filter(Boolean).join(" - ");
    return [r.plate || "no plate", r.plate_state, r.year, r.color, r.make, r.model].filter(Boolean).join(" ");
  }
  const rsum = (kind, r) => ({ id: r.id, ref: `${PFX[kind]}-${r.id}`, description: rdesc(kind, r), flags: (r.flags || "").split(",").filter(Boolean), flag_note: r.flag_note || null, active: r.active });
  const rget = (kind, id) => { const r = db.rms[kind].find((x) => x.id === id); if (!r) throw new E(404, "Record not found."); return r; };
  function rput(kind, r, b) {
    for (const f of RFIELDS[kind]) if (f in b) r[f] = clean(b[f], ["state", "dl_state", "plate", "plate_state", "vin", "sex", "dl_number", "place_type"].includes(f));
    if ("flags" in b) r.flags = (b.flags || []).join(",");
    if ("owner_person_id" in b) r.owner_person_id = b.owner_person_id || null;
    if ("active" in b) r.active = b.active ? 1 : 0;
    if (kind === "places") r.address_key = akey(r.address);
    if (kind === "vehicles") r.plate_key = pkey(r.plate);
    r.version = (r.version || 0) + 1;
  }
  function rnew(kind, b) {
    if (kind === "persons" && !clean(b.last_name)) throw new E(400, "'last_name' is required.");
    if (kind === "places" && !clean(b.address)) throw new E(400, "'address' is required.");
    if (kind === "vehicles" && !clean(b.plate) && !clean(b.vin)) throw new E(400, "Enter a plate or a VIN.");
    if (b.dob && !/^\d{4}-\d{2}-\d{2}$/.test(b.dob)) throw new E(400, "Date of birth must be YYYY-MM-DD.");
    if (kind === "places" && db.rms.places.some((p) => p.active && p.address_key === akey(b.address))) throw new E(409, "A place record already exists for this address.");
    const r = { id: nextId("rms_" + kind), flags: "", active: 1, version: 0 };
    rput(kind, r, b); db.rms[kind].push(r); return r;
  }
  const cautionText = (kind, r) => r.flags ? `CAUTION on file for ${{ persons: "person", places: "premises", vehicles: "vehicle" }[kind]} ${rdesc(kind, r)}: ${r.flags.split(",").map((f) => f.replace(/_/g, " ")).join(", ")}${r.flag_note ? " - " + r.flag_note : ""}` : null;
  function autoPlace(c) {
    c.location_key = akey(c.location_address);
    const r = c.location_key && db.rms.places.find((p) => p.active && p.address_key === c.location_key);
    if (!r || c.rms_place_id === r.id) return;
    c.rms_place_id = r.id;
    narr(c.id, `Address matches place record L-${r.id}: ${rdesc("places", r)}`, "SYSTEM");
    const w = cautionText("places", r); if (w) narr(c.id, w, "SYSTEM");
  }
  function callCautions(c) {
    const out = [];
    const add = (kind, r) => { if (r && r.flags && !out.some((x) => x.kind === kind && x.id === r.id)) out.push({ ...rsum(kind, r), kind }); };
    if (c.rms_place_id) add("places", db.rms.places.find((p) => p.id === c.rms_place_id));
    db.persons.filter((p) => p.call_id === c.id && !p.deleted && p.rms_person_id).forEach((p) => add("persons", db.rms.persons.find((r) => r.id === p.rms_person_id)));
    db.vehicles.filter((v) => v.call_id === c.id && !v.deleted && v.rms_vehicle_id).forEach((v) => add("vehicles", db.rms.vehicles.find((r) => r.id === v.rms_vehicle_id)));
    return out;
  }
  // sample records
  rnew("places", { address: "221 Hill St", city: "Demo Town", place_type: "RESIDENCE", contact_name: "Morgan Price (daughter)", contact_phone: "555-0110", flags: ["OXYGEN_IN_USE"], flag_note: "Resident on home oxygen - no open flame" });
  rnew("places", { address: "40 Elm Street", city: "Demo Town", name: "Elm St Apartments", place_type: "RESIDENCE", contact_name: "Building manager", contact_phone: "555-0177", flags: ["DOG"], flag_note: "Large dog in unit 2, usually crated" });
  rnew("places", { address: "100 Main St", city: "Demo Town", name: "Demo Town Elementary School", place_type: "SCHOOL", contact_name: "Principal / keyholder", contact_phone: "555-0150", flags: ["KNOX_BOX"], flag_note: "Knox box at main entrance; FACP in east lobby" });
  rnew("persons", { last_name: "Pike", first_name: "Jordan", dob: "1984-03-09", address: "40 Elm St Apt 1", city: "Demo Town", state: "VT", phone: "555-0142" });
  rnew("persons", { last_name: "Example", first_name: "Riley", dob: "1991-11-20", sex: "M", height: "5'11", weight: "190", hair: "BRO", eyes: "BLU", aliases: "Ry", flags: ["VIOLENT", "PROTECTION_ORDER"], flag_note: "Relief-from-abuse order protects former partner at 40 Elm St Apt 2" });
  rnew("vehicles", { plate: "DMO123", plate_state: "VT", year: "2016", make: "Subaru", model: "Outback", color: "Gray" });

  // ------------------------------------------------------------------ seed realistic sample activity
  (function seed() {
    const old = (min) => new Date(Date.now() - min * 60000);
    const fake = (min, fn) => fn(iso(old(min)));
    const unit = (code) => db.units.find((u) => u.unit_code === code);
    // closed earlier
    fake(300, (t) => { const c = createCall({ call_type: "PARKING", location_address: "40 Elm St", location_city: "Demo Town", caller_name: "Jordan Pike", caller_phone: "555-0142", narrative: "Vehicle blocking driveway since this morning." }, t);
      setStatus(unit("P3"), "DISPATCHED", c.id, null, t); setStatus(unit("P3"), "ONSCENE", c.id, null, iso(old(288)));
      narr(c.id, "Owner located, vehicle moved.", "NOTE", iso(old(280))); closeCall(c, "WARNING", null, iso(old(279))); });
    fake(190, (t) => { const c = createCall({ call_type: "ALARM", location_address: "12 Mill Rd", location_common: "Riverside Hardware", location_city: "Demo Town", source: "ALARM_CO", narrative: "Rear door zone. Keyholder en route." }, t);
      setStatus(unit("P1"), "DISPATCHED", c.id, null, t); setStatus(unit("P1"), "ONSCENE", c.id, null, iso(old(183)));
      narr(c.id, "Building secure, wind-blown door. Keyholder reset alarm.", "NOTE", iso(old(170))); closeCall(c, "UNFOUNDED", null, iso(old(168))); });
    fake(95, (t) => { const c = createCall({ call_type: "DISTURB", location_address: "40 Elm St", location_city: "Demo Town", caller_name: "Jordan Pike", caller_phone: "555-0142", narrative: "Loud music from upstairs unit." }, t);
      setStatus(unit("P2"), "DISPATCHED", c.id, null, t); setStatus(unit("P2"), "ONSCENE", c.id, null, iso(old(88)));
      closeCall(c, "ADVISED", "Tenant advised, music turned down.", iso(old(80))); });
    // open now
    fake(14, (t) => { const c = createCall({ call_type: "MVA", priority: 2, location_address: "Main St & State St", location_city: "Demo Town", source: "911", caller_name: "Casey Moore", caller_phone: "555-0187", narrative: "Two vehicles, no injuries reported, partially blocking the eastbound lane." }, t);
      setStatus(unit("P1"), "DISPATCHED", c.id, null, t); setStatus(unit("P1"), "ENROUTE", c.id, null, iso(old(13))); setStatus(unit("P1"), "ONSCENE", c.id, null, iso(old(8)));
      narr(c.id, "P1: both drivers out and uninjured. Requesting tow for one vehicle.", "NOTE", iso(old(6)));
      db.vehicles.push({ id: nextId("vehicles"), call_id: c.id, role: "INVOLVED", plate: "DMO123", plate_state: "VT", year: "2016", make: "Subaru", model: "Outback", style: "SW", color: "Gray", vin: null, notes: "Front-end damage", created_at: t, updated_at: t, deleted: 0 });
      db.persons.push({ id: nextId("persons"), call_id: c.id, role: "DRIVER", last_name: "Moore", first_name: "Casey", middle_name: null, suffix: null, dob: "1990-05-02", sex: "F", race: null, address: "8 Pine Ln", city: "Demo Town", state: "VT", zip: null, phone: "555-0187", dl_number: null, dl_state: null, height: null, weight: null, notes: null, created_at: t, updated_at: t, deleted: 0 });
      c.case_number = fmtCase(++db.counters.case); narr(c.id, `Case number assigned: ${c.case_number}`, "SYSTEM", iso(old(5))); });
    fake(6, (t) => { const c = createCall({ call_type: "WELFARE", location_address: "221 Hill St", location_city: "Demo Town", caller_name: "Morgan Price", caller_phone: "555-0110", narrative: "Daughter has not heard from 81-year-old mother since yesterday. Lives alone." }, t);
      setStatus(unit("S1"), "DISPATCHED", c.id, null, iso(old(4))); setStatus(unit("S1"), "ENROUTE", c.id, null, iso(old(3))); });
    fake(9, (t) => { const c = createCall({ call_type: "CARDIAC", location_address: "18 Spring St", location_city: "Demo Town", source: "911", caller_name: "Lee Park", caller_phone: "555-0133", patient_count: 1, chief_complaint: "68 y/o male, chest pain, conscious and breathing", narrative: "Wife reports chest pain for 20 minutes, history of heart problems." }, t);
      setStatus(unit("A1"), "DISPATCHED", c.id, null, t); flushPages(); setStatus(unit("A1"), "ENROUTE", c.id, null, iso(old(8))); setStatus(unit("A1"), "ONSCENE", c.id, null, iso(old(3))); });
    fake(4, (t) => { const c = createCall({ call_type: "FIREALARM", location_address: "100 Main St", location_common: "Demo Town Elementary School", location_city: "Demo Town", source: "ALARM_CO", narrative: "General fire alarm, zone 3 east wing. Alarm company calling keyholder." }, t);
      setStatus(unit("E1"), "DISPATCHED", c.id, null, t); setStatus(unit("L1"), "DISPATCHED", c.id, null, t); flushPages(); setStatus(unit("E1"), "ENROUTE", c.id, null, iso(old(3))); });
    fake(2, (t) => { createCall({ call_type: "SUSP", location_address: "Lot behind 5 Depot Sq", location_city: "Demo Town", caller_name: "Anonymous", narrative: "Person checking car door handles in the lot. Male, dark jacket, backpack." }, t); });
    db.audit.length = 0; // start the demo's audit log clean
    pendingPages = [];
  })();

  // ------------------------------------------------------------------ routing
  const routes = [];
  const R = (m, re, fn, open = false) => routes.push([m, new RegExp("^" + re + "$"), fn, open]);

  R("POST", "/api/login", (b) => {
    const u = db.users.find((x) => x.username.toLowerCase() === String(b.username || "").toLowerCase() && x.active);
    if (!u || b.password !== PASSWORD) { audit("LOGIN_FAIL", "user", u ? u.id : null, { username: b.username }); throw new E(401, "Invalid username or password. (Demo password is: demo)"); }
    if (u.totp_enabled && !b.totp) return { mfa_required: true };
    if (u.totp_enabled && !/^\d{6}$/.test(b.totp)) throw new E(401, "Invalid authentication code. (Demo: any 6 digits work)");
    session = u; audit("LOGIN", "user", u.id); return { ok: true };
  }, true);
  R("POST", "/api/logout", () => { audit("LOGOUT", "user", session.id); session = null; return { ok: true }; });
  R("GET", "/api/me", () => ({
    user: { ...session }, csrf: "demo", permissions: PERMS[session.role], must_change_pw: false, mfa_setup_required: false,
    agency: { name: "Demo Police Department", ori: "" }, idle_minutes: 30, password_min_length: 12, version: "demo",
    previous_logon: { at: session.last_login_at, ip: "10.0.0.21", failed_since: 0 },
  }));
  R("POST", "/api/me/password", () => { throw new E(400, "Password changes are turned off in the demo."); });
  R("POST", "/api/me/mfa/begin", () => ({ secret: "DEMODEMODEMODEMODEMODEMODEMODEMO", uri: "otpauth://totp/demo" }));
  R("POST", "/api/me/mfa/confirm", () => { session.totp_enabled = 1; return { ok: true }; });
  R("GET", "/api/reference", () => REF);
  R("GET", "/api/board", (b, q) => {
    need("view");
    if (q.since && Number(q.since) === db.seq) return { seq: db.seq, changed: false };
    const order = { PENDING: 0, ACTIVE: 1 };
    const calls = db.calls.filter((c) => c.status !== "CLOSED")
      .map((c) => ({ ...c, caution: callCautions(c).length ? 1 : 0, units: db.callUnits.filter((x) => x.call_id === c.id && !x.cleared_at).map((x) => x.unit_code).join(" ") || null }))
      .sort((a, b2) => order[a.status] - order[b2.status] || a.priority - b2.priority || (a.received_at < b2.received_at ? 1 : -1));
    const units = db.units.filter((u) => u.active).map((u) => {
      const c = u.current_call_id ? getCall(u.current_call_id) : null;
      return { ...u, current_call_number: c && c.call_number, current_call_type: c && c.call_type, current_call_address: c && c.location_address };
    }).sort((a, b2) => (a.status === "OFF_DUTY") - (b2.status === "OFF_DUTY") || a.unit_code.localeCompare(b2.unit_code));
    const my_queue = db.calls.filter((c) => c.status === "CLOSED" && c.primary_officer_id === session.id && !c.casework_done_at).length;
    return { seq: db.seq, changed: true, calls, units, my_queue };
  });
  R("GET", "/api/calls/search", (b, q) => {
    need("view");
    const has = (v, s) => v && String(v).toLowerCase().includes(s.toLowerCase());
    let rows = db.calls.filter((c) => {
      if (q.q && !(has(c.call_number, q.q) || has(c.case_number, q.q) || has(c.location_address, q.q) || has(c.caller_name, q.q) ||
        db.narrative.some((n) => n.call_id === c.id && has(n.text, q.q)))) return false;
      if (q.address && !(has(c.location_address, q.address) || has(c.location_common, q.address))) return false;
      if (q.name && !(has(c.caller_name, q.name) || db.persons.some((p) => p.call_id === c.id && !p.deleted && (has(p.last_name, q.name) || has(p.first_name, q.name))))) return false;
      if (q.plate && !db.vehicles.some((v) => v.call_id === c.id && !v.deleted && has((v.plate || "").replace(/[\s-]/g, ""), q.plate.replace(/[\s-]/g, "")))) return false;
      if (q.unit && !db.callUnits.some((x) => x.call_id === c.id && x.unit_code === q.unit.toUpperCase())) return false;
      if (q.call_type && c.call_type !== q.call_type) return false;
      if (q.status && c.status !== q.status) return false;
      if (q.discipline && (c.discipline || "POLICE") !== q.discipline) return false;
      if (q.from && c.received_at < new Date(q.from).toISOString()) return false;
      if (q.to && c.received_at > new Date(q.to).toISOString()) return false;
      return true;
    });
    const limit = Math.min(Number(q.limit) || 200, 1000);
    const offset = Number(q.offset) || 0;
    rows = rows.sort((a, b2) => (a.received_at < b2.received_at ? 1 : -1));
    const more = rows.length > offset + limit;
    rows = rows.slice(offset, offset + limit).map((c) => ({ ...c,
      primary_officer: c.primary_officer_id ? db.users.find((u) => u.id === c.primary_officer_id).full_name : null,
      units: [...new Set(db.callUnits.filter((x) => x.call_id === c.id).map((x) => x.unit_code))].join(",") || null }));
    audit("SEARCH", "call", null, { ...q, results: rows.length });
    return { results: rows, limit, offset, more };
  });
  R("POST", "/api/calls", (b) => { need("call.create"); const c = createCall(b); bump(); return { id: c.id, call_number: c.call_number }; });
  R("GET", "/api/calls/(\\d+)", (b, q, id) => {
    need("view");
    const c = getCall(id);
    audit("CALL_VIEW", "call", id);
    return {
      call: { ...c },
      narrative: db.narrative.filter((n) => n.call_id === id).sort((a, b2) => (a.at < b2.at ? -1 : a.at > b2.at ? 1 : a.id - b2.id)),
      units: db.callUnits.filter((x) => x.call_id === id),
      persons: db.persons.filter((p) => p.call_id === id && !p.deleted).map((p) => {
        if (p.rms_person_id) return { ...p, record: rsum("persons", rget("persons", p.rms_person_id)) };
        const sug = p.last_name ? db.rms.persons.filter((r) => r.active && r.last_name.toLowerCase() === p.last_name.toLowerCase() && (!p.dob || !r.dob || r.dob === p.dob)) : [];
        return { ...p, suggest: sug.slice(0, 3).map((r) => rsum("persons", r)) };
      }),
      vehicles: db.vehicles.filter((v) => v.call_id === id && !v.deleted).map((v) => {
        if (v.rms_vehicle_id) return { ...v, record: rsum("vehicles", rget("vehicles", v.rms_vehicle_id)) };
        const k = pkey(v.plate);
        return { ...v, suggest: db.rms.vehicles.filter((r) => r.active && ((k && r.plate_key === k) || (v.vin && r.vin === v.vin))).slice(0, 3).map((r) => rsum("vehicles", r)) };
      }),
      place: c.rms_place_id ? (() => { const r = rget("places", c.rms_place_id); return { ...rsum("places", r), contact: [r.contact_name, r.contact_phone].filter(Boolean).join(" "), notes: r.notes }; })() : null,
      cautions: callCautions(c),
      reports: db.rpt.reports.filter((r) => r.call_id === id).map(({ id: rid, report_number, title, status }) => ({ id: rid, report_number, title, status })),
      arrests: db.rpt.arrests.filter((a) => a.call_id === id).map((a) => { const p = rget("persons", a.rms_person_id); return { id: a.id, arrest_number: a.arrest_number, last_name: p.last_name, first_name: p.first_name }; }),
      alerts: db.alerts.filter((a) => a.call_id === id),
      primary_officer: c.primary_officer_id ? (() => { const u = db.users.find((x) => x.id === c.primary_officer_id); return { id: u.id, name: offLabel(u) }; })() : null,
      case_notes: db.caseNotes.filter((n) => n.call_id === id).map((n) => { const u = db.users.find((x) => x.id === n.user_id); return { ...n, versions: [...n.versions], full_name: u.full_name, badge: u.badge }; }),
      casework_done_name: c.casework_done_by ? db.users.find((x) => x.id === c.casework_done_by).full_name : null,
      prior_at_address: c.location_address ? db.calls.filter((x) => x.id !== id && (x.location_address || "").toLowerCase() === c.location_address.toLowerCase())
        .map(({ id: pid, call_number, received_at, call_type, disposition }) => ({ id: pid, call_number, received_at, call_type, disposition })) : [],
    };
  });
  R("PUT", "/api/calls/(\\d+)", (b, q, id) => {
    need("call.edit");
    const c = getCall(id);
    if (c.status === "CLOSED" && !can("call.reopen")) throw new E(409, "Call is closed. A supervisor must make changes.");
    if (b.version != null && Number(b.version) !== c.version) throw new E(409, "This call was changed by someone else. Reload and try again.");
    const changes = [];
    if ("patient_count" in b) c.patient_count = b.patient_count === "" || b.patient_count == null ? null : Number(b.patient_count);
    if (b.discipline && b.discipline !== c.discipline) { changes.push(`discipline: ${c.discipline} → ${b.discipline}`); c.discipline = b.discipline; }
    for (const f of [...CALL_FIELDS, "call_type", "priority", "source"]) {
      if (!(f in b)) continue;
      const v = f === "priority" ? Number(b[f]) : clean(b[f], f === "call_type");
      if (v !== c[f] && !(v === null && !c[f])) { if (["call_type", "priority", "location_address"].includes(f)) changes.push(`${f.replace("location_", "")}: ${c[f] || "—"} → ${v || "—"}`); c[f] = v; }
    }
    if ("location_address" in b && akey(b.location_address) !== c.location_key) { c.rms_place_id = null; autoPlace(c); }
    if (b.received_at && b.received_at !== c.received_at) { changes.push(`received_at: ${c.received_at} → ${b.received_at}`); c.received_at = b.received_at; }
    if (changes.length) narr(id, "Changed " + changes.join("; "), "SYSTEM");
    touch(c); bump(); audit("CALL_UPDATE", "call", id);
    return { ok: true, version: c.version };
  });
  R("POST", "/api/calls/(\\d+)/narrative", (b, q, id) => {
    need("narrative"); const c = getCall(id); const t = clean(b.text);
    if (!t) throw new E(400, "'text' is required.");
    narr(id, t); touch(c); bump(); audit("NARRATIVE_ADD", "call", id); return { ok: true };
  });
  R("POST", "/api/calls/(\\d+)/case-number", (b, q, id) => {
    need("narrative"); const c = getCall(id);
    if (c.case_number) throw new E(409, `Call already has case number ${c.case_number}.`);
    c.case_number = fmtCase(++db.counters.case); narr(id, `Case number assigned: ${c.case_number}`, "SYSTEM"); touch(c); bump();
    audit("CASE_NUMBER", "call", id); return { case_number: c.case_number };
  });
  R("POST", "/api/calls/(\\d+)/close", (b, q, id) => {
    need("call.close"); const c = getCall(id);
    if (c.status === "CLOSED") throw new E(409, "Call is already closed.");
    closeCall(c, clean(b.disposition, true), clean(b.note)); bump(); audit("CALL_CLOSE", "call", id); return { ok: true };
  });
  R("GET", "/api/officers", () => { need("view"); return { officers: db.users.filter((u) => u.active && OFFICER_ROLES.includes(u.role))
    .map((u) => ({ id: u.id, name: offLabel(u), role: u.role }))
    .sort((a, b2) => (["officer", "supervisor"].includes(b2.role) - ["officer", "supervisor"].includes(a.role)) || a.name.localeCompare(b2.name)) }; });
  R("POST", "/api/calls/(\\d+)/primary-officer", (b, q, id) => {
    const c = getCall(id); const uid = b.user_id == null ? null : Number(b.user_id);
    const closed = c.status === "CLOSED";
    if (can("report.approve")) setPrimary(c, uid, uid === session.id ? "assigned to self" : "set by " + session.username);
    else if (uid === session.id) {
      if (closed && c.primary_officer_id) throw new E(409, "This closed call is already assigned. Ask a supervisor to reassign it.");
      setPrimary(c, uid, "assigned to self");
    } else if (can("call.edit")) {
      if (closed) throw new E(409, "The call is closed. A supervisor must change who it's assigned to.");
      setPrimary(c, uid, "set by " + session.username);
    } else throw new E(403, "You can only assign a call to yourself.");
    bump(); audit("PRIMARY_OFFICER", "call", id); return { ok: true };
  });
  R("POST", "/api/calls/(\\d+)/case-notes", (b, q, id) => {
    need("view"); const c = getCall(id); const text = clean(b.text);
    if (!text) throw new E(400, "'text' is required.");
    db.caseNotes.push({ id: nextId("cn"), call_id: id, user_id: session.id, at: iso(), text, edited_at: null, versions: [] }); touch(c);
    if (!c.primary_officer_id) setPrimary(c, session.id, "wrote a field note");
    bump();
    audit("CASE_NOTE_ADD", "call", id); return { ok: true };
  });
  R("PUT", "/api/case-notes/(\\d+)", (b, q, id) => {
    need("view"); const n = db.caseNotes.find((x) => x.id === id); const text = clean(b.text);
    if (!n) throw new E(404, "Case note not found.");
    if (n.user_id !== session.id) throw new E(403, "You can only edit your own case notes.");
    if (!text) throw new E(400, "'text' is required.");
    if (text !== n.text) {
      const now = iso();
      n.versions.push({ text: n.text, written_at: n.edited_at || n.at, replaced_at: now });
      Object.assign(n, { text, edited_at: now }); touch(getCall(n.call_id)); bump();
      audit("CASE_NOTE_EDIT", "call", n.call_id, { note_id: id });
    }
    return { ok: true };
  });
  R("POST", "/api/calls/(\\d+)/casework", (b, q, id) => {
    const c = getCall(id); const done = !!b.done;
    if (c.primary_officer_id !== session.id && !can("report.approve")) throw new E(403, "Only the primary officer or a supervisor can do that.");
    if (done && c.status !== "CLOSED") throw new E(409, "The call is still open. Case notes can be completed once it's closed.");
    if (done && !db.caseNotes.some((n) => n.call_id === id)) throw new E(400, "Write at least one case note first.");
    Object.assign(c, { casework_done_at: done ? iso() : null, casework_done_by: done ? session.id : null });
    narr(id, done ? "Case notes marked complete" : "Case notes reopened", "SYSTEM"); touch(c); bump();
    audit(done ? "CASEWORK_DONE" : "CASEWORK_REOPEN", "call", id); return { ok: true };
  });
  R("GET", "/api/workqueue", (b, q) => {
    need("view"); const who = q.officer || String(session.id);
    if (who !== String(session.id) && !can("report.approve")) throw new E(403, "You can see only your own work queue.");
    const done = q.show === "done";
    const items = db.calls.filter((c) => c.status === "CLOSED" && c.primary_officer_id && (who === "all" || c.primary_officer_id === Number(who)) && !!c.casework_done_at === done)
      .map((c) => { const notes = db.caseNotes.filter((n) => n.call_id === c.id); const u = db.users.find((x) => x.id === c.primary_officer_id);
        return { ...c, officer_name: u.full_name, notes: notes.length, last_note_at: notes.length ? notes[notes.length - 1].at : null }; })
      .sort((a, b2) => done ? (a.casework_done_at < b2.casework_done_at ? 1 : -1) : (a.closed_at < b2.closed_at ? -1 : 1));
    return { items };
  });
  R("POST", "/api/calls/(\\d+)/reopen", (b, q, id) => {
    need("call.reopen"); const c = getCall(id);
    if (!clean(b.reason)) throw new E(400, "'reason' is required.");
    narr(id, `Call reopened (was ${c.disposition}): ${b.reason}`, "SYSTEM");
    Object.assign(c, { status: "ACTIVE", closed_at: null, closed_by: null }); touch(c); bump(); audit("CALL_REOPEN", "call", id); return { ok: true };
  });
  const ENT = { persons: ["persons", "Person"], vehicles: ["vehicles", "Vehicle"] };
  for (const kind of ["persons", "vehicles"]) {
    R("POST", `/api/calls/(\\d+)/${kind}`, (b, q, id) => {
      need("entity.edit"); const c = getCall(id);
      if (!clean(b.role)) throw new E(400, "'role' is required.");
      if (b.dob && !/^\d{4}-\d{2}-\d{2}$/.test(b.dob)) throw new E(400, "Date of birth must be YYYY-MM-DD.");
      const rec = { id: nextId(kind), call_id: id, created_at: iso(), updated_at: iso(), deleted: 0 };
      for (const [k, v] of Object.entries(b)) rec[k] = clean(v, ["plate", "plate_state", "state", "dl_state", "vin", "role"].includes(k));
      db[kind].push(rec);
      const desc = kind === "persons" ? [rec.last_name, rec.first_name].filter(Boolean).join(", ") : [rec.plate || "no plate", rec.plate_state, rec.color, rec.make, rec.model].filter(Boolean).join(" ");
      narr(id, `${ENT[kind][1]} added (${rec.role}): ${desc}`, "SYSTEM"); touch(c); bump(); audit(`${ENT[kind][1].toUpperCase()}_ADD`, kind, rec.id);
      return { id: rec.id };
    });
    const upd = (b, q, id, method) => {
      need("entity.edit");
      const rec = db[kind].find((x) => x.id === id && !x.deleted); if (!rec) throw new E(404, "Not found.");
      if (method === "DELETE") { rec.deleted = 1; narr(rec.call_id, `${ENT[kind][1]} record #${id} removed`, "SYSTEM"); }
      else for (const [k, v] of Object.entries(b)) rec[k] = clean(v, ["plate", "plate_state", "state", "dl_state", "vin", "role"].includes(k));
      touch(getCall(rec.call_id)); bump(); audit(`${ENT[kind][1].toUpperCase()}_${method === "DELETE" ? "DELETE" : "UPDATE"}`, kind, id); return { ok: true };
    };
    R("PUT", `/api/${kind}/(\\d+)`, (b, q, id) => upd(b, q, id, "PUT"));
    R("DELETE", `/api/${kind}/(\\d+)`, (b, q, id) => upd(b, q, id, "DELETE"));
  }
  R("PUT", "/api/call-units/(\\d+)", (b, q, id) => {
    need("time.edit"); const cu = db.callUnits.find((x) => x.id === id); if (!cu) throw new E(404, "Not found.");
    const ch = [];
    for (const f of ["dispatched_at", "enroute_at", "onscene_at", "transport_at", "cleared_at"]) {
      if (!(f in b)) continue;
      if (f === "cleared_at" && !b[f] && cu.cleared_at) throw new E(400, "Cannot un-clear a unit; dispatch it again instead.");
      if ((b[f] || null) !== cu[f]) { ch.push(`${f.replace("_at", "")} ${cu[f] || "—"} → ${b[f] || "—"}`); cu[f] = b[f] || null; }
    }
    if (ch.length) narr(cu.call_id, `${cu.unit_code} times corrected: ${ch.join("; ")}`, "SYSTEM");
    touch(getCall(cu.call_id)); bump(); return { ok: true };
  });
  R("POST", "/api/units/(\\d+)/status", (b, q, id) => {
    const u = getUnit(id);
    if (!can("unit.status.any")) {
      if (!(can("unit.status.own") && u.officer_user_id === session.id)) throw new E(403, "You can only change the status of the unit you are signed on to.");
      if (b.call_id && b.status === "DISPATCHED") throw new E(403, "Officers cannot dispatch; use ENROUTE or ONSCENE to attach to a call.");
    }
    setStatus(u, String(b.status || "").toUpperCase(), b.call_id ? Number(b.call_id) : null, clean(b.note)); flushPages(); bump(); return { ok: true };
  });
  R("POST", "/api/units/(\\d+)/signon", (b, q, id) => {
    const u = getUnit(id);
    if (can("unit.crew") && "officer_name" in b) { u.officer_name = clean(b.officer_name); u.officer_user_id = null; }
    else {
      for (const p of db.units) if (p.officer_user_id === session.id && p.id !== id) { p.officer_user_id = null; p.officer_name = null; }
      u.officer_user_id = session.id; u.officer_name = session.full_name + (session.badge ? ` #${session.badge}` : "");
    }
    if (u.officer_name && u.status === "OFF_DUTY") setStatus(u, "AVAILABLE", null, "on duty");
    bump(); return { ok: true };
  });
  R("POST", "/api/units/(\\d+)/signoff", (b, q, id) => {
    const u = getUnit(id);
    if (!can("unit.crew") && u.officer_user_id !== session.id) throw new E(403, "Not permitted.");
    if (u.status !== "OFF_DUTY") setStatus(u, "OFF_DUTY", null, "off duty");
    u.officer_name = null; u.officer_user_id = null; bump(); return { ok: true };
  });
  R("GET", "/api/units/(\\d+)/history", (b, q, id) => ({
    history: db.usl.filter((x) => x.unit_id === id).slice().reverse().map((x) => ({ ...x, call_number: x.call_id ? getCall(x.call_id).call_number : null })),
  }));
  R("GET", "/api/admin/users", () => { need("admin"); return { users: db.users.map((u) => ({ ...u })) }; });
  R("POST", "/api/admin/users", (b) => {
    need("admin");
    if (!clean(b.username) || !clean(b.full_name)) throw new E(400, "Username and full name are required.");
    if (db.users.some((u) => u.username.toLowerCase() === b.username.toLowerCase())) throw new E(409, "Username already exists.");
    db.users.push({ id: nextId("users"), username: b.username, full_name: b.full_name, role: b.role, badge: clean(b.badge), active: 1,
      totp_enabled: 0, must_change_pw: 1, locked: false, last_login_at: null, created_at: iso() });
    return { ok: true };
  });
  R("PUT", "/api/admin/users/(\\d+)", (b, q, id) => {
    need("admin"); const u = db.users.find((x) => x.id === id);
    if (b.action === "update") {
      if (id === session.id && (b.active === false || (b.role && b.role !== "admin"))) throw new E(400, "You cannot deactivate or demote your own account.");
      if ("role" in b) u.role = b.role; if ("active" in b) u.active = b.active ? 1 : 0;
    } else if (b.action === "reset_mfa") u.totp_enabled = 0;
    else if (b.action === "reset_password") u.must_change_pw = 1;
    else if (b.action === "unlock") u.locked = false;
    audit("USER_" + String(b.action).toUpperCase(), "user", id); return { ok: true };
  });
  R("GET", "/api/admin/units", () => { need("unit.manage"); return { units: db.units.map((u) => ({ ...u })) }; });
  R("POST", "/api/admin/units", (b) => {
    need("unit.manage"); const code = clean(b.unit_code, true);
    if (!code) throw new E(400, "'unit_code' is required.");
    if (db.units.some((u) => u.unit_code === code)) throw new E(409, "Unit code already exists.");
    mkUnit(code, b.unit_type || "PATROL", null, "OFF_DUTY"); db.units[db.units.length - 1].description = clean(b.description); bump(); return { ok: true };
  });
  R("PUT", "/api/admin/units/(\\d+)", (b, q, id) => {
    need("unit.manage"); const u = getUnit(id);
    if (b.active === false && u.current_call_id) throw new E(409, "Clear the unit from its call before deactivating it.");
    if ("active" in b) u.active = b.active ? 1 : 0; bump(); return { ok: true };
  });
  for (const [path, key] of [["call-types", "call_types"], ["dispositions", "dispositions"]]) {
    R("GET", `/api/admin/${path}`, () => { need("admin"); return { items: REF[key] }; });
    R("POST", `/api/admin/${path}`, (b) => {
      need("admin"); const code = clean(b.code, true);
      if (!code || !clean(b.description)) throw new E(400, "Code and description are required.");
      const ex = REF[key].find((x) => x.code === code);
      const rec = { code, description: b.description, active: b.active === false ? 0 : 1, ...(key === "call_types" ? { default_priority: Number(b.default_priority) || 3 } : {}) };
      if (ex) Object.assign(ex, rec); else REF[key].push({ id: REF[key].length + 1, ...rec });
      return { ok: true };
    });
  }
  R("GET", "/api/audit", (b, q) => {
    need("audit");
    let rows = db.audit.slice().reverse();
    for (const k of ["action", "entity", "entity_id"]) if (q[k]) rows = rows.filter((r) => r[k] === q[k]);
    if (q.username) rows = rows.filter((r) => (r.username || "").toLowerCase() === q.username.toLowerCase());
    return { entries: rows.slice(0, Number(q.limit) || 200), chain_ok: true, chain_rows: db.audit.length, chain_first_bad_id: null };
  });
  R("POST", "/api/calls/(\\d+)/alert", (b, q, id) => {
    need("alert.send"); getCall(id);
    if (!REF.active911.disciplines.includes(b.discipline)) throw new E(400, "'discipline' must be one of: FIRE, EMS.");
    page(id, b.discipline, "MANUAL", clean(b.note)); touch(getCall(id)); bump(); return { ok: true };
  });
  R("GET", "/api/alerts/status", () => ({ enabled: true, disciplines: REF.active911.disciplines, sent: db.alerts.length, pending: 0, failed: 0,
    last_sent: db.alerts.length ? db.alerts[db.alerts.length - 1].sent_at : null, last_error: null }));
  for (const kind of ["persons", "places", "vehicles"]) {
    R("GET", `/api/rms/${kind}`, (b, q) => {
      need("rms.view");
      const toks = (q.q || "").toLowerCase().split(/[\s,]+/).filter(Boolean);
      const hay = (r) => [rdesc(kind, r), r.aliases, r.dl_number, r.phone, r.vin, r.contact_name, r.address_key, r.plate_key].filter(Boolean).join(" ").toLowerCase();
      const rows = db.rms[kind].filter((r) => (q.include_inactive === "1" || r.active) && (q.flagged !== "1" || r.flags)
        && toks.every((t) => hay(r).includes(t) || (kind === "places" && (r.address_key || "").includes((akey(t) || "").toLowerCase().toUpperCase())) || (kind === "vehicles" && (r.plate_key || "").includes(pkey(t) || "~"))));
      audit("RMS_SEARCH", "rms_" + kind, null, { q: q.q, results: rows.length });
      return { results: rows.slice(0, 100).map((r) => rsum(kind, r)) };
    });
    R("POST", `/api/rms/${kind}`, (b) => { need("rms.edit"); const r = rnew(kind, b); audit("RMS_CREATE", "rms_" + kind, r.id); bump(); return { id: r.id, ref: `${PFX[kind]}-${r.id}` }; });
    R("GET", `/api/rms/${kind}/(\\d+)`, (b, q, id) => {
      need("rms.view");
      const r = rget(kind, id);
      const callOf = (cid, role) => { const c = getCall(cid); return { id: c.id, call_number: c.call_number, received_at: c.received_at, call_type: c.call_type, discipline: c.discipline, disposition: c.disposition, status: c.status, location_address: c.location_address, role }; };
      let history;
      if (kind === "persons") history = db.persons.filter((p) => p.rms_person_id === id && !p.deleted).map((p) => callOf(p.call_id, p.role));
      else if (kind === "vehicles") history = db.vehicles.filter((v) => v.rms_vehicle_id === id && !v.deleted).map((v) => callOf(v.call_id, v.role));
      else history = db.calls.filter((c) => c.rms_place_id === id || c.location_key === r.address_key).map((c) => callOf(c.id, null));
      history.sort((a, b2) => (a.received_at < b2.received_at ? 1 : -1));
      audit("RMS_VIEW", "rms_" + kind, id);
      return { record: { ...r }, ref: `${PFX[kind]}-${id}`, description: rdesc(kind, r), history,
        vehicles: kind === "persons" ? db.rms.vehicles.filter((v) => v.owner_person_id === id).map((v) => rsum("vehicles", v)) : undefined,
        owner: kind === "vehicles" && r.owner_person_id ? rsum("persons", rget("persons", r.owner_person_id)) : undefined,
        reports: kind === "persons" ? db.rpt.persons.filter((x) => x.rms_person_id === id).map((x) => { const rp = db.rpt.reports.find((y) => y.id === x.report_id); return { id: rp.id, report_number: rp.report_number, title: rp.title, status: rp.status, role: x.role }; })
          : kind === "places" ? db.rpt.reports.filter((rp) => rp.rms_place_id === id).map((rp) => ({ id: rp.id, report_number: rp.report_number, title: rp.title, status: rp.status })) : [],
        arrests: kind === "persons" ? db.rpt.arrests.filter((a) => a.rms_person_id === id).map((a) => ({ id: a.id, arrest_number: a.arrest_number, arrested_at: a.arrested_at, charges: db.rpt.charges.filter((c) => c.arrest_id === a.id).map((c) => c.description).join("; ") })) : [],
        property: kind === "persons" ? db.rpt.property.filter((p) => p.owner_person_id === id) : [] };
    });
    R("PUT", `/api/rms/${kind}/(\\d+)`, (b, q, id) => {
      need("rms.edit");
      const r = rget(kind, id);
      if (b.version != null && Number(b.version) !== r.version) throw new E(409, "This record was changed by someone else. Reload and try again.");
      if (b.owner_person_id) rget("persons", Number(b.owner_person_id));
      rput(kind, r, b); audit("RMS_UPDATE", "rms_" + kind, id); bump(); return { ok: true, version: r.version };
    });
  }
  const linkEntity = (kind, list, col) => (b, q, id) => {
    need("rms.edit");
    const e = list().find((x) => x.id === id && !x.deleted); if (!e) throw new E(404, "Not found.");
    const one = kind === "persons" ? "Person" : "Vehicle";
    if (b.unlink) { e[col] = null; narr(e.call_id, `${one} record link removed`, "SYSTEM"); }
    else {
      const r = b.create ? rnew(kind, Object.fromEntries(RFIELDS[kind].filter((f) => e[f]).map((f) => [f, e[f]]))) : rget(kind, Number(b.rms_id));
      e[col] = r.id;
      narr(e.call_id, `${one} linked to record ${PFX[kind]}-${r.id}: ${rdesc(kind, r)}`, "SYSTEM");
      const w = cautionText(kind, r); if (w) narr(e.call_id, w, "SYSTEM");
    }
    touch(getCall(e.call_id)); bump(); return { ok: true };
  };
  R("POST", "/api/persons/(\\d+)/link", linkEntity("persons", () => db.persons, "rms_person_id"));
  R("POST", "/api/vehicles/(\\d+)/link", linkEntity("vehicles", () => db.vehicles, "rms_vehicle_id"));
  R("POST", "/api/calls/(\\d+)/place-link", (b, q, id) => {
    need("rms.edit");
    const c = getCall(id);
    if (b.unlink) { c.rms_place_id = null; narr(id, "Place record link removed", "SYSTEM"); }
    else {
      const r = b.create ? (db.rms.places.find((p) => p.active && p.address_key === akey(c.location_address)) || rnew("places", { address: c.location_address, city: c.location_city, name: c.location_common }))
        : rget("places", Number(b.rms_id));
      c.rms_place_id = r.id;
      narr(id, `Location linked to place record L-${r.id}: ${rdesc("places", r)}`, "SYSTEM");
      const w = cautionText("places", r); if (w) narr(id, w, "SYSTEM");
    }
    touch(c); bump(); return { ok: true };
  });
  // ------------------------------------------------------------------ reports, arrests, property
  const RULES = (window.CAD_DEMO_REF || {}).rules || { weapon_required: [], injury_required: [], property_required: [] };
  const OFF = Object.fromEntries((REF.nibrs_offenses || []).map((o) => [o.code, o]));
  const T = db.rpt;
  const fmtArrest = (n) => `${yy}DPD-A${String(n).padStart(4, "0")}`;
  const fmtItem = (n) => `${yy}DPD-E${String(n).padStart(4, "0")}`;
  const getRep = (id) => { const r = T.reports.find((x) => x.id === id); if (!r) throw new E(404, "Report not found."); return r; };
  const userName = (uid) => { const u = db.users.find((x) => x.id === uid); return u ? u.full_name + (u.badge ? ` #${u.badge}` : "") : null; };
  const ageOn = (dob, when) => { if (!dob) return null; const b = new Date(dob), w = new Date(when || Date.now()); let a = w.getFullYear() - b.getFullYear(); if (w.getMonth() < b.getMonth() || (w.getMonth() === b.getMonth() && w.getDate() < b.getDate())) a--; return a; };
  const editable = (r) => ["DRAFT", "RETURNED"].includes(r.status) && can("report.write") && r.author_id === session.id;
  const mustEdit = (r) => { need("report.write"); if (!["DRAFT", "RETURNED"].includes(r.status)) throw new E(409, "This report has been submitted and is locked. Add a supplement, or ask a supervisor to return it for changes."); if (!editable(r)) throw new E(403, "Only the person who started this report can change it."); };
  const vstr = (b, k) => (b[k] === undefined || b[k] === null || String(b[k]).trim() === "" ? null : String(b[k]).trim());
  function validate(r) {
    const offs = T.offenses.filter((o) => o.report_id === r.id && (OFF[o.offense_code] || {}).group === "A");
    const ppl = T.persons.filter((x) => x.report_id === r.id);
    const prop = T.property.filter((p) => p.report_id === r.id);
    const out = [];
    if (r.clearance === "EXCEPTIONAL" && !r.exceptional_code) out.push("Exceptional clearance needs a reason.");
    if (!offs.length) return out;
    if (!r.occurred_from) out.push("Enter when the incident occurred (occurred from).");
    for (const o of offs) {
      const name = `${o.offense_code} ${OFF[o.offense_code].description}`;
      if (!o.location_type) out.push(`${name}: choose a location type.`);
      if (RULES.weapon_required.includes(o.offense_code) && !o.weapons) out.push(`${name}: enter the weapon/force used (use 99 None or 95 Unknown if that applies).`);
      if (RULES.property_required.includes(o.offense_code) && !prop.length) out.push(`${name}: add the property involved (stolen, damaged, seized, etc.).`);
    }
    const victims = ppl.filter((x) => x.role === "VICTIM"), offenders = ppl.filter((x) => ["SUSPECT", "OFFENDER", "ARRESTEE"].includes(x.role));
    if (!victims.length) out.push("Add at least one victim (for crimes against society, add a Society/Public victim).");
    if (!offenders.length && !r.offender_unknown) out.push("Add at least one suspect/offender, or tick 'offender unknown'.");
    const againstPerson = offs.some((o) => OFF[o.offense_code].against === "PERSON");
    const injuryNeeded = offs.some((o) => RULES.injury_required.includes(o.offense_code));
    for (const v of victims) {
      const lbl = v.victim_name || `victim #${v.id}`;
      if (!v.victim_type) { out.push(`${lbl}: choose a victim type.`); continue; }
      if (["I", "L"].includes(v.victim_type)) {
        if (!v.rms_person_id) out.push(`${lbl}: an individual victim must be linked to a person record.`);
        if (injuryNeeded && !v.injury) out.push(`${lbl}: enter the injury (N = None if none).`);
        if (againstPerson && !v.relationship) out.push(`${lbl}: enter the victim's relationship to the offender (RU if unknown).`);
      }
    }
    for (const p of prop) {
      if (!p.loss_type) out.push(`Property ${p.item_number}: choose a loss type (stolen, damaged, recovered, seized...).`);
      if (!p.category) out.push(`Property ${p.item_number}: choose a property category.`);
    }
    return out;
  }
  const personFrom = (b) => {
    if (b.rms_person_id) return rget("persons", Number(b.rms_person_id)).id;
    if (b.person) return rnew("persons", b.person).id;
    return null;
  };
  function newReport(b, user) {
    const call = b.call_id ? getCall(Number(b.call_id)) : null;
    let number = call && call.case_number && !T.reports.some((x) => x.report_number === call.case_number) ? call.case_number : null;
    if (!number) { number = fmtCase(++db.counters.case); if (call && !call.case_number) { call.case_number = number; narr(call.id, `Case number assigned: ${number}`, "SYSTEM"); } }
    const r = { id: nextId("rpt"), report_number: number, call_id: call ? call.id : null, report_type: b.report_type || "INCIDENT",
      title: b.title || (call ? (REF.call_types.find((x) => x.code === call.call_type) || {}).description : null), status: "DRAFT",
      occurred_from: call ? call.received_at : null, occurred_to: null, reported_at: call ? call.received_at : iso(),
      location_address: call ? call.location_address : null, location_city: call ? call.location_city : null, rms_place_id: call ? call.rms_place_id : null,
      narrative: null, offender_unknown: 0, clearance: "OPEN", exceptional_code: null, cleared_at: null, author_id: user.id,
      submitted_at: null, approved_by: null, approved_at: null, return_reason: null, created_at: iso(), updated_at: iso(), version: 1 };
    T.reports.push(r);
    let unlinked = 0;
    if (call) {
      const MAP = { VICTIM: "VICTIM", SUSPECT: "SUSPECT", ARRESTEE: "ARRESTEE", WITNESS: "WITNESS", COMPLAINANT: "COMPLAINANT", CALLER: "REPORTING_PARTY" };
      for (const p of db.persons.filter((x) => x.call_id === call.id && !x.deleted)) {
        if (!p.rms_person_id) { unlinked++; continue; }
        const role = MAP[p.role] || "OTHER";
        T.persons.push({ id: nextId("rptp"), report_id: r.id, rms_person_id: p.rms_person_id, role, victim_type: role === "VICTIM" ? "I" : null, injury: null, relationship: null, victim_name: null });
      }
      narr(call.id, `Report ${number} started by ${user.username}`, "SYSTEM");
    }
    return [r, unlinked];
  }
  const bumpRep = (r) => { r.updated_at = iso(); r.version++; bump(); };
  R("GET", "/api/reports", (b, q) => {
    need("report.view");
    const order = { SUBMITTED: 0, RETURNED: 1, DRAFT: 2, APPROVED: 3 };
    const s_ = (q.q || "").toLowerCase();
    return { results: T.reports.filter((r) => (!q.status || r.status === q.status) && (q.mine !== "1" || r.author_id === session.id)
      && (!s_ || [r.report_number, r.title, r.location_address, r.narrative].some((x) => (x || "").toLowerCase().includes(s_))))
      .sort((a, b2) => order[a.status] - order[b2.status] || (a.updated_at < b2.updated_at ? 1 : -1))
      .map((r) => ({ ...r, author: userName(r.author_id), offenses: T.offenses.filter((o) => o.report_id === r.id).map((o) => o.offense_code).join(", ") || null })) };
  });
  R("POST", "/api/reports", (b) => { need("report.write"); const [r, n] = newReport(b, session);
    if (r.call_id) { const c = getCall(r.call_id); if (!c.primary_officer_id) setPrimary(c, session.id, "started a report"); } audit("REPORT_CREATE", "rpt_reports", r.id); bump(); return { id: r.id, report_number: r.report_number, people_not_linked: n }; });
  R("GET", "/api/reports/(\\d+)", (b, q, id) => {
    need("report.view");
    const r = getRep(id);
    const ed = editable(r);
    return {
      report: { ...r }, author: userName(r.author_id), approver: userName(r.approved_by),
      call: r.call_id ? (({ id: cid, call_number, call_type }) => ({ id: cid, call_number, call_type }))(getCall(r.call_id)) : null,
      place: r.rms_place_id ? rsum("places", rget("places", r.rms_place_id)) : null,
      offenses: T.offenses.filter((o) => o.report_id === id).map((o) => ({ ...o, description: (OFF[o.offense_code] || {}).description, group: (OFF[o.offense_code] || {}).group })),
      persons: T.persons.filter((x) => x.report_id === id).map((x) => {
        if (!x.rms_person_id) return { ...x };
        const p = rget("persons", x.rms_person_id);
        return { ...x, record: { ...rsum("persons", p), age: ageOn(p.dob, r.occurred_from || r.created_at), sex: p.sex, race: p.race } };
      }),
      vehicles: T.vehicles.filter((x) => x.report_id === id).map((x) => ({ ...x, record: rsum("vehicles", rget("vehicles", x.rms_vehicle_id)) })),
      supplements: T.supps.filter((x) => x.report_id === id),
      arrests: T.arrests.filter((a) => a.report_id === id).map((a) => { const p = rget("persons", a.rms_person_id); return { id: a.id, arrest_number: a.arrest_number, arrested_at: a.arrested_at, last_name: p.last_name, first_name: p.first_name }; }),
      property: T.property.filter((p) => p.report_id === id),
      problems: validate(r),
      can: { edit: ed, submit: ed, approve: can("report.approve") && r.status === "SUBMITTED" && r.author_id !== session.id,
        return: can("report.approve") && ["SUBMITTED", "APPROVED"].includes(r.status), supplement: can("report.write"),
        clearance: ed || can("report.approve") || session.role === "records" },
    };
  });
  R("PUT", "/api/reports/(\\d+)", (b, q, id) => {
    const r = getRep(id);
    const onlyClear = Object.keys(b).every((k) => ["clearance", "exceptional_code", "cleared_at", "version"].includes(k));
    if (onlyClear && ["SUBMITTED", "APPROVED"].includes(r.status)) { if (!(can("report.approve") || session.role === "records")) throw new E(403, "Not permitted."); }
    else mustEdit(r);
    if (b.version != null && Number(b.version) !== r.version) throw new E(409, "This report was changed by someone else. Reload and try again.");
    for (const k of ["title", "report_type", "location_address", "location_city", "narrative", "clearance", "exceptional_code", "occurred_from", "occurred_to", "reported_at", "cleared_at"]) if (k in b) r[k] = vstr(b, k);
    if ("offender_unknown" in b) r.offender_unknown = b.offender_unknown ? 1 : 0;
    bumpRep(r); audit("REPORT_UPDATE", "rpt_reports", id); return { ok: true, version: r.version };
  });
  R("POST", "/api/reports/(\\d+)/offenses", (b, q, id) => {
    const r = getRep(id); mustEdit(r);
    if (!OFF[b.offense_code]) throw new E(400, "Choose a NIBRS offense.");
    T.offenses.push({ id: nextId("rpto"), report_id: id, offense_code: b.offense_code, statute: vstr(b, "statute"), attempted: b.attempted || "C",
      location_type: vstr(b, "location_type"), weapons: (b.weapons || []).filter(Boolean).slice(0, 3).join(",") || null, notes: vstr(b, "notes") });
    bumpRep(r); return { ok: true };
  });
  const offenseChange = (b, q, id, method) => {
    const o = T.offenses.find((x) => x.id === id); if (!o) throw new E(404, "Not found.");
    const r = getRep(o.report_id); mustEdit(r);
    if (method === "DELETE") T.offenses.splice(T.offenses.indexOf(o), 1);
    else { if ("location_type" in b) o.location_type = vstr(b, "location_type"); if ("weapons" in b) o.weapons = (b.weapons || []).filter(Boolean).join(",") || null; if ("statute" in b) o.statute = vstr(b, "statute"); }
    bumpRep(r); return { ok: true };
  };
  R("PUT", "/api/report-offenses/(\\d+)", (b, q, id) => offenseChange(b, q, id, "PUT"));
  R("DELETE", "/api/report-offenses/(\\d+)", (b, q, id) => offenseChange(b, q, id, "DELETE"));
  R("POST", "/api/reports/(\\d+)/persons", (b, q, id) => {
    const r = getRep(id); mustEdit(r);
    const pid = personFrom(b);
    if (!pid && !vstr(b, "victim_name")) throw new E(400, "Choose or create a person record (or enter a business/society victim name).");
    T.persons.push({ id: nextId("rptp"), report_id: id, rms_person_id: pid, role: b.role, victim_name: vstr(b, "victim_name"),
      victim_type: b.victim_type || (b.role === "VICTIM" ? (pid ? "I" : "S") : null), injury: null, relationship: null });
    bumpRep(r); return { ok: true };
  });
  const rpChange = (b, q, id, method) => {
    const x = T.persons.find((y) => y.id === id); if (!x) throw new E(404, "Not found.");
    const r = getRep(x.report_id); mustEdit(r);
    if (method === "DELETE") T.persons.splice(T.persons.indexOf(x), 1);
    else for (const k of ["victim_type", "injury", "relationship", "role"]) if (k in b) x[k] = vstr(b, k);
    bumpRep(r); return { ok: true };
  };
  R("PUT", "/api/report-persons/(\\d+)", (b, q, id) => rpChange(b, q, id, "PUT"));
  R("DELETE", "/api/report-persons/(\\d+)", (b, q, id) => rpChange(b, q, id, "DELETE"));
  R("POST", "/api/reports/(\\d+)/vehicles", (b, q, id) => {
    const r = getRep(id); mustEdit(r);
    const vid = b.rms_vehicle_id ? rget("vehicles", Number(b.rms_vehicle_id)).id : rnew("vehicles", b.vehicle || {}).id;
    T.vehicles.push({ id: nextId("rptv"), report_id: id, rms_vehicle_id: vid, role: b.role || "INVOLVED" }); bumpRep(r); return { ok: true };
  });
  R("DELETE", "/api/report-vehicles/(\\d+)", (b, q, id) => { const x = T.vehicles.find((y) => y.id === id); if (!x) throw new E(404, "Not found."); const r = getRep(x.report_id); mustEdit(r); T.vehicles.splice(T.vehicles.indexOf(x), 1); bumpRep(r); return { ok: true }; });
  R("POST", "/api/reports/(\\d+)/supplements", (b, q, id) => { need("report.write"); const r = getRep(id); if (!vstr(b, "text")) throw new E(400, "'text' is required."); T.supps.push({ id: nextId("sup"), report_id: id, at: iso(), username: session.username, text: b.text }); bumpRep(r); return { ok: true }; });
  R("POST", "/api/reports/(\\d+)/submit", (b, q, id) => {
    const r = getRep(id); mustEdit(r);
    if (!(r.narrative || "").trim()) { const e = new E(400, "Write the narrative before submitting."); e.extra = { problems: ["The narrative is empty."] }; throw e; }
    const p = validate(r); if (p.length) { const e = new E(400, `Fix ${p.length} item(s) before submitting.`); e.extra = { problems: p }; throw e; }
    r.status = "SUBMITTED"; r.submitted_at = iso(); r.return_reason = null; bumpRep(r); audit("REPORT_SUBMIT", "rpt_reports", id); return { ok: true };
  });
  R("POST", "/api/reports/(\\d+)/approve", (b, q, id) => {
    need("report.approve"); const r = getRep(id);
    if (r.status !== "SUBMITTED") throw new E(409, "Only submitted reports can be approved.");
    if (r.author_id === session.id) throw new E(403, "You can't approve your own report. Another supervisor must approve it.");
    r.status = "APPROVED"; r.approved_by = session.id; r.approved_at = iso(); bumpRep(r); audit("REPORT_APPROVE", "rpt_reports", id); return { ok: true };
  });
  R("POST", "/api/reports/(\\d+)/return", (b, q, id) => {
    need("report.approve"); const r = getRep(id);
    if (!vstr(b, "reason")) throw new E(400, "'reason' is required.");
    r.status = "RETURNED"; r.return_reason = b.reason; r.approved_by = null; r.approved_at = null; bumpRep(r); return { ok: true };
  });
  // arrests
  function newArrest(b, user) {
    const pid = personFrom(b); if (!pid) throw new E(400, "Choose or create the arrestee's person record.");
    const person = rget("persons", pid);
    const at = b.arrested_at || iso();
    if (ageOn(person.dob, at) !== null && ageOn(person.dob, at) < 18 && !b.juvenile_disposition) throw new E(400, "The arrestee is a juvenile: choose a juvenile disposition.");
    const a = { id: nextId("arr"), arrest_number: fmtArrest(++db.counters.arrest), report_id: b.report_id ? Number(b.report_id) : null, call_id: b.call_id ? Number(b.call_id) : null,
      rms_person_id: pid, arrested_at: at, version: 1 };
    for (const k of ["location", "arrest_type", "armed_with", "arresting_officer", "custody_status", "release_type", "bail", "court", "court_date", "citation_number", "juvenile_disposition", "notes"]) a[k] = vstr(b, k);
    a.arrest_type = a.arrest_type || "O"; a.armed_with = a.armed_with || "01"; a.arresting_officer = a.arresting_officer || userName(user.id);
    T.arrests.push(a);
    for (const ch of b.charges || []) T.charges.push({ id: nextId("chg"), arrest_id: a.id, description: ch.description, statute: vstr(ch, "statute"), offense_code: vstr(ch, "offense_code"), level: ch.level || "MISDEMEANOR", counts: 1 });
    if (a.report_id) { const r = getRep(a.report_id); if (["DRAFT", "RETURNED"].includes(r.status) && !T.persons.some((x) => x.report_id === r.id && x.rms_person_id === pid && x.role === "ARRESTEE")) T.persons.push({ id: nextId("rptp"), report_id: r.id, rms_person_id: pid, role: "ARRESTEE" }); }
    if (a.call_id) narr(a.call_id, `Arrest ${a.arrest_number}: ${rdesc("persons", person)}`, "SYSTEM");
    return a;
  }
  R("GET", "/api/arrests", (b, q) => {
    need("report.view"); const s_ = (q.q || "").toLowerCase();
    return { results: T.arrests.map((a) => { const p = rget("persons", a.rms_person_id); return { ...a, last_name: p.last_name, first_name: p.first_name, dob: p.dob, flags: p.flags, charges: T.charges.filter((c) => c.arrest_id === a.id).map((c) => c.description).join("; ") }; })
      .filter((a) => !s_ || [a.arrest_number, a.last_name, a.first_name, a.citation_number].some((x) => (x || "").toLowerCase().includes(s_))).reverse() };
  });
  R("POST", "/api/arrests", (b) => { need("arrest.write"); const a = newArrest(b, session); audit("ARREST_CREATE", "rpt_arrests", a.id); bump(); return { id: a.id, arrest_number: a.arrest_number }; });
  R("GET", "/api/arrests/(\\d+)", (b, q, id) => {
    need("report.view"); const a = T.arrests.find((x) => x.id === id); if (!a) throw new E(404, "Arrest not found.");
    const p = rget("persons", a.rms_person_id);
    return { arrest: { ...a }, person: { ...rsum("persons", p), age: ageOn(p.dob, a.arrested_at) }, charges: T.charges.filter((c) => c.arrest_id === id),
      report: a.report_id ? (({ id: rid, report_number, title, status }) => ({ id: rid, report_number, title, status }))(getRep(a.report_id)) : null,
      call: a.call_id ? (({ id: cid, call_number, call_type }) => ({ id: cid, call_number, call_type }))(getCall(a.call_id)) : null };
  });
  R("PUT", "/api/arrests/(\\d+)", (b, q, id) => { need("arrest.write"); const a = T.arrests.find((x) => x.id === id); for (const k of Object.keys(b)) if (k !== "version" && k in a) a[k] = vstr(b, k); a.version++; bump(); return { ok: true }; });
  R("POST", "/api/arrests/(\\d+)/charges", (b, q, id) => { need("arrest.write"); if (!vstr(b, "description")) throw new E(400, "'description' is required."); T.charges.push({ id: nextId("chg"), arrest_id: id, description: b.description, statute: vstr(b, "statute"), offense_code: vstr(b, "offense_code"), level: b.level || "MISDEMEANOR", counts: 1 }); bump(); return { ok: true }; });
  R("DELETE", "/api/arrest-charges/(\\d+)", (b, q, id) => { need("arrest.write"); const ch = T.charges.find((x) => x.id === id); if (ch) T.charges.splice(T.charges.indexOf(ch), 1); bump(); return { ok: true }; });
  // property & evidence
  function newItem(b, user) {
    if (!vstr(b, "description")) throw new E(400, "'description' is required.");
    const p = { id: nextId("prop"), item_number: fmtItem(++db.counters.property), version: 1 };
    for (const k of ["description", "property_class", "loss_type", "category", "make", "model", "serial", "storage_location", "notes", "recovered_at"]) p[k] = vstr(b, k);
    p.property_class = p.property_class || "EVIDENCE"; p.quantity = Number(b.quantity) || 1; p.value = b.value === "" || b.value == null ? null : Number(b.value);
    p.report_id = b.report_id ? Number(b.report_id) : null; p.owner_person_id = b.owner_person_id || null;
    const inCustody = b.in_custody !== undefined ? !!b.in_custody : p.property_class !== "REPORTED_ONLY";
    p.status = inCustody ? "IN_CUSTODY" : "NOT_IN_CUSTODY";
    T.property.push(p);
    if (inCustody) T.custody.push({ id: nextId("cus"), property_id: p.id, at: iso(), action: "COLLECTED", from_party: vstr(b, "collected_from"), to_party: user.full_name, location: p.storage_location, username: user.username, note: "Item logged" });
    return p;
  }
  R("GET", "/api/property", (b, q) => {
    need("report.view"); const s_ = (q.q || "").toLowerCase();
    return { results: T.property.filter((p) => (!q.status || p.status === q.status) && (!s_ || [p.item_number, p.description, p.serial, p.make, p.model, p.storage_location].some((x) => (x || "").toLowerCase().includes(s_))))
      .map((p) => ({ ...p, report_number: p.report_id ? getRep(p.report_id).report_number : null })).reverse() };
  });
  R("POST", "/api/property", (b) => { need("property.write"); const p = newItem(b, session); audit("PROPERTY_CREATE", "rpt_property", p.id); bump(); return { id: p.id, item_number: p.item_number }; });
  R("GET", "/api/property/(\\d+)", (b, q, id) => {
    need("report.view"); const p = T.property.find((x) => x.id === id); if (!p) throw new E(404, "Property item not found.");
    return { item: { ...p }, custody: T.custody.filter((x) => x.property_id === id), owner: p.owner_person_id ? rsum("persons", rget("persons", p.owner_person_id)) : null,
      report: p.report_id ? (({ id: rid, report_number, title, status }) => ({ id: rid, report_number, title, status }))(getRep(p.report_id)) : null };
  });
  R("PUT", "/api/property/(\\d+)", (b, q, id) => { need("property.write"); const p = T.property.find((x) => x.id === id); for (const k of Object.keys(b)) if (!["version", "storage_location", "status"].includes(k) && k in p) p[k] = k === "value" || k === "quantity" ? (b[k] === "" ? null : Number(b[k])) : vstr(b, k); p.version++; bump(); return { ok: true }; });
  R("POST", "/api/property/(\\d+)/custody", (b, q, id) => {
    need("property.write"); const p = T.property.find((x) => x.id === id);
    if (["RELEASED", "DISPOSED"].includes(p.status)) throw new E(409, `This item was ${p.status.toLowerCase()}; no further custody changes are possible.`);
    if (["TRANSFERRED", "CHECKED_OUT", "RELEASED"].includes(b.action) && !vstr(b, "to_party")) throw new E(400, "Enter who the item is going to.");
    if (["MOVED", "CHECKED_IN"].includes(b.action) && !vstr(b, "location")) throw new E(400, "Enter the storage location.");
    if (b.action === "DISPOSED" && !vstr(b, "note")) throw new E(400, "Enter how the item was disposed of, and the authority for it.");
    const last = T.custody.filter((x) => x.property_id === id).pop();
    T.custody.push({ id: nextId("cus"), property_id: id, at: iso(), action: b.action, from_party: last ? last.to_party : null, to_party: vstr(b, "to_party") || (last ? last.to_party : null),
      location: vstr(b, "location") || (last ? last.location : p.storage_location), username: session.username, note: vstr(b, "note") });
    p.status = { CHECKED_OUT: "CHECKED_OUT", RELEASED: "RELEASED", DISPOSED: "DISPOSED" }[b.action] || "IN_CUSTODY";
    if (vstr(b, "location")) p.storage_location = b.location;
    bump(); return { ok: true };
  });
  // sample reports, arrest and evidence
  (function seedReports() {
    const officer = db.users.find((u) => u.username === "officer"), sgt = db.users.find((u) => u.username === "sergeant");
    const dist = db.calls.find((c) => c.call_type === "DISTURB");
    const [r1] = newReport({ call_id: dist.id }, officer);
    Object.assign(r1, { narrative: "Responded to a loud music complaint at 40 Elm St. Spoke with the upstairs tenant, who turned the music down. No further action.",
      report_type: "INCIDENT", status: "APPROVED", submitted_at: ago(70), approved_by: sgt.id, approved_at: ago(60), clearance: "OPEN" });
    T.offenses.push({ id: nextId("rpto"), report_id: r1.id, offense_code: "90C", statute: "13 V.S.A. § 1026", attempted: "C", location_type: "20", weapons: null });
    const [r2] = newReport({ report_type: "OFFENSE", title: "Bicycle theft" }, officer);
    Object.assign(r2, { occurred_from: ago(60 * 20), location_address: "40 Elm Street", location_city: "Demo Town", offender_unknown: 1,
      narrative: "Jordan Pike reports his blue Trek bicycle was taken from the front porch overnight. Lock was cut; no suspects or witnesses.",
      status: "SUBMITTED", submitted_at: ago(30) });
    T.offenses.push({ id: nextId("rpto"), report_id: r2.id, offense_code: "23H", statute: "13 V.S.A. § 2501", attempted: "C", location_type: "20", weapons: null });
    T.persons.push({ id: nextId("rptp"), report_id: r2.id, rms_person_id: db.rms.persons.find((p) => p.last_name === "Pike").id, role: "VICTIM", victim_type: "I" });
    newItem({ report_id: r2.id, property_class: "REPORTED_ONLY", description: "Blue Trek FX 2 bicycle", make: "Trek", model: "FX 2", serial: "WTU123X", loss_type: "7", category: "04", value: 650 }, officer);
    const ev = newItem({ report_id: r2.id, property_class: "EVIDENCE", description: "Cut cable lock left at scene", loss_type: "6", category: "77", storage_location: "Evidence locker 1", collected_from: "Front porch, 40 Elm St" }, officer);
    T.custody.push({ id: nextId("cus"), property_id: ev.id, at: ago(25), action: "CHECKED_OUT", from_party: officer.full_name, to_party: "Detective Bureau", location: "Evidence locker 1", username: "officer", note: "Fingerprint processing" });
    ev.status = "CHECKED_OUT";
    newArrest({ rms_person_id: db.rms.persons.find((p) => p.last_name === "Example").id, arrested_at: ago(60 * 26), location: "40 Elm St", arrest_type: "O", custody_status: "LODGED",
      court: "Superior Court, Criminal Division", charges: [{ description: "Violation of abuse prevention order", statute: "13 V.S.A. § 1030", offense_code: "90Z", level: "MISDEMEANOR" }] }, officer);
    db.audit.length = 0;
  })();
  R("GET", "/api/archive/status", () => ({ enabled: true, dir: "I:\\CAD\\Calls (simulated in demo)", last_ok: iso(), last_error: null,
    written_total: db.calls.length * 2, calls_total: db.calls.length, calls_not_yet_archived: 0 }));
  R("POST", "/api/archive/run", () => ({ ok: true }));

  // ------------------------------------------------------------------ fetch shim
  const json = (status, obj) => new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
  const realFetch = window.fetch ? window.fetch.bind(window) : null;
  window.fetch = async function (input, init = {}) {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (!url.pathname.startsWith("/api/")) return realFetch(input, init);
    await new Promise((r) => setTimeout(r, 40)); // feel like a network round trip
    const method = (init.method || "GET").toUpperCase();
    const body = init.body ? JSON.parse(init.body) : {};
    const q = Object.fromEntries(url.searchParams.entries());
    for (const [m, re, fn, open] of routes) {
      if (m !== method) continue;
      const match = url.pathname.match(re);
      if (!match) continue;
      if (!open && !session) return json(401, { error: "Not signed in", code: "AUTH" });
      try {
        return json(200, fn(body, q, ...match.slice(1).map(Number), method) ?? { ok: true });
      } catch (e) {
        if (e instanceof E) return json(e.status, { error: e.message, ...(e.extra || {}) });
        console.error(e);
        return json(500, { error: "Demo error: " + e.message });
      }
    }
    return json(404, { error: "Not found" });
  };
})();
