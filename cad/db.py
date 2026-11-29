"""SQLite storage layer: schema, connections, transactions, tamper-evident audit log."""
import hashlib
import os
import sqlite3
import threading
from contextlib import contextmanager

from .util import jdump, now_iso

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Every record carries agency_id so the same database/schema can later host
-- multiple agencies (regional or statewide deployment).
CREATE TABLE IF NOT EXISTS agencies (
    id         INTEGER PRIMARY KEY,
    ori        TEXT,
    name       TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY,
    agency_id       INTEGER NOT NULL REFERENCES agencies(id),
    username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name       TEXT NOT NULL,
    badge           TEXT,
    role            TEXT NOT NULL CHECK (role IN ('admin','supervisor','dispatcher','officer','records')),
    pw_hash         TEXT NOT NULL,
    must_change_pw  INTEGER NOT NULL DEFAULT 1,
    totp_secret     TEXT,
    totp_pending    TEXT,
    totp_enabled    INTEGER NOT NULL DEFAULT 0,
    totp_last_step  INTEGER NOT NULL DEFAULT 0,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    last_login_at   TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    csrf       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_seen  TEXT NOT NULL,
    ip         TEXT,
    user_agent TEXT
);

CREATE TABLE IF NOT EXISTS call_types (
    id               INTEGER PRIMARY KEY,
    agency_id        INTEGER NOT NULL REFERENCES agencies(id),
    code             TEXT NOT NULL,
    description      TEXT NOT NULL,
    default_priority INTEGER NOT NULL DEFAULT 3,
    active           INTEGER NOT NULL DEFAULT 1,
    discipline       TEXT NOT NULL DEFAULT 'POLICE',
    UNIQUE (agency_id, code)
);

CREATE TABLE IF NOT EXISTS dispositions (
    id          INTEGER PRIMARY KEY,
    agency_id   INTEGER NOT NULL REFERENCES agencies(id),
    code        TEXT NOT NULL,
    description TEXT NOT NULL,
    active      INTEGER NOT NULL DEFAULT 1,
    UNIQUE (agency_id, code)
);

CREATE TABLE IF NOT EXISTS units (
    id              INTEGER PRIMARY KEY,
    agency_id       INTEGER NOT NULL REFERENCES agencies(id),
    unit_code       TEXT NOT NULL,
    description     TEXT,
    unit_type       TEXT NOT NULL DEFAULT 'PATROL',
    status          TEXT NOT NULL DEFAULT 'OFF_DUTY',
    status_at       TEXT,
    current_call_id INTEGER REFERENCES calls(id),
    officer_user_id INTEGER REFERENCES users(id),
    officer_name    TEXT,
    location_note   TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    discipline      TEXT NOT NULL DEFAULT 'POLICE',
    UNIQUE (agency_id, unit_code)
);

CREATE TABLE IF NOT EXISTS calls (
    id               INTEGER PRIMARY KEY,
    agency_id        INTEGER NOT NULL REFERENCES agencies(id),
    call_number      TEXT NOT NULL UNIQUE,
    case_number      TEXT,
    status           TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','ACTIVE','CLOSED')),
    received_at      TEXT NOT NULL,
    call_type        TEXT NOT NULL,
    priority         INTEGER NOT NULL DEFAULT 3,
    source           TEXT NOT NULL DEFAULT 'PHONE',
    location_address TEXT,
    location_city    TEXT,
    location_cross   TEXT,
    location_common  TEXT,
    location_lat     REAL,
    location_lon     REAL,
    location_notes   TEXT,
    caller_name      TEXT,
    caller_phone     TEXT,
    caller_address   TEXT,
    summary          TEXT,
    disposition      TEXT,
    closed_at        TEXT,
    closed_by        INTEGER REFERENCES users(id),
    created_by       INTEGER NOT NULL REFERENCES users(id),
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    version          INTEGER NOT NULL DEFAULT 1,
    discipline       TEXT NOT NULL DEFAULT 'POLICE',
    patient_count    INTEGER,
    chief_complaint  TEXT,
    destination      TEXT
);
CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status);
CREATE INDEX IF NOT EXISTS idx_calls_received ON calls(received_at);
CREATE INDEX IF NOT EXISTS idx_calls_addr ON calls(location_address);

