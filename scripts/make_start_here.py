# Rebuilds CapitalCAD-Start-Here.pdf. Needs the reportlab package and DejaVu fonts (only for this guide;
# the CapitalCAD program itself has no dependencies).  Usage: python3 scripts/make_start_here.py CapitalCAD-Start-Here.pdf
"""Builds 'CapitalCAD - Start Here', a plain-language guide for the whole department."""
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

F = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("Sans", F + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Sans-Bold", F + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Mono", F + "DejaVuSansMono.ttf"))
pdfmetrics.registerFont(TTFont("Mono-Bold", F + "DejaVuSansMono-Bold.ttf"))
from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402
registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans", boldItalic="Sans-Bold")

NAVY = colors.HexColor("#14213d")
BLUE = colors.HexColor("#1f5fbf")
MUTED = colors.HexColor("#4f5b6b")
LINE = colors.HexColor("#cfd6e0")
TINT = colors.HexColor("#eef3fb")
AMBER = colors.HexColor("#fff4da")
AMBER_EDGE = colors.HexColor("#c98a00")
FIRE = colors.HexColor("#c2410c")
EMS = colors.HexColor("#0f7c73")

body = ParagraphStyle("body", fontName="Sans", fontSize=10, leading=14, textColor=NAVY, spaceAfter=6)
small = ParagraphStyle("small", parent=body, fontSize=9, leading=12.5, textColor=MUTED)
h1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=17, leading=22, textColor=NAVY, spaceBefore=6, spaceAfter=8)
h2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=12, leading=16, textColor=BLUE, spaceBefore=10, spaceAfter=4)
cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=12, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Sans-Bold")
bullet = ParagraphStyle("bullet", parent=body, leftIndent=16, bulletIndent=4, spaceAfter=3)
check = ParagraphStyle("check", parent=body, leftIndent=20, bulletIndent=2, spaceAfter=4, bulletFontName="Sans")

DEMO_URL = "https://mosurabeats.github.io/911CAD/"
COVER_LINE = "Start here  ·  a plain-language guide for the department"
HEADER_TITLE = "Start here"


def P(t, s=body):
    return Paragraph(t, s)


def bullets(items, style=bullet, mark="•"):
    return [Paragraph(t, style, bulletText=mark) for t in items]


def checks(items):
    return bullets(items, check, "☐")


def box(flowables, bg=TINT, edge=None, pad=10):
    t = Table([[flowables]], colWidths=[6.9 * inch])
    st = [("BACKGROUND", (0, 0), (-1, -1), bg), ("LEFTPADDING", (0, 0), (-1, -1), pad),
          ("RIGHTPADDING", (0, 0), (-1, -1), pad), ("TOPPADDING", (0, 0), (-1, -1), pad - 2),
          ("BOTTOMPADDING", (0, 0), (-1, -1), pad - 2)]
    if edge:
        st.append(("LINEBEFORE", (0, 0), (0, -1), 4, edge))
    t.setStyle(TableStyle(st))
    return t


def table(rows, widths, header=True):
    data = [[P(c, cellb if (header and r == 0) or (ci == 0) else cell) for ci, c in enumerate(row)]
            for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
          ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), TINT))
    t.setStyle(TableStyle(st))
    return t


