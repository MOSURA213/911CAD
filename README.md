# CapitalCAD

A self-hosted computer-aided dispatch and call-logging system that keeps a police department running while its state or vendor CAD/RMS is offline. It also preserves every record so the data can be imported into the restored system or a replacement.

It was built to get an agency through an outage of several weeks (for example, the Valcour outage). The data model already carries an agency ID on every record, so the same codebase can grow into a regional or statewide system. See [docs/ROADMAP.md](docs/ROADMAP.md).

> **New here? Read [CapitalCAD-Start-Here.pdf](CapitalCAD-Start-Here.pdf)**, a plain-language guide for the whole department.
> **Installing on a server yourself?** Follow [CapitalCAD-Server-Setup-Guide.pdf](CapitalCAD-Server-Setup-Guide.pdf): install Python, then double-click `INSTALL-ON-SERVER.bat` and answer the questions.
>
> **To install securely, follow [docs/INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md)** (server, dispatcher PCs, MDTs, go-live checklist). **Read [docs/SECURITY_CJIS.md](docs/SECURITY_CJIS.md) before going live.** This system will hold criminal justice information. Your agency's CJIS obligations still apply during an outage. Coordinate with your agency's TAC and the state CJIS Systems Officer.

## What it does

| Area | Features |
|---|---|
| **Records management (RMS)** | Master records for **people** (identity, description, contact, license, aliases, scars/marks/tattoos), **places** (address, business name, keyholder) and **vehicles** (plate, VIN, description, owner). People on a call can be linked to their record, or a record created from them in one click, and likely matches are suggested. Addresses match their place record automatically, even when typed differently. **Caution flags** on people and vehicles and **premise hazards** on places (armed, protection order, dog, oxygen in use, Knox box and so on) show as a red banner on the call and a ⚠ on the board. Each record lists every call it was involved in. |
| **Work queue & field notes** | Each call can be **assigned** to one person (the primary). It's assigned automatically to the officer signed on to the first unit dispatched. Anyone, dispatchers included, can **Assign to me** on an open call or on a closed call nobody has; dispatch can assign anyone while the call is open, and supervisors can reassign at any time. **Writing a report or a field note on an unassigned call assigns it to you.** Anyone can write field notes (signed and time-stamped). Field notes and reports can be edited only by the person who wrote them — not a supervisor or admin — and every earlier version of a field note is kept and viewable (a database trigger saves it, so it can't be bypassed); notes can't be deleted. Closed calls go to the Inactive tab **and** the assignee's **Work queue** (count on the tab) until they click "Mark case notes complete". Supervisors can view anyone's queue or everyone's. |
| **Incident reports** | Officers write reports from a call in one click; the people, vehicles, location and case number carry over. Offenses use NIBRS codes plus the Vermont statute, and victims, suspects and witnesses are linked to person records. Only the person who started a report can edit it. Workflow: **draft → submitted → approved**, or **returned with a reason**. Submitted reports are locked; later information goes in permanent **supplements**. Supervisors can't approve their own reports. Clearance (arrest, exceptional, unfounded) is tracked. |
| **Arrests** | Arrest numbers (26MPD-A0001). Arrestee linked to their person record; charges with statute and NIBRS code; NIBRS arrest type and "armed with"; custody/release, bail, court date, citation number. Juveniles require a juvenile disposition. Linked to the report and the call. |
| **Property & evidence** | Item numbers (26MPD-E0001); NIBRS loss type and category, value, serial number, owner. **Chain of custody** (collected, checked out, checked in, transferred, released, disposed) is permanent and can't be edited. Disposal requires the method and authority. |
| **NIBRS** | Before a report can be submitted, CapitalCAD checks the FBI NIBRS rules (location type, weapon/force, victims, offenders, injury, relationship, property) and lists anything missing in plain language. Supervisors can export approved reports and Group B arrests as NIBRS-coded data for the state's incident-based reporting program. This is structured data for that program, not a certified submission file. |
| **Police, Fire and EMS** | Each call type and unit belongs to a department (PD / FD / EMS), and the board filters by department. Fire apparatus types (engine, ladder, tanker, rescue, chief) and ambulances (ALS/BLS) are built in. Ambulances get an **At hospital** status and time, and fire/EMS units have **In quarters**. EMS calls record patient count, chief complaint and destination hospital. Fire and EMS call types and dispositions are preloaded. |
| **Active911 paging** | Dispatching Fire or EMS units pages those crews through Active911 automatically, using Active911's Cadpage email format. There's also a manual "Page Fire / Page EMS" button for second alarms. Pages are sent in the background with retries, and every page is logged on the call. See [docs/ACTIVE911.md](docs/ACTIVE911.md). |
| **Fire / EMS call sheets** | Any call with Fire or EMS units has **Fire call sheet (PDF)** / **EMS call sheet (PDF)** buttons. They fill in the department's own Fire and EMS Call Sheet forms from the call (nature, agency, call origin, date and times, location, up to four units with all their times, and a summary with the narrative and disposition), ready to send to the fire department or ambulance service. The PDF stays a fillable form, so it can still be corrected. When the call closes, the filled sheet is also saved next to the call in the archive folder. |
| **Import interim paper forms** | The **Import** tab (admin, supervisor, records) reads the filled-in PDF call sheets used while Valcour was down: MPD Call Sheet, MPD Traffic Stop, Fire and EMS. Each file is checked and previewed first. Importing creates a closed call with its times, units, people, vehicles, case number and arrests, and keeps every box of the original form word-for-word in the call's narrative. The same file can't be imported twice. IT can also bulk-import a folder: `manage.py import-forms FOLDER --user NAME --commit`. |
| **Calls for service** | Calls numbered in the department format (`26MPD0001`, configurable). Call type and priority, source (911, phone, walk-in, officer-initiated, etc.), location with cross street and common place, caller info, summary. Case numbers on demand (`26MPD-00042`). Dispositions. Close and reopen (reopen needs a reason). |
| **Chronology** | Append-only narrative per call. Every unit status change, assignment, priority or type change, and close is time-stamped automatically. User notes can't be edited or deleted: corrections go in as new entries. |
| **Units** | Live status board: Available, Dispatched, En route, On scene, Transport, Busy, Out of service, Off duty. Per-call unit times (dispatched, en route, on scene, transport, cleared). Moving a unit to a new call clears it from the old one. Crew and officer sign-on. Full status history. |
| **Persons and vehicles** | Attach complainants, victims, suspects, witnesses, drivers and others (name, DOB, address, OLN, descriptors), plus vehicles (plate, state, year, make, model, color, VIN). Removed records are kept, flagged as deleted. |
| **Back-entry** | Enter calls from paper logs with their original received time, and correct unit times. Every correction is recorded. |
| **Search** | By call or case number, address, person name, plate, unit, call type, status, date range, or any narrative text. Prior calls at the same address show on each call. |
| **Multiple dispatchers** | Any number of dispatch consoles, desk PCs and MDTs work at once against one server, and every screen updates within about 3 seconds. If two people edit the same call's details at the same moment, the second person is told to reload instead of silently overwriting the first person's changes. Narrative entries and unit status changes never conflict. |
| **Network-drive archive** | Optionally keeps a copy of every call in a folder such as `I:\CAD\Calls`: a printable `.pdf`, a readable `.txt` and a complete `.json` file per call, plus a daily call log as `Daily\YYYY-MM-DD.pdf` and `.csv`. Supervisors can also download any day's PDF call log from the Export tab. Files are rewritten within about 30 seconds whenever a call changes. If the drive drops, dispatch keeps working and the copy catches up when the drive is back. |
| **Export** | One-click ZIP with every record as nested JSON plus one CSV per table, the schema, and a README for the vendor doing the import. See [docs/DATA_MIGRATION.md](docs/DATA_MIGRATION.md). |
| **Security** | Secure by default: HTTPS required, two-factor sign-in required, and only connections from your PD networks accepted. Role-based access, lockout, auto-disable of inactive accounts, rejection of common passwords, a 30-minute idle timeout, and a previous-logon notice. CSRF protection, strict CSP and security headers. |
| **Audit** | Every sign-in (including failures), every denied action, call view, search, change and export is logged. Each audit entry is hash-chained to the previous one, so tampering is detectable (`manage.py verify-audit`). Database triggers block edits and deletes of the audit log, narratives and calls. |
| **Resilience** | A single SQLite file in WAL mode. Automatic hourly backups (the last 96 are kept). Runs on Windows or Linux on any office PC. |

