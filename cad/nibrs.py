"""NIBRS reference codes, data-quality checks and a NIBRS-ready export.

The codes follow the FBI NIBRS Technical Specification. Before relying on the export for official reporting,
confirm the code lists and the submission format with the state's incident-based reporting program; this module
produces structured NIBRS data for that program or an RMS vendor to load. It is not a certified submission file.
"""
from datetime import date, datetime

# code: (description, group, crime against)
OFFENSES = {
    "09A": ("Murder & Nonnegligent Manslaughter", "A", "PERSON"),
    "09B": ("Negligent Manslaughter", "A", "PERSON"),
    "09C": ("Justifiable Homicide", "A", "PERSON"),
    "100": ("Kidnapping/Abduction", "A", "PERSON"),
    "11A": ("Rape", "A", "PERSON"),
    "11B": ("Sodomy", "A", "PERSON"),
    "11C": ("Sexual Assault With An Object", "A", "PERSON"),
    "11D": ("Fondling", "A", "PERSON"),
    "120": ("Robbery", "A", "PROPERTY"),
    "13A": ("Aggravated Assault", "A", "PERSON"),
    "13B": ("Simple Assault", "A", "PERSON"),
    "13C": ("Intimidation", "A", "PERSON"),
    "200": ("Arson", "A", "PROPERTY"),
    "210": ("Extortion/Blackmail", "A", "PROPERTY"),
    "220": ("Burglary/Breaking & Entering", "A", "PROPERTY"),
    "23A": ("Pocket-picking", "A", "PROPERTY"),
    "23B": ("Purse-snatching", "A", "PROPERTY"),
    "23C": ("Shoplifting", "A", "PROPERTY"),
    "23D": ("Theft From Building", "A", "PROPERTY"),
    "23E": ("Theft From Coin-Operated Machine or Device", "A", "PROPERTY"),
    "23F": ("Theft From Motor Vehicle", "A", "PROPERTY"),
    "23G": ("Theft of Motor Vehicle Parts or Accessories", "A", "PROPERTY"),
    "23H": ("All Other Larceny", "A", "PROPERTY"),
    "240": ("Motor Vehicle Theft", "A", "PROPERTY"),
    "250": ("Counterfeiting/Forgery", "A", "PROPERTY"),
    "26A": ("False Pretenses/Swindle/Confidence Game", "A", "PROPERTY"),
    "26B": ("Credit Card/Automated Teller Machine Fraud", "A", "PROPERTY"),
    "26C": ("Impersonation", "A", "PROPERTY"),
    "26D": ("Welfare Fraud", "A", "PROPERTY"),
    "26E": ("Wire Fraud", "A", "PROPERTY"),
    "26F": ("Identity Theft", "A", "PROPERTY"),
    "26G": ("Hacking/Computer Invasion", "A", "PROPERTY"),
    "270": ("Embezzlement", "A", "PROPERTY"),
    "280": ("Stolen Property Offenses", "A", "PROPERTY"),
    "290": ("Destruction/Damage/Vandalism of Property", "A", "PROPERTY"),
    "35A": ("Drug/Narcotic Violations", "A", "SOCIETY"),
    "35B": ("Drug Equipment Violations", "A", "SOCIETY"),
    "36A": ("Incest", "A", "PERSON"),
    "36B": ("Statutory Rape", "A", "PERSON"),
    "370": ("Pornography/Obscene Material", "A", "SOCIETY"),
    "39A": ("Betting/Wagering", "A", "SOCIETY"),
    "39B": ("Operating/Promoting/Assisting Gambling", "A", "SOCIETY"),
    "39C": ("Gambling Equipment Violations", "A", "SOCIETY"),
    "39D": ("Sports Tampering", "A", "SOCIETY"),
    "40A": ("Prostitution", "A", "SOCIETY"),
    "40B": ("Assisting or Promoting Prostitution", "A", "SOCIETY"),
    "40C": ("Purchasing Prostitution", "A", "SOCIETY"),
    "510": ("Bribery", "A", "PROPERTY"),
    "520": ("Weapon Law Violations", "A", "SOCIETY"),
    "64A": ("Human Trafficking, Commercial Sex Acts", "A", "PERSON"),
    "64B": ("Human Trafficking, Involuntary Servitude", "A", "PERSON"),
    "720": ("Animal Cruelty", "A", "SOCIETY"),
    "90B": ("Curfew/Loitering/Vagrancy Violations", "B", "SOCIETY"),
    "90C": ("Disorderly Conduct", "B", "SOCIETY"),
    "90D": ("Driving Under the Influence", "B", "SOCIETY"),
    "90F": ("Family Offenses, Nonviolent", "B", "SOCIETY"),
    "90G": ("Liquor Law Violations", "B", "SOCIETY"),
    "90J": ("Trespass of Real Property", "B", "SOCIETY"),
    "90Z": ("All Other Offenses", "B", "SOCIETY"),
}