class Diagram(Flowable):
    """How CapitalCAD fits together: one server, everyone connects with a browser, copies go out."""
    W, H = 6.9 * inch, 2.3 * inch

    def wrap(self, aw, ah):
        return self.W, self.H

    def rbox(self, x, y, w, h, title, sub, fill, stroke, title_color=NAVY):
        c = self.canv
        c.setFillColor(fill)
        c.setStrokeColor(stroke)
        c.setLineWidth(1.2)
        c.roundRect(x, y, w, h, 7, stroke=1, fill=1)
        c.setFillColor(title_color)
        c.setFont("Sans-Bold", 10)
        c.drawCentredString(x + w / 2, y + h - 17, title)
        c.setFont("Sans", 8.2)
        c.setFillColor(MUTED)
        for i, line in enumerate(sub):
            c.drawCentredString(x + w / 2, y + h - 31 - i * 11, line)

    def arrow(self, x1, y1, x2, y2, label=None):
        c = self.canv
        c.setStrokeColor(MUTED)
        c.setFillColor(MUTED)
        c.setLineWidth(1.1)
        c.line(x1, y1, x2, y2)
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        s = 6
        p = c.beginPath()
        p.moveTo(x2, y2)
        p.lineTo(x2 - s * math.cos(a - 0.45), y2 - s * math.sin(a - 0.45))
        p.lineTo(x2 - s * math.cos(a + 0.45), y2 - s * math.sin(a + 0.45))
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        if label:
            c.setFont("Sans", 7.8)
            c.drawCentredString((x1 + x2) / 2, (y1 + y2) / 2 + 4, label)

    def draw(self):
        lw, bh = 1.75 * inch, 0.62 * inch
        ys = [self.H - bh - 2, self.H - 2 * bh - 14, self.H - 3 * bh - 26]
        left = [("Dispatch computers", ["just a web browser"]),
                ("Desk computers", ["supervisors, records"]),
                ("MDTs in cars & rigs", ["through the agency VPN"])]
        for (t, s), y in zip(left, ys):
            self.rbox(0, y, lw, bh, t, s, colors.white, LINE)
        sx, sw, sh = 2.55 * inch, 1.8 * inch, 1.55 * inch
        sy = (self.H - sh) / 2
        self.rbox(sx, sy, sw, sh, "CapitalCAD server", ["one locked-down computer", "in a secure room", "",
                                                           "keeps the records", "+ hourly backups"],
                  TINT, BLUE, BLUE)
        for y in ys:
            self.arrow(lw + 2, y + bh / 2, sx - 3, sy + sh / 2 + (y + bh / 2 - (sy + sh / 2)) * 0.35)
        rx, rw = 5.15 * inch, 1.75 * inch
        right = [("I: drive copy", ["a PDF of every call", "+ daily call log"], NAVY),
                 ("Active911 pages", ["Fire & EMS crews' phones"], FIRE)]
        rys = [sy + sh - bh + 8, sy - 8]
        for (t, s, col), y in zip(right, rys):
            self.rbox(rx, y, rw, bh, t, s, colors.white, LINE, col)
            self.arrow(sx + sw + 3, sy + sh / 2 + (y + bh / 2 - (sy + sh / 2)) * 0.35, rx - 3, y + bh / 2)