There are **no third-party dependencies**: Python 3.10+ standard library only, and no internet or CDN access is needed at runtime. This keeps installation fast, works on an isolated network, and leaves no outside supply chain to vet.

## Quick start

**Just one computer?** See [docs/SINGLE_PC.md](docs/SINGLE_PC.md): install Python, then double-click `start-cad.bat` (Windows) or `start-cad.command` (Mac). Guided setup runs the first time.

**Shared by several dispatchers:**

```bash
# 1. Install Python 3.10+ (Windows: python.org installer, check "Add to PATH")
# 2. Get this folder onto the server PC, then:
cp config.example.ini config.ini          # Windows: copy config.example.ini config.ini
#    edit config.ini: agency name, ORI, case prefix, TLS cert paths
python manage.py create-admin yourname    # prompts for a password
python manage.py serve                    # or double-click start-cad.bat on Windows
```

Then go to `https://<server-address>:8443` from any dispatch console, desk PC or MDT on the department network.

**First-time setup in the app (Admin tab):**
1. **Units**: add your unit or call-sign codes.
2. **Users**: create an account for each dispatcher, officer and supervisor with a temporary password. Users must change it, and enroll two-factor if `require_mfa = true`, at first sign-in.
3. **Call types / Dispositions**: a standard set is preloaded. Edit it to match your agency.