LOCATION_TYPES = {
    "01": "Air/Bus/Train Terminal", "02": "Bank/Savings and Loan", "03": "Bar/Nightclub",
    "04": "Church/Synagogue/Temple/Mosque", "05": "Commercial/Office Building", "06": "Construction Site",
    "07": "Convenience Store", "08": "Department/Discount Store", "09": "Drug Store/Doctor's Office/Hospital",
    "10": "Field/Woods", "11": "Government/Public Building", "12": "Grocery/Supermarket",
    "13": "Highway/Road/Alley/Street/Sidewalk", "14": "Hotel/Motel/Etc.", "15": "Jail/Prison/Corrections Facility",
    "16": "Lake/Waterway/Beach", "17": "Liquor Store", "18": "Parking/Drop Lot/Garage", "19": "Rental Storage Facility",
    "20": "Residence/Home", "21": "Restaurant", "23": "Service/Gas Station", "24": "Specialty Store",
    "25": "Other/Unknown", "37": "Abandoned/Condemned Structure", "38": "Amusement Park",
    "39": "Arena/Stadium/Fairgrounds/Coliseum", "40": "ATM Separate from Bank", "41": "Auto Dealership New/Used",
    "42": "Camp/Campground", "44": "Daycare Facility", "45": "Dock/Wharf/Freight/Modal Terminal",
    "46": "Farm Facility", "47": "Gambling Facility/Casino/Race Track", "48": "Industrial Site",
    "49": "Military Installation", "50": "Park/Playground", "51": "Rest Area", "52": "School-College/University",
    "53": "School-Elementary/Secondary", "54": "Shelter-Mission/Homeless", "55": "Shopping Mall",
    "56": "Tribal Lands", "57": "Community Center", "58": "Cyberspace",
}

WEAPONS = {
    "11": "Firearm (type not stated)", "12": "Handgun", "13": "Rifle", "14": "Shotgun", "15": "Other Firearm",
    "20": "Knife/Cutting Instrument", "30": "Blunt Object", "35": "Motor Vehicle/Vessel",
    "40": "Personal Weapons (hands, feet, teeth)", "50": "Poison", "60": "Explosives", "65": "Fire/Incendiary Device",
    "70": "Drugs/Narcotics/Sleeping Pills", "85": "Asphyxiation", "90": "Other", "95": "Unknown", "99": "None",
}

VICTIM_TYPES = {"I": "Individual", "L": "Law Enforcement Officer", "B": "Business", "F": "Financial Institution",
                "G": "Government", "R": "Religious Organization", "S": "Society/Public", "O": "Other", "U": "Unknown"}

INJURIES = {"N": "None", "M": "Apparent Minor Injury", "B": "Apparent Broken Bones", "I": "Possible Internal Injury",
            "L": "Severe Laceration", "O": "Other Major Injury", "T": "Loss of Teeth", "U": "Unconsciousness"}

RELATIONSHIPS = {
    "SE": "Spouse", "CS": "Common-Law Spouse", "PA": "Parent", "SB": "Sibling", "CH": "Child",
    "GP": "Grandparent", "GC": "Grandchild", "IL": "In-law", "SP": "Stepparent", "SC": "Stepchild",
    "SS": "Stepsibling", "OF": "Other Family Member", "AQ": "Acquaintance", "FR": "Friend", "NE": "Neighbor",
    "BE": "Babysittee", "BG": "Boyfriend/Girlfriend", "CF": "Child of Boyfriend/Girlfriend", "XS": "Ex-Spouse",
    "EE": "Employee", "ER": "Employer", "OK": "Otherwise Known", "RU": "Relationship Unknown", "ST": "Stranger",
    "VO": "Victim Was Offender",
}

LOSS_TYPES = {"1": "None", "2": "Burned", "3": "Counterfeited/Forged", "4": "Destroyed/Damaged/Vandalized",
              "5": "Recovered", "6": "Seized", "7": "Stolen/Etc.", "8": "Unknown"}

