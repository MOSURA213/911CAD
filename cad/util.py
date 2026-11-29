import json
from datetime import datetime, timezone


def now_iso():
    """Current UTC time as ISO-8601 with a Z suffix (second precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value):
    """Parse an ISO-8601 timestamp; returns a normalized UTC string or raises ValueError."""
    if value is None or value == "":
        return None
    v = str(value).strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        # Naive timestamps are interpreted as server local time.
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def jdump(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, default=str)


def row_to_dict(row):
    return None if row is None else {k: row[k] for k in row.keys()}


def rows_to_list(rows):
    return [row_to_dict(r) for r in rows]


_ADDR_WORDS = {
    "STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN", "COURT": "CT",
    "PLACE": "PL", "BOULEVARD": "BLVD", "TERRACE": "TER", "CIRCLE": "CIR", "HIGHWAY": "HWY", "PARKWAY": "PKWY",
    "SQUARE": "SQ", "EXTENSION": "EXT", "HEIGHTS": "HTS", "MOUNT": "MT", "NORTH": "N", "SOUTH": "S", "EAST": "E",
    "WEST": "W", "APARTMENT": "APT", "SUITE": "STE", "ROUTE": "RT", "RTE": "RT",
}


def address_key(addr):
    """Normalized address for matching: '12 Barre Street, Apt 2' -> '12 BARRE ST APT 2'."""
    if not addr:
        return None
    import re
    words = re.sub(r"[^A-Z0-9 ]", " ", str(addr).upper()).split()
    words = [_ADDR_WORDS.get(w, w) for w in words if w not in ("#",)]
    return " ".join(words) or None


def plate_key(plate):
    """Normalized plate for matching: 'abc-123' -> 'ABC123'."""
    if not plate:
        return None
    import re
    return re.sub(r"[^A-Z0-9]", "", str(plate).upper()) or None