Full installation, TLS, backup and Windows-service instructions are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Daily use

- **F2** opens a new call. **Esc** closes the open call or dialog. **Ctrl+Enter** saves a narrative entry.
- Open a call, then use a unit's **DISP / ENR / ONS / TRN / AVL** buttons on the board. Status changes record their times on the call automatically.
- Officers sign on to their unit from the bar at the top of the screen. They can update their own status, add narrative, add persons and vehicles, create officer-initiated calls, and request case numbers.
- The **Board** shows only pending and active calls. Closed calls are on the **Inactive** tab: newest first, filtered by time (last 24 hours to all), department, call type or text, so an incoming shift can see everything that happened while they were off.
- The board refreshes automatically about every 3 seconds on every connected screen.
- **Print** on a call gives a clean printed call record.

## Roles

| Role | Can do |
|---|---|
| `dispatcher` | Create, edit and close calls; dispatch and change any unit; assign crews; correct times |
| `officer` | View; create calls; narrative; persons and vehicles; own-unit status; case numbers |
| `supervisor` | Everything a dispatcher can, plus reopen calls, manage units, view the audit log, export |
| `records` | Read-only view, search, export |
| `admin` | Everything, plus users, call types and dispositions |

## Commands

```
python manage.py serve                  run the server
python manage.py create-admin NAME      create an administrator
python manage.py reset-password NAME    set a temporary password
python manage.py unlock NAME            clear a lockout
python manage.py backup [PATH]          consistent database copy
python manage.py export [--from 2026-11-01] [--to 2026-12-31] [-o out.zip]
python manage.py set-next-number call N  continue numbering from Valcour's last number
python manage.py verify-audit           detect audit-log tampering
python manage.py import-forms PATH... --user NAME [--commit]
                                        import filled interim call sheet PDFs (check only, unless --commit)
python manage.py make-cert              show how to create a TLS certificate
```

## Tests

```bash
python -m unittest discover -s tests -v
```

## Project layout

```
cad/          server (Python standard library only)
  api.py      business logic and endpoints
  db.py       schema, transactions, hash-chained audit log
  auth.py     PBKDF2 passwords, TOTP, sessions
  server.py   HTTP(S) server, sessions, CSRF, headers, backups
static/       browser client (vanilla JS, no external resources)
docs/         deployment, security/CJIS, migration, roadmap
tests/        end-to-end API tests
```

## Demo / training page

Try it online: **https://mosurabeats.github.io/911CAD/** (fictional data, runs in your browser, saves nothing).
It is published from the `gh-pages` branch; to update it, rebuild `index.html` there with the command below plus `--standalone`.

`python demo/build_demo.py cad-demo.html` builds a single self-contained page with the real screens running against an in-browser stand-in server, a fictional agency and sample calls. Nothing is saved or sent anywhere. Use it to train dispatchers before go-live. Demo accounts: `dispatch`, `officer`, `sergeant`, `records`, `admin`, all with password `demo`; any 6 digits work as the two-factor code.