PROPERTY_CATEGORIES = {
    "01": "Aircraft", "02": "Alcohol", "03": "Automobiles", "04": "Bicycles", "05": "Buses", "06": "Clothes/Furs",
    "07": "Computer Hardware/Software", "08": "Consumable Goods", "09": "Credit/Debit Cards", "10": "Drugs/Narcotics",
    "11": "Drug/Narcotic Equipment", "12": "Farm Equipment", "13": "Firearms", "14": "Gambling Equipment",
    "15": "Heavy Construction/Industrial Equipment", "16": "Household Goods", "17": "Jewelry/Precious Metals",
    "18": "Livestock", "19": "Merchandise", "20": "Money", "21": "Negotiable Instruments",
    "22": "Nonnegotiable Instruments", "23": "Office-type Equipment", "24": "Other Motor Vehicles",
    "25": "Purses/Handbags/Wallets", "26": "Radios/TVs/VCRs", "27": "Recordings - Audio/Visual",
    "28": "Recreational Vehicles", "29": "Structures - Single Occupancy Dwellings", "30": "Structures - Other Dwellings",
    "31": "Structures - Other Commercial/Business", "32": "Structures - Industrial/Manufacturing",
    "33": "Structures - Public/Community", "34": "Structures - Storage", "35": "Structures - Other", "36": "Tools",
    "37": "Trucks", "38": "Vehicle Parts/Accessories", "39": "Watercraft", "41": "Aircraft Parts/Accessories",
    "42": "Artistic Supplies/Accessories", "43": "Building Materials", "44": "Camping/Hunting/Fishing Equipment",
    "45": "Chemicals", "46": "Collections/Collectibles", "47": "Crops", "48": "Documents/Personal or Business",
    "49": "Explosives", "59": "Firearm Accessories", "64": "Fuel", "65": "Identity Documents",
    "66": "Identity - Intangible", "67": "Law Enforcement Equipment", "68": "Lawn/Yard/Garden Equipment",
    "69": "Logging Equipment", "70": "Medical/Medical Lab Equipment", "71": "Metals, Non-Precious",
    "72": "Musical Instruments", "73": "Pets", "74": "Photographic/Optical Equipment",
    "75": "Portable Electronic Communications", "76": "Recreational/Sports Equipment", "77": "Other",
    "78": "Trailers", "79": "Watercraft Equipment/Parts/Accessories", "80": "Weapons - Other", "88": "Pending Inventory",
}

ARREST_TYPES = {"O": "On-View Arrest", "S": "Summoned/Cited", "T": "Taken Into Custody (warrant/previous incident)"}
ARMED_WITH = {"01": "Unarmed", **{k: v for k, v in WEAPONS.items() if k in ("11", "12", "13", "14", "15", "20", "30", "35",
                                                                         "40", "60", "65", "90")}}
EXCEPTIONAL = {"A": "Death of Offender", "B": "Prosecution Declined", "C": "In Custody of Other Jurisdiction",
               "D": "Victim Refused to Cooperate", "E": "Juvenile/No Custody"}
RACES = {"W": "White", "B": "Black or African American", "I": "American Indian or Alaska Native", "A": "Asian",
         "P": "Native Hawaiian or Other Pacific Islander", "U": "Unknown"}

WEAPON_REQUIRED = {"09A", "09B", "09C", "100", "11A", "11B", "11C", "11D", "120", "13A", "13B", "210", "520", "64A", "64B"}
INJURY_REQUIRED = {"100", "11A", "11B", "11C", "11D", "120", "13A", "13B", "210", "64A", "64B"}
PROPERTY_REQUIRED = {code for code, (_d, g, against) in OFFENSES.items() if g == "A" and against == "PROPERTY"} | {"35A"}


def reference():
    return {
        "nibrs_offenses": [{"code": k, "description": d, "group": g, "against": a} for k, (d, g, a) in OFFENSES.items()],
        "nibrs_locations": LOCATION_TYPES, "nibrs_weapons": WEAPONS, "nibrs_victim_types": VICTIM_TYPES,
        "nibrs_injuries": INJURIES, "nibrs_relationships": RELATIONSHIPS, "nibrs_loss_types": LOSS_TYPES,
        "nibrs_property_categories": PROPERTY_CATEGORIES, "nibrs_arrest_types": ARREST_TYPES,
        "nibrs_armed_with": ARMED_WITH, "nibrs_exceptional": EXCEPTIONAL, "nibrs_races": RACES,
    }


def age_on(dob, when):
    if not dob or not when:
        return None
    try:
        b = date.fromisoformat(dob)
        w = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone().date()
    except ValueError:
        return None
    return w.year - b.year - ((w.month, w.day) < (b.month, b.day))


def race_code(text):
    t = (text or "").strip().upper()
    return t if t in RACES else (t[:1] if t[:1] in RACES else "U")


def sex_code(text):
    t = (text or "").strip().upper()[:1]
    return t if t in ("M", "F") else "U"