def on_page(c, doc):
    c.saveState()
    w, h = letter
    if doc.page == 1:
        c.setFillColor(NAVY)
        c.rect(0, h - 1.55 * inch, w, 1.55 * inch, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Sans-Bold", 30)
        c.drawString(0.8 * inch, h - 0.82 * inch, "CapitalCAD")
        c.setFont("Sans", 13)
        c.drawString(0.8 * inch, h - 1.17 * inch, COVER_LINE)
        c.setFillColor(colors.HexColor("#9fb6dc"))
        c.setFont("Sans", 9)
        c.drawRightString(w - 0.8 * inch, h - 1.17 * inch, "Police  ·  Fire  ·  EMS")
    else:
        c.setFillColor(NAVY)
        c.setFont("Sans-Bold", 9)
        c.drawString(0.8 * inch, h - 0.5 * inch, "CapitalCAD")
        c.setFillColor(MUTED)
        c.setFont("Sans", 9)
        c.drawString(0.8 * inch + 62, h - 0.5 * inch, HEADER_TITLE)
        c.setStrokeColor(LINE)
        c.line(0.8 * inch, h - 0.58 * inch, w - 0.8 * inch, h - 0.58 * inch)
    c.setFillColor(MUTED)
    c.setFont("Sans", 8)
    c.drawString(0.8 * inch, 0.5 * inch, "The real CapitalCAD holds criminal justice information. Keep printouts and exports secure.")
    c.drawRightString(w - 0.8 * inch, 0.5 * inch, f"Page {doc.page}")
    c.restoreState()


def build(out):
    doc = SimpleDocTemplate(out, pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch,
                            topMargin=0.85 * inch, bottomMargin=0.8 * inch, title="CapitalCAD - Start Here",
                            author="CapitalCAD", subject="Plain-language guide")
    s = [Spacer(1, 0.85 * inch)]

    # ---- 1. What it is
    s += [P("What is CapitalCAD?", h1),
          P("CapitalCAD is a temporary dispatch system that keeps the department running while the state "
            "system, <b>Valcour</b>, is offline. Dispatchers use it to log every call, send units and track where "
            "everyone is. When Valcour returns, every record can be handed back so nothing from the outage is lost."),
          P("What it does", h2)]
    s += bullets([
        "<b>Logs every call</b>: call number (like 26MPD4512), type, priority, location, caller, and a time-stamped "
        "history of everything that happens on the call.",
        "<b>Tracks every unit</b>: dispatched, en route, on scene, transporting, at hospital, available, with the "
        "times saved automatically.",
        "<b>Handles Police, Fire and EMS</b>, and can page Fire and EMS crews' phones through <b>Active911</b> "
        "when they're dispatched.",
        "<b>Keeps records of people, places and vehicles</b>, with every call they were part of. Cautions on file, "
        "like a protection order or a dangerous dog at an address, pop up in red on the call automatically.",
        "<b>Reports, arrests and evidence</b>: officers write reports from the call, supervisors approve them, "
        "and evidence has a permanent chain of custody. Crime data comes out in the FBI's NIBRS format.",
        "<b>Keeps paperwork for you</b>: a PDF of every call and a daily call log are saved to the I: drive "
        "automatically.",
    ])

    # ---- 2. Try it
    s += [P("Try it now: practice version", h2),
          box([P("Open this website on any computer or phone:", cellb),
               P(f'<font name="Mono-Bold" size="11" color="#1f5fbf">{DEMO_URL}</font>', cell),
               Spacer(1, 6),
               P("Sign in as <b>dispatch</b>, <b>officer</b>, <b>sergeant</b>, <b>records</b> or <b>admin</b>. "
                 "The password is <b>demo</b>. When it asks for a code, type any 6 numbers.", cell),
               Spacer(1, 4),
               P("It is a practice copy with a made-up department and made-up calls. Nothing you do is saved, "
                 "and reloading the page starts over. <b>Please don't type real names, plates or addresses into "
                 "it.</b>", cell)]),
          Spacer(1, 6), P("Five things to try:", cellb)]
    s += bullets([
        "Press <b>F2</b> to start a new call. Pick a call type, type an address, tick a unit, then click "
        "<b>Create call</b>.",
        "On the right-hand unit list, click <b>ENR</b> (en route), <b>ONS</b> (on scene), then <b>AVL</b> "
        "(available). Watch the times fill in on the call.",
        "Open the <b>WELFARE</b> call: the red banner warns that oxygen is in use at that address. Then click "
        "<b>Records</b> at the top to browse people, places and vehicles.",
        "Sign out and sign back in as <b>officer</b> to see what an officer sees in the car.",
    ])
    s.append(PageBreak())

    # ---- 3. How it works
    s += [P("How it fits together", h1),
          P("CapitalCAD runs on <b>one</b> secure computer (the server). Everyone else simply opens it in a web "
            "browser, so there is nothing to install on dispatch computers or in the cars. Everyone sees the same "
            "live board, updated every few seconds."),
          Spacer(1, 6), Diagram(), Spacer(1, 8),
          P("If the I: drive or the internet hiccups, dispatching keeps working. The copies and pages catch up "
            "on their own when the connection is back.", small)]

    # ---- 4. Who does what
    s += [P("Who does what", h2),
          table([["Who", "Their part"],
                 ["Chief / command", "Decides to use CapitalCAD during the outage. Asks the agency's CJIS "
                                     "coordinator to review it before it goes live."],
                 ["IT", "Sets up the server and the secure connection, links the I: drive and Active911, and "
                        "handles backups and updates. Everything they need is in <b>START-HERE-IT.txt</b>."],
                 ["CAD administrator", "Adds units and user accounts, adjusts call types, unlocks accounts and "
                                       "reviews the activity log weekly. Guide: <b>ADMIN-GUIDE.txt</b>."],
                 ["Records staff", "Keep people, place and vehicle records accurate, manage evidence, and run the "
                                   "monthly NIBRS crime data export."],
                 ["Supervisors", "Approve reports or return them with a reason. Can't approve their own."],
                 ["Dispatchers", "Take and run calls, dispatch units, keep the narrative up to date."],
                 ["Officers, firefighters, EMS", "Sign in on the MDT, update their own unit's status, add notes, "
                                                 "and get Active911 pages on their phones."]],
                [1.65 * inch, 5.25 * inch]),
          Spacer(1, 8),
          box([P("<b>Your CapitalCAD contact:</b>  Name ______________________________________", cell), Spacer(1, 8),
               P("Phone  _______________________    Email  _______________________________", cell)],
              bg=AMBER, edge=AMBER_EDGE, pad=9)]

    s.append(PageBreak())

    # ---- 5. Getting ready
    s += [KeepTogether([P("Getting ready: checklist", h1)] + checks([
        "Give IT the <b>CapitalCAD-complete.zip</b> package (by USB or a shared drive, because email often "
        "blocks it).",
        "Find the <b>last call number Valcour issued</b> this year, so CapitalCAD carries on from the next "
        "one and numbers never repeat.",
        "Choose the <b>CAD administrator</b>.",
        "For Fire/EMS paging: get each agency's <b>Active911 alert email address</b> (from their Active911 "
        "account) and give it to IT.",
        "Have the agency's <b>CJIS coordinator</b> review the plan (IT has the details).",
        "Hold a <b>30-minute practice session</b> with the practice website above before the first real call.",
    ]))]

    # ---- 6. Day one cheat sheet
    s += [P("Day one: dispatcher cheat sheet", h2),
          table([["To do this", "Do this"],
                 ["Start a new call", "Press <b>F2</b>. Pick the call type, enter the location and caller, tick "
                                      "units to send, then <b>Create call</b>."],
                 ["Change a unit's status", "Open the call, then use the unit's buttons: <b>DISP</b> dispatched · "
                                            "<b>ENR</b> en route · <b>ONS</b> on scene · <b>TRN</b> transporting · "
                                            "<b>HOSP</b> at hospital · <b>AVL</b> available · <b>QTRS</b> in quarters."],
                 ["Add to the narrative", "Type in the narrative box on the call and press <b>Ctrl+Enter</b>. "
                                          "Entries can't be edited later, so add a new entry to correct one."],
                 ["Get a case number", "Click <b>Get case #</b> at the top of the call."],
                 ["Page Fire or EMS again", "Click <b>Page Fire</b> or <b>Page EMS</b> on the call (for example "
                                            "for a second alarm)."],
                 ["Close a call", "Pick a disposition at the bottom of the call and click <b>Close call</b>. Units "
                                  "still on it are cleared automatically."],
                 ["Fire / EMS call sheet", "On the finished call click <b>Fire call sheet (PDF)</b> or <b>EMS call "
                                           "sheet (PDF)</b>: their usual sheet, already filled in."],
                 ["Find an old call", "<b>Inactive</b> lists closed calls, newest first. <b>Search</b> finds any call by name, plate, address or unit."],
                 ["Look up a person, place or vehicle", "Click <b>Records</b>. On a call, click <b>Link</b> next to a "
                                                        "person or vehicle to connect it to their record or create one."],
                 ["Work queue / field notes", "<b>Assign to me</b> on a call to take it. Closed calls assigned to you wait in <b>Work queue</b>."],
                 ["Write a report (officers)", "Open the call and click <b>Write report</b>. Fix anything in the yellow "
                                               "box, then <b>Submit for approval</b>."],
                 ["See a red CAUTION banner", "Read it to the responding units. It comes from the records. Confirm "
                                              "anything like stolen/wanted through NCIC/VCIC."],
                 ["Enter a call from paper", "In the New Call window, open <b>Back-enter a call from a paper "
                                             "log</b> and set the time it actually came in."]],
                [1.9 * inch, 5.0 * inch])]

    s.append(PageBreak())

    # ---- 7. Safety rules
    s += [P("Keeping information safe", h1)]
    s += bullets([
        "<b>Use only your own sign-in.</b> Never share passwords or use someone else's account.",
        "<b>Sign out</b> at the end of your shift. CapitalCAD also signs you out after 30 minutes of no use.",
        "If you see a <b>“failed sign-in attempts”</b> message you didn't cause, tell a supervisor.",
        "If your browser ever shows a <b>security or certificate warning</b>, don't click past it. Call IT.",
        "Printouts and exports contain protected information. Keep them in PD areas and shred them per policy.",
    ])

    # ---- 8. Trouble
    s += [P("If something goes wrong", h2),
          table([["If…", "Then…"],
                 ["CapitalCAD won't load", "Switch to <b>paper run cards</b> right away and call IT. When it's back, "
                                           "enter the paper calls using <b>Back-enter a call from a paper log</b>."],
                 ["A call says “Active911 alert FAILED”", "Page the crews by <b>radio/tones</b>. CapitalCAD keeps "
                                                          "trying in the background."],
                 ["You're locked out or forgot your password", "Ask the CAD administrator to unlock or reset it."],
                 ["You lost or replaced your phone", "Ask the CAD administrator to reset your phone code (two-factor)."],
                 ["Someone changed a call at the same time as you", "CapitalCAD tells you. Reload the call and "
                                                                    "make your change again."]],
                [2.4 * inch, 4.5 * inch])]

    # ---- 9. More
    s += [P("Where to find more", h2),
          table([["File", "For"],
                 ["CapitalCAD-Demo.html", "Anyone: the practice version as a file. Double-click it; it works "
                                          "without internet."],
                 ["ADMIN-GUIDE.txt", "The CAD administrator."],
                 ["START-HERE-IT.txt", "IT: installing and running the server."],
                 ["docs folder", "IT and the CJIS coordinator: security, Active911 setup, moving data back into "
                                 "Valcour."]],
                [1.9 * inch, 5.0 * inch])]
    doc.build(s, onFirstPage=on_page, onLaterPages=on_page)


if __name__ == "__main__":
    build(sys.argv[1])