-- Append-only chronological log for each call (dispatcher notes + system events).
CREATE TABLE IF NOT EXISTS call_narrative (
    id         INTEGER PRIMARY KEY,
    call_id    INTEGER NOT NULL REFERENCES calls(id),
    at         TEXT NOT NULL,
    user_id    INTEGER REFERENCES users(id),
    username   TEXT,
    entry_type TEXT NOT NULL DEFAULT 'NOTE' CHECK (entry_type IN ('NOTE','SYSTEM')),
    text       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_narr_call ON call_narrative(call_id);

-- Case notes on a call (separate from the dispatch narrative). Anyone can add one; only its author can edit it,
-- and every earlier version is copied to call_case_note_versions by a trigger (which can't be bypassed).
CREATE TABLE IF NOT EXISTS call_case_notes (
    id        INTEGER PRIMARY KEY,
    call_id   INTEGER NOT NULL REFERENCES calls(id),
    user_id   INTEGER NOT NULL REFERENCES users(id),
    at        TEXT NOT NULL,
    text      TEXT NOT NULL,
    edited_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_casenotes_call ON call_case_notes(call_id);
CREATE TABLE IF NOT EXISTS call_case_note_versions (
    id          INTEGER PRIMARY KEY,
    note_id     INTEGER NOT NULL REFERENCES call_case_notes(id),
    text        TEXT NOT NULL,
    written_at  TEXT NOT NULL,
    replaced_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cnv_note ON call_case_note_versions(note_id);

CREATE TABLE IF NOT EXISTS call_units (
    id            INTEGER PRIMARY KEY,
    call_id       INTEGER NOT NULL REFERENCES calls(id),
    unit_id       INTEGER NOT NULL REFERENCES units(id),
    unit_code     TEXT NOT NULL,
    officer_name  TEXT,
    is_primary    INTEGER NOT NULL DEFAULT 0,
    dispatched_at TEXT,
    enroute_at    TEXT,
    onscene_at    TEXT,
    transport_at  TEXT,
    cleared_at    TEXT,
    at_hospital_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cu_call ON call_units(call_id);

CREATE TABLE IF NOT EXISTS unit_status_log (
    id        INTEGER PRIMARY KEY,
    unit_id   INTEGER NOT NULL REFERENCES units(id),
    unit_code TEXT NOT NULL,
    call_id   INTEGER REFERENCES calls(id),
    status    TEXT NOT NULL,
    at        TEXT NOT NULL,
    user_id   INTEGER REFERENCES users(id),
    note      TEXT
);
CREATE INDEX IF NOT EXISTS idx_usl_unit ON unit_status_log(unit_id);

CREATE TABLE IF NOT EXISTS call_persons (
    id          INTEGER PRIMARY KEY,
    call_id     INTEGER NOT NULL REFERENCES calls(id),
    role        TEXT NOT NULL,
    last_name   TEXT,
    first_name  TEXT,
    middle_name TEXT,
    suffix      TEXT,
    dob         TEXT,
    sex         TEXT,
    race        TEXT,
    address     TEXT,
    city        TEXT,
    state       TEXT,
    zip         TEXT,
    phone       TEXT,
    dl_number   TEXT,
    dl_state    TEXT,
    height      TEXT,
    weight      TEXT,
    notes       TEXT,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_persons_call ON call_persons(call_id);
CREATE INDEX IF NOT EXISTS idx_persons_name ON call_persons(last_name, first_name);

CREATE TABLE IF NOT EXISTS call_vehicles (
    id          INTEGER PRIMARY KEY,
    call_id     INTEGER NOT NULL REFERENCES calls(id),
    role        TEXT NOT NULL,
    plate       TEXT,
    plate_state TEXT,
    year        TEXT,
    make        TEXT,
    model       TEXT,
    style       TEXT,
    color       TEXT,
    vin         TEXT,
    notes       TEXT,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_veh_call ON call_vehicles(call_id);
CREATE INDEX IF NOT EXISTS idx_veh_plate ON call_vehicles(plate);

-- Records management: master records for people, places and vehicles.
CREATE TABLE IF NOT EXISTS rms_persons (
    id          INTEGER PRIMARY KEY,
    agency_id   INTEGER NOT NULL REFERENCES agencies(id),
    last_name   TEXT NOT NULL,
    first_name  TEXT,
    middle_name TEXT,
    suffix      TEXT,
    dob         TEXT,
    sex         TEXT,
    race        TEXT,
    height      TEXT,
    weight      TEXT,
    hair        TEXT,
    eyes        TEXT,
    address     TEXT,
    city        TEXT,
    state       TEXT,
    zip         TEXT,
    phone       TEXT,
    email       TEXT,
    dl_number   TEXT,
    dl_state    TEXT,
    aliases     TEXT,
    marks       TEXT,
    flags       TEXT NOT NULL DEFAULT '',
    flag_note   TEXT,
    notes       TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    created_by  INTEGER REFERENCES users(id),
    updated_at  TEXT NOT NULL,
    updated_by  INTEGER REFERENCES users(id),
    version     INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_rms_persons_name ON rms_persons(agency_id, last_name, first_name);
CREATE INDEX IF NOT EXISTS idx_rms_persons_dob ON rms_persons(dob);
CREATE INDEX IF NOT EXISTS idx_rms_persons_dl ON rms_persons(dl_number);

CREATE TABLE IF NOT EXISTS rms_places (
    id            INTEGER PRIMARY KEY,
    agency_id     INTEGER NOT NULL REFERENCES agencies(id),
    name          TEXT,
    address       TEXT NOT NULL,
    address_key   TEXT NOT NULL,
    city          TEXT,
    state         TEXT,
    zip           TEXT,
    place_type    TEXT NOT NULL DEFAULT 'OTHER',
    contact_name  TEXT,
    contact_phone TEXT,
    flags         TEXT NOT NULL DEFAULT '',
    flag_note     TEXT,
    notes         TEXT,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    created_by    INTEGER REFERENCES users(id),
    updated_at    TEXT NOT NULL,
    updated_by    INTEGER REFERENCES users(id),
    version       INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_rms_places_key ON rms_places(agency_id, address_key);

CREATE TABLE IF NOT EXISTS rms_vehicles (
    id              INTEGER PRIMARY KEY,
    agency_id       INTEGER NOT NULL REFERENCES agencies(id),
    plate           TEXT,
    plate_state     TEXT,
    plate_key       TEXT,
    vin             TEXT,
    year            TEXT,
    make            TEXT,
    model           TEXT,
    style           TEXT,
    color           TEXT,
    owner_person_id INTEGER REFERENCES rms_persons(id),
    flags           TEXT NOT NULL DEFAULT '',
    flag_note       TEXT,
    notes           TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL,
    created_by      INTEGER REFERENCES users(id),
    updated_at      TEXT NOT NULL,
    updated_by      INTEGER REFERENCES users(id),
    version         INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_rms_vehicles_plate ON rms_vehicles(agency_id, plate_key);
CREATE INDEX IF NOT EXISTS idx_rms_vehicles_vin ON rms_vehicles(vin);

-- Incident reports, arrests, property & evidence.
CREATE TABLE IF NOT EXISTS rpt_reports (
    id               INTEGER PRIMARY KEY,
    agency_id        INTEGER NOT NULL REFERENCES agencies(id),
    report_number    TEXT NOT NULL,
    call_id          INTEGER REFERENCES calls(id),
    report_type      TEXT NOT NULL DEFAULT 'INCIDENT',
    title            TEXT,
    status           TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','SUBMITTED','RETURNED','APPROVED')),
    occurred_from    TEXT,
    occurred_to      TEXT,
    reported_at      TEXT,
    location_address TEXT,
    location_city    TEXT,
    rms_place_id     INTEGER REFERENCES rms_places(id),
    narrative        TEXT,
    offender_unknown INTEGER NOT NULL DEFAULT 0,
    clearance        TEXT NOT NULL DEFAULT 'OPEN',
    exceptional_code TEXT,
    cleared_at       TEXT,
    author_id        INTEGER NOT NULL REFERENCES users(id),
    submitted_at     TEXT,
    approved_by      INTEGER REFERENCES users(id),
    approved_at      TEXT,
    return_reason    TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    version          INTEGER NOT NULL DEFAULT 1,
    UNIQUE (agency_id, report_number)
);
CREATE INDEX IF NOT EXISTS idx_rpt_call ON rpt_reports(call_id);
CREATE INDEX IF NOT EXISTS idx_rpt_status ON rpt_reports(status);

CREATE TABLE IF NOT EXISTS rpt_offenses (
    id            INTEGER PRIMARY KEY,
    report_id     INTEGER NOT NULL REFERENCES rpt_reports(id),
    offense_code  TEXT NOT NULL,
    statute       TEXT,
    attempted     TEXT NOT NULL DEFAULT 'C',
    location_type TEXT,
    weapons       TEXT,
    notes         TEXT
);
CREATE TABLE IF NOT EXISTS rpt_persons (
    id            INTEGER PRIMARY KEY,
    report_id     INTEGER NOT NULL REFERENCES rpt_reports(id),
    rms_person_id INTEGER REFERENCES rms_persons(id),
    victim_name   TEXT,
    role          TEXT NOT NULL,
    victim_type   TEXT,
    injury        TEXT,
    relationship  TEXT,
    notes         TEXT
);
CREATE INDEX IF NOT EXISTS idx_rptp_person ON rpt_persons(rms_person_id);
CREATE TABLE IF NOT EXISTS rpt_vehicles (
    id             INTEGER PRIMARY KEY,
    report_id      INTEGER NOT NULL REFERENCES rpt_reports(id),
    rms_vehicle_id INTEGER NOT NULL REFERENCES rms_vehicles(id),
    role           TEXT NOT NULL,
    notes          TEXT
);
-- Supplements are additional narrative by any officer, kept forever (append-only).
CREATE TABLE IF NOT EXISTS rpt_supplements (
    id        INTEGER PRIMARY KEY,
    report_id INTEGER NOT NULL REFERENCES rpt_reports(id),
    at        TEXT NOT NULL,
    user_id   INTEGER REFERENCES users(id),
    username  TEXT,
    text      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rpt_arrests (
    id                   INTEGER PRIMARY KEY,
    agency_id            INTEGER NOT NULL REFERENCES agencies(id),
    arrest_number        TEXT NOT NULL,
    report_id            INTEGER REFERENCES rpt_reports(id),
    call_id              INTEGER REFERENCES calls(id),
    rms_person_id        INTEGER NOT NULL REFERENCES rms_persons(id),
    arrested_at          TEXT NOT NULL,
    location             TEXT,
    arrest_type          TEXT NOT NULL DEFAULT 'O',
    armed_with           TEXT NOT NULL DEFAULT '01',
    arresting_officer    TEXT,
    custody_status       TEXT,
    release_type         TEXT,
    bail                 TEXT,
    court                TEXT,
    court_date           TEXT,
    citation_number      TEXT,
    juvenile_disposition TEXT,
    notes                TEXT,
    created_by           INTEGER REFERENCES users(id),
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,
    version              INTEGER NOT NULL DEFAULT 1,
    UNIQUE (agency_id, arrest_number)
);
CREATE INDEX IF NOT EXISTS idx_arrest_person ON rpt_arrests(rms_person_id);
CREATE INDEX IF NOT EXISTS idx_arrest_report ON rpt_arrests(report_id);
CREATE TABLE IF NOT EXISTS rpt_charges (
    id           INTEGER PRIMARY KEY,
    arrest_id    INTEGER NOT NULL REFERENCES rpt_arrests(id),
    statute      TEXT,
    description  TEXT NOT NULL,
    offense_code TEXT,
    level        TEXT NOT NULL DEFAULT 'MISDEMEANOR',
    counts       INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS rpt_property (
    id               INTEGER PRIMARY KEY,
    agency_id        INTEGER NOT NULL REFERENCES agencies(id),
    item_number      TEXT NOT NULL,
    report_id        INTEGER REFERENCES rpt_reports(id),
    property_class   TEXT NOT NULL DEFAULT 'EVIDENCE',
    loss_type        TEXT,
    category         TEXT,
    description      TEXT NOT NULL,
    make             TEXT,
    model            TEXT,
    serial           TEXT,
    quantity         INTEGER NOT NULL DEFAULT 1,
    value            REAL,
    owner_person_id  INTEGER REFERENCES rms_persons(id),
    recovered_at     TEXT,
    storage_location TEXT,
    status           TEXT NOT NULL DEFAULT 'IN_CUSTODY',
    notes            TEXT,
    created_by       INTEGER REFERENCES users(id),
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    version          INTEGER NOT NULL DEFAULT 1,
    UNIQUE (agency_id, item_number)
);
CREATE INDEX IF NOT EXISTS idx_prop_report ON rpt_property(report_id);
CREATE INDEX IF NOT EXISTS idx_prop_serial ON rpt_property(serial);
-- Chain of custody: every movement of an item, kept forever (append-only).
CREATE TABLE IF NOT EXISTS rpt_custody (
    id          INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES rpt_property(id),
    at          TEXT NOT NULL,
    action      TEXT NOT NULL,
    from_party  TEXT,
    to_party    TEXT,
    location    TEXT,
    user_id     INTEGER REFERENCES users(id),
    username    TEXT,
    note        TEXT
);
CREATE INDEX IF NOT EXISTS idx_custody_prop ON rpt_custody(property_id);
CREATE TRIGGER IF NOT EXISTS supplements_no_update BEFORE UPDATE ON rpt_supplements
BEGIN SELECT RAISE(ABORT, 'report supplements are append-only'); END;
CREATE TRIGGER IF NOT EXISTS supplements_no_delete BEFORE DELETE ON rpt_supplements
BEGIN SELECT RAISE(ABORT, 'report supplements are append-only'); END;
CREATE TRIGGER IF NOT EXISTS custody_no_update BEFORE UPDATE ON rpt_custody
BEGIN SELECT RAISE(ABORT, 'chain of custody is append-only'); END;
CREATE TRIGGER IF NOT EXISTS custody_no_delete BEFORE DELETE ON rpt_custody
BEGIN SELECT RAISE(ABORT, 'chain of custody is append-only'); END;
CREATE TRIGGER IF NOT EXISTS reports_no_delete BEFORE DELETE ON rpt_reports
BEGIN SELECT RAISE(ABORT, 'reports cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS arrests_no_delete BEFORE DELETE ON rpt_arrests
BEGIN SELECT RAISE(ABORT, 'arrests cannot be deleted'); END;

-- Call sheets imported from fillable PDFs (fingerprints stop the same file being imported twice).
CREATE TABLE IF NOT EXISTS form_imports (
    id          INTEGER PRIMARY KEY,
    agency_id   INTEGER NOT NULL REFERENCES agencies(id),
    sha256      TEXT NOT NULL,
    filename    TEXT,
    form        TEXT,
    call_id     INTEGER REFERENCES calls(id),
    imported_at TEXT NOT NULL,
    user_id     INTEGER REFERENCES users(id),
    UNIQUE (agency_id, sha256)
);

-- Outbox for Active911 (and similar) alert emails; sent by a background worker with retries.
CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY,
    call_id     INTEGER NOT NULL REFERENCES calls(id),
    discipline  TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'AUTO',
    to_address  TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','FAILED')),
    created_at  TEXT NOT NULL,
    created_by  INTEGER REFERENCES users(id),
    next_try_at TEXT NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0,
    sent_at     TEXT,
    last_error  TEXT,
    subject     TEXT,
    body        TEXT,
    note        TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status, next_try_at);
CREATE INDEX IF NOT EXISTS idx_alerts_call ON alerts(call_id);

-- Tracks which version of each call has been copied to the archive folder.
CREATE TABLE IF NOT EXISTS archive_state (
    call_id     INTEGER PRIMARY KEY REFERENCES calls(id),
    version     INTEGER NOT NULL,
    archived_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS counters (
    agency_id INTEGER NOT NULL,
    year      INTEGER NOT NULL,
    kind      TEXT NOT NULL,
    value     INTEGER NOT NULL,
    PRIMARY KEY (agency_id, year, kind)
);

-- Tamper-evident audit trail: each row's hash covers the previous row's hash.
CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY,
    at        TEXT NOT NULL,
    user_id   INTEGER,
    username  TEXT,
    ip        TEXT,
    action    TEXT NOT NULL,
    entity    TEXT,
    entity_id TEXT,
    detail    TEXT,
    prev_hash TEXT NOT NULL,
    hash      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity, entity_id);

CREATE TRIGGER IF NOT EXISTS narrative_no_update BEFORE UPDATE ON call_narrative
BEGIN SELECT RAISE(ABORT, 'call narrative is append-only'); END;
CREATE TRIGGER IF NOT EXISTS narrative_no_delete BEFORE DELETE ON call_narrative
BEGIN SELECT RAISE(ABORT, 'call narrative is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS case_notes_fixed_fields BEFORE UPDATE OF id, call_id, user_id, at ON call_case_notes
BEGIN SELECT RAISE(ABORT, 'a case note''s call, author and time cannot change'); END;
CREATE TRIGGER IF NOT EXISTS case_notes_keep_versions AFTER UPDATE OF text ON call_case_notes
WHEN OLD.text IS NOT NEW.text
BEGIN INSERT INTO call_case_note_versions(note_id, text, written_at, replaced_at)
      VALUES (OLD.id, OLD.text, COALESCE(OLD.edited_at, OLD.at), strftime('%Y-%m-%dT%H:%M:%SZ', 'now')); END;
CREATE TRIGGER IF NOT EXISTS case_notes_no_delete BEFORE DELETE ON call_case_notes
BEGIN SELECT RAISE(ABORT, 'case notes cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS case_note_versions_no_update BEFORE UPDATE ON call_case_note_versions
BEGIN SELECT RAISE(ABORT, 'case note history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS case_note_versions_no_delete BEFORE DELETE ON call_case_note_versions
BEGIN SELECT RAISE(ABORT, 'case note history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS calls_no_delete BEFORE DELETE ON calls
BEGIN SELECT RAISE(ABORT, 'calls cannot be deleted'); END;
"""

GENESIS_HASH = "0" * 64


def audit_hash(prev_hash, at, user_id, username, ip, action, entity, entity_id, detail):
    material = "|".join(
        "" if v is None else str(v)
        for v in (prev_hash, at, user_id, username, ip, action, entity, entity_id, detail)
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class Database:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._local = threading.local()
        self.write_lock = threading.RLock()

    def connect(self):
        c = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA busy_timeout = 10000")
        return c

    def conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self.connect()
            self._local.conn = c
        return c

    def close_thread_conn(self):
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    @contextmanager
    def tx(self):
        """Serialized write transaction. Bumps the change sequence used for live refresh."""
        with self.write_lock:
            c = self.conn()
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'seq'")
                c.execute("COMMIT")
            except BaseException as e:
                # Errors flagged commit_anyway (e.g. failed-login counters + audit) keep their writes.
                if getattr(e, "commit_anyway", False):
                    c.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'seq'")
                    c.execute("COMMIT")
                else:
                    c.execute("ROLLBACK")
                raise

    def init_schema(self):
        c = self.conn()
        c.execute("PRAGMA journal_mode = WAL")
        c.executescript(SCHEMA)
        c.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        c.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('seq', '0')")
        self._migrate(c)

    @staticmethod
    def _migrate(c):
        """Additive column migrations for databases created by earlier versions."""
        def add(table, col, ddl):
            if col not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

        add("users", "enabled_at", "TEXT")
        # Primary officer / work queue
        add("calls", "primary_officer_id", "INTEGER")
        add("calls", "casework_done_at", "TEXT")
        add("calls", "casework_done_by", "INTEGER")
        add("call_units", "officer_user_id", "INTEGER")
        add("call_case_notes", "edited_at", "TEXT")
        c.execute("DROP TRIGGER IF EXISTS case_notes_no_update")  # notes became editable by their author
        c.execute("CREATE INDEX IF NOT EXISTS idx_calls_primary ON calls(primary_officer_id, status)")
        # Fire / EMS support
        add("call_types", "discipline", "TEXT NOT NULL DEFAULT 'POLICE'")
        add("units", "discipline", "TEXT NOT NULL DEFAULT 'POLICE'")
        add("calls", "discipline", "TEXT NOT NULL DEFAULT 'POLICE'")
        add("calls", "patient_count", "INTEGER")
        add("calls", "chief_complaint", "TEXT")
        add("calls", "destination", "TEXT")
        add("call_units", "at_hospital_at", "TEXT")
        c.execute("CREATE INDEX IF NOT EXISTS idx_calls_discipline ON calls(discipline)")
        # Records management links
        add("calls", "location_key", "TEXT")
        add("calls", "rms_place_id", "INTEGER")
        add("call_persons", "rms_person_id", "INTEGER")
        add("call_vehicles", "rms_vehicle_id", "INTEGER")
        c.execute("CREATE INDEX IF NOT EXISTS idx_calls_location_key ON calls(location_key)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_cp_rms ON call_persons(rms_person_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_cv_rms ON call_vehicles(rms_vehicle_id)")
        from .util import address_key
        for cid, addr in c.execute("SELECT id, location_address FROM calls WHERE location_key IS NULL"
                                   " AND location_address IS NOT NULL").fetchall():
            c.execute("UPDATE calls SET location_key=? WHERE id=?", (address_key(addr), cid))

    def seq(self):
        return int(self.conn().execute("SELECT value FROM meta WHERE key='seq'").fetchone()[0])

    # ---- audit -------------------------------------------------------------
    @staticmethod
    def audit(c, user, ip, action, entity=None, entity_id=None, detail=None):
        """Append an audit record. Must be called inside tx() (write lock held)."""
        prev = c.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = prev[0] if prev else GENESIS_HASH
        at = now_iso()
        user_id = user["id"] if user else None
        username = user["username"] if user else None
        detail_s = jdump(detail) if detail is not None else None
        eid = None if entity_id is None else str(entity_id)
        h = audit_hash(prev_hash, at, user_id, username, ip, action, entity, eid, detail_s)
        c.execute(
            "INSERT INTO audit_log(at,user_id,username,ip,action,entity,entity_id,detail,prev_hash,hash)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (at, user_id, username, ip, action, entity, eid, detail_s, prev_hash, h),
        )

    def verify_audit(self):
        """Walk the audit chain. Returns (ok, rows_checked, first_bad_id)."""
        prev = GENESIS_HASH
        n = 0
        for r in self.conn().execute("SELECT * FROM audit_log ORDER BY id"):
            n += 1
            expect = audit_hash(prev, r["at"], r["user_id"], r["username"], r["ip"], r["action"],
                                r["entity"], r["entity_id"], r["detail"])
            if r["prev_hash"] != prev or r["hash"] != expect:
                return False, n, r["id"]
            prev = r["hash"]
        return True, n, None

    def backup(self, dest_path):
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
        dest = sqlite3.connect(dest_path)
        try:
            self.conn().backup(dest)
        finally:
            dest.close()