def validate(c, report_id):
    """Return a list of NIBRS data-quality problems for a report (empty list = OK)."""
    r = c.execute("SELECT * FROM rpt_reports WHERE id=?", (report_id,)).fetchone()
    offenses = c.execute("SELECT * FROM rpt_offenses WHERE report_id=? ORDER BY id", (report_id,)).fetchall()
    people = c.execute("SELECT * FROM rpt_persons WHERE report_id=?", (report_id,)).fetchall()
    property_ = c.execute("SELECT * FROM rpt_property WHERE report_id=?", (report_id,)).fetchall()
    problems = []
    group_a = [o for o in offenses if OFFENSES.get(o["offense_code"], ("", "B"))[1] == "A"]
    if r["clearance"] == "EXCEPTIONAL" and not r["exceptional_code"]:
        problems.append("Exceptional clearance needs a reason.")
    if not group_a:
        return problems
    if not r["occurred_from"]:
        problems.append("Enter when the incident occurred (occurred from).")
    for o in group_a:
        code = o["offense_code"]
        name = f"{code} {OFFENSES[code][0]}"
        if not o["location_type"]:
            problems.append(f"{name}: choose a location type.")
        if o["attempted"] not in ("A", "C"):
            problems.append(f"{name}: mark attempted or completed.")
        if code in WEAPON_REQUIRED and not (o["weapons"] or "").strip():
            problems.append(f"{name}: enter the weapon/force used (use 99 None or 95 Unknown if that applies).")
        if code in PROPERTY_REQUIRED and not property_:
            problems.append(f"{name}: add the property involved (stolen, damaged, seized, etc.).")
    victims = [p for p in people if p["role"] == "VICTIM"]
    offenders = [p for p in people if p["role"] in ("SUSPECT", "OFFENDER", "ARRESTEE")]
    if not victims:
        problems.append("Add at least one victim (for crimes against society, add a Society/Public victim).")
    if not offenders and not r["offender_unknown"]:
        problems.append("Add at least one suspect/offender, or tick 'offender unknown'.")
    against_person = any(OFFENSES[o["offense_code"]][2] == "PERSON" for o in group_a)
    injury_needed = any(o["offense_code"] in INJURY_REQUIRED for o in group_a)
    for v in victims:
        label = v["victim_name"] or f"victim #{v['id']}"
        if not v["victim_type"]:
            problems.append(f"{label}: choose a victim type.")
            continue
        if v["victim_type"] in ("I", "L"):
            if not v["rms_person_id"]:
                problems.append(f"{label}: an individual victim must be linked to a person record.")
            if injury_needed and not v["injury"]:
                problems.append(f"{label}: enter the injury (N = None if none).")
            if against_person and (offenders or not r["offender_unknown"]) and not v["relationship"]:
                problems.append(f"{label}: enter the victim's relationship to the offender (RU if unknown).")
        elif against_person and all(OFFENSES[o["offense_code"]][2] == "PERSON" for o in group_a):
            problems.append(f"{label}: victims of crimes against persons must be individuals or officers.")
    for p in property_:
        if not p["loss_type"]:
            problems.append(f"Property {p['item_number']}: choose a loss type (stolen, damaged, recovered, seized...).")
        if not p["category"]:
            problems.append(f"Property {p['item_number']}: choose a property category.")
    return problems


def build_export(c, agency_id, date_from=None, date_to=None):
    """NIBRS-ready data for approved reports (Group A incidents) and Group B arrests in a date range."""
    where, args = ["r.agency_id=?", "r.status='APPROVED'"], [agency_id]
    if date_from:
        where.append("r.occurred_from>=?")
        args.append(date_from)
    if date_to:
        where.append("r.occurred_from<=?")
        args.append(date_to)
    incidents = []
    for r in c.execute(f"SELECT r.* FROM rpt_reports r WHERE {' AND '.join(where)} ORDER BY r.occurred_from", args):
        offs = [o for o in c.execute("SELECT * FROM rpt_offenses WHERE report_id=? ORDER BY id", (r["id"],))
                if OFFENSES.get(o["offense_code"], ("", "B"))[1] == "A"]
        if not offs:
            continue
        when = r["occurred_from"]
        local = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone() if when else None
        people = c.execute("SELECT x.*, p.dob, p.sex, p.race FROM rpt_persons x LEFT JOIN rms_persons p"
                           " ON p.id = x.rms_person_id WHERE x.report_id=? ORDER BY x.id", (r["id"],)).fetchall()
        offenders = [p for p in people if p["role"] in ("SUSPECT", "OFFENDER", "ARRESTEE")]
        off_seq = {p["id"]: i + 1 for i, p in enumerate(offenders)}
        inc = {
            "incident_number": r["report_number"], "incident_date": local.strftime("%Y%m%d") if local else None,
            "incident_hour": local.strftime("%H") if local else None,
            "cleared_exceptionally": r["exceptional_code"] if r["clearance"] == "EXCEPTIONAL" else "N",
            "exceptional_clearance_date": (r["cleared_at"] or "")[:10].replace("-", "") or None,
            "offenses": [{"code": o["offense_code"], "attempted_completed": o["attempted"],
                          "location_type": o["location_type"],
                          "weapons": [w for w in (o["weapons"] or "").split(",") if w][:3],
                          "statute": o["statute"]} for o in offs],
            "property": [{"loss_type": p["loss_type"], "description_code": p["category"], "value": p["value"],
                          "quantity": p["quantity"], "date_recovered": (p["recovered_at"] or "")[:10].replace("-", "") or None}
                         for p in c.execute("SELECT * FROM rpt_property WHERE report_id=? ORDER BY id", (r["id"],))],
            "victims": [], "offenders": [], "arrestees": [],
        }
        for i, v in enumerate([p for p in people if p["role"] == "VICTIM"], 1):
            inc["victims"].append({
                "seq": i, "type": v["victim_type"], "offense_codes": [o["offense_code"] for o in offs],
                "age": age_on(v["dob"], when) if v["victim_type"] in ("I", "L") else None,
                "sex": sex_code(v["sex"]) if v["victim_type"] in ("I", "L") else None,
                "race": race_code(v["race"]) if v["victim_type"] in ("I", "L") else None,
                "injury": v["injury"],
                "relationships": [{"offender_seq": n, "code": v["relationship"]} for n in off_seq.values()]
                if v["relationship"] else [],
            })
        if not offenders and r["offender_unknown"]:
            inc["offenders"].append({"seq": 0, "age": None, "sex": None, "race": None})
        for p in offenders:
            inc["offenders"].append({"seq": off_seq[p["id"]], "age": age_on(p["dob"], when), "sex": sex_code(p["sex"]),
                                     "race": race_code(p["race"])})
        for i, a in enumerate(c.execute(
                "SELECT a.*, p.dob, p.sex, p.race FROM rpt_arrests a JOIN rms_persons p ON p.id = a.rms_person_id"
                " WHERE a.report_id=? ORDER BY a.arrested_at", (r["id"],)), 1):
            charge = c.execute("SELECT offense_code FROM rpt_charges WHERE arrest_id=? AND offense_code IS NOT NULL"
                               " ORDER BY id LIMIT 1", (a["id"],)).fetchone()
            inc["arrestees"].append({"seq": i, "arrest_number": a["arrest_number"],
                                     "arrest_date": (a["arrested_at"] or "")[:10].replace("-", ""),
                                     "arrest_type": a["arrest_type"], "armed_with": a["armed_with"],
                                     "age": age_on(a["dob"], a["arrested_at"]), "sex": sex_code(a["sex"]),
                                     "race": race_code(a["race"]), "charge_code": charge[0] if charge else None,
                                     "juvenile_disposition": a["juvenile_disposition"]})
        incidents.append(inc)
    group_b = []
    aw, aa = ["a.agency_id=?"], [agency_id]
    if date_from:
        aw.append("a.arrested_at>=?")
        aa.append(date_from)
    if date_to:
        aw.append("a.arrested_at<=?")
        aa.append(date_to)
    for a in c.execute(f"SELECT a.*, p.dob, p.sex, p.race FROM rpt_arrests a JOIN rms_persons p ON p.id = a.rms_person_id"
                       f" WHERE {' AND '.join(aw)} ORDER BY a.arrested_at", aa):
        codes = [r[0] for r in c.execute("SELECT offense_code FROM rpt_charges WHERE arrest_id=? AND offense_code IS NOT NULL",
                                         (a["id"],))]
        if codes and all(OFFENSES.get(x, ("", "B"))[1] == "B" for x in codes):
            group_b.append({"arrest_number": a["arrest_number"], "arrest_date": (a["arrested_at"] or "")[:10].replace("-", ""),
                            "arrest_type": a["arrest_type"], "armed_with": a["armed_with"], "charge_code": codes[0],
                            "age": age_on(a["dob"], a["arrested_at"]), "sex": sex_code(a["sex"]), "race": race_code(a["race"]),
                            "juvenile_disposition": a["juvenile_disposition"]})
    return {"group_a_incidents": incidents, "group_b_arrests": group_b}
