# Rebuilds "CapitalCAD-Server-Setup-Guide.pdf". Needs the reportlab package and DejaVu fonts (only for this guide;
# the CapitalCAD program itself has no dependencies).  Usage: python3 scripts/make_server_guide.py OUTPUT.pdf
"""Step-by-step server setup guide written for a non-IT reader."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_start_here as base  # noqa: E402
from make_start_here import (AMBER, AMBER_EDGE, P, PageBreak, SimpleDocTemplate, Spacer, Table, TableStyle,  # noqa: E402
                             body, box, bullets, cell, cellb, checks, h1, h2, inch, letter, small, table)

base.COVER_LINE = "Server setup  ·  step by step, no IT experience needed"
base.HEADER_TITLE = "Server setup"


def step(n, title):
    t = Table([[P(f'<font color="#ffffff"><b>{n}</b></font>', cellb), P(title, base.h2)]],
              colWidths=[0.38 * inch, 6.5 * inch])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), base.BLUE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("ALIGN", (0, 0), (0, 0), "CENTER"), ("LEFTPADDING", (1, 0), (1, 0), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    t.keepWithNext = True  # never leave a step heading alone at the bottom of a page
    sp = Spacer(1, 6)
    sp.keepWithNext = True
    return [sp, t, Spacer(1, 3)]


def important(text):
    return box([P(text, cell)], bg=AMBER, edge=AMBER_EDGE, pad=8)


def build(out):
    doc = SimpleDocTemplate(out, pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch,
                            topMargin=0.85 * inch, bottomMargin=0.8 * inch, title="CapitalCAD - Server Setup Guide",
                            author="CapitalCAD", subject="Step-by-step server installation")
    s = [Spacer(1, 0.85 * inch), P("What you'll end up with", h1)]
    s += bullets([
        "CapitalCAD running on <b>one</b> server (or always-on PC). It starts by itself whenever that computer restarts.",
        "Dispatch computers and MDTs open it in a web browser. <b>Nothing gets installed on them.</b>",
        "Your administrator account, ready to add units and users.",
    ])
    s += [P("Before you start", h2)] + checks([
        "<b>The computer:</b> Windows 10/11 or Windows Server, always on, in a locked room, with BitLocker (disk "
        "encryption) turned on. It must not be a dispatcher's everyday workstation.",
        "<b>A Windows administrator login</b> for that computer (or someone from IT to type it in when asked).",
        "<b>About 45 minutes.</b>",
        "<b>The last call number Valcour issued this year</b>, so numbers never repeat.",
        "<b>The CapitalCAD-complete.zip</b> file (on a USB drive or shared folder).",
    ])
    s += [P("Ask IT for three things first", h2),
          P("Copy this into an email to your IT person. If they don't reply quickly, you can still install: the installer "
            "suggests the network range and can make its own certificate."),
          box([P("<i>Hi, I'm setting up CapitalCAD (our temporary dispatch system) on the server ____________. "
                 "Could you send me:</i>", cell),
               P("<i>1. The network ranges of the dispatch computers and of the MDT/VPN connections (for example "
                 "10.20.30.0/24).</i>", cell),
               P("<i>2. The network path behind our I: drive (for example \\\\townserver\\police), and give that server's "
                 "computer account write access to a PD-only folder there, such as CAD\\Calls.</i>", cell),
               P("<i>3. If possible, a security certificate for the server's name (a .crt and a .key file). "
                 "Otherwise I'll create a self-signed one.</i>", cell)], pad=10)]

    s += step(1, "Install Python (5 minutes)")
    s += bullets([
        "On the server, go to <b>python.org</b> → <b>Downloads</b> → <b>Download Python</b> for Windows, and run it.",
        "On the first screen, tick <b>“Add python.exe to PATH”</b>, then click <b>Customize installation</b> → <b>Next</b>.",
        "Tick <b>“Install Python for all users”</b>, then click <b>Install</b>. When it says “Setup was successful”, "
        "click Close.",
    ])
    s.append(important("<b>Important:</b> “Install Python for all users” must be ticked. Otherwise CapitalCAD can't "
                       "run in the background after a restart."))

    s += step(2, "Only if you're making your own certificate: install Git for Windows (3 minutes)")
    s.append(P("Skip this if IT is giving you certificate files. Otherwise go to <b>git-scm.com</b> → <b>Download for "
               "Windows</b>, run it, and click <b>Next</b> on every screen. CapitalCAD uses a small tool inside it "
               "(OpenSSL) to create the certificate."))

    s += step(3, "Copy CapitalCAD to the server")
    s.append(P("Copy <b>CapitalCAD-complete.zip</b> to the server's Desktop. Right-click it → <b>Extract All…</b> → "
               "<b>Extract</b>. A folder named CapitalCAD opens."))

    s += step(4, "Run the installer and answer the questions (10 minutes)")
    s.append(P("In the CapitalCAD folder, double-click <b>INSTALL-ON-SERVER.bat</b>. Click <b>Yes</b> when Windows asks "
               "to allow changes. A window opens and asks these questions:"))
    s.append(table([["It asks", "What to type"],
                    ["Allowed networks [10.20.30.0/24]", "Press <b>Enter</b> to accept the suggestion, or type the ranges "
                                                         "IT gave you, separated by commas."],
                    ["Agency name", "Press <b>Enter</b> (Montpelier Police Department)."],
                    ["Letters in your call numbers", "Press <b>Enter</b> (MPD → 26MPD0001)."],
                    ["Shared folder for call copies", "The network path from IT, for example "
                                                      "<b>\\\\townserver\\police\\CAD\\Calls</b>. Or press Enter to skip."],
                    ["Certificate: choose 1, 2 or 3", "<b>1</b> if IT gave you files (it asks where they are). "
                                                      "<b>2</b> to make one now (needs step 2)."],
                    ["Username / full name", "Your administrator login, e.g. your first initial and last name."],
                    ["Password (twice)", "At least 12 characters, not something like “Police2026!”. Nothing shows "
                                         "while you type; that's normal."],
                    ["Next call number", "The number <b>after</b> Valcour's last one, e.g. <b>4512</b>."]],
                   [2.3 * inch, 4.6 * inch]))
    s.append(Spacer(1, 6))
    s.append(P("At the end it checks everything and lists each item as <b>PASS</b>, <b>WARN</b> or <b>FAIL</b>. WARN "
               "items (like “no units yet”) are fine for now. Then it starts CapitalCAD and opens it in the browser."))

    s += step(5, "Sign in on the server")
    s.append(P("Sign in with the username and password you just chose. CapitalCAD then asks you to set up "
               "<b>two-factor sign-in</b>: install Microsoft Authenticator or Google Authenticator on your phone, tap "
               "<b>+</b> to add an account, <b>scan the QR code</b> on the screen, and type the 6-digit code."))

    s += step(6, "Set up each dispatch computer (5 minutes each)")
    s.append(P("<b>Only if you chose 2 (made your own certificate)</b>, each computer needs to trust it once:", body))
    s += bullets([
        "Copy <b>C:\\CapitalCAD\\data\\tls.crt</b> from the server to the dispatch computer (USB drive or shared folder).",
        "Double-click it → <b>Install Certificate…</b> → <b>Local Machine</b> → Next → <b>Place all certificates in the "
        "following store</b> → Browse → <b>Trusted Root Certification Authorities</b> → OK → Next → Finish.",
    ])
    s.append(P("Then, on every dispatch computer, open Edge and go to <b>https://SERVERNAME:8443</b> (the installer shows "
               "the exact address at the end). Add it to Favorites, or make a desktop shortcut."))
    s.append(important("If a dispatch computer shows a <b>“Your connection isn't private”</b> warning, the certificate "
                       "step wasn't done on that computer. Don't click past it: do the step above."))

    s += step(7, "Add your units and people")
    s.append(P("In CapitalCAD, use the <b>Admin</b> tab to add units (P1, E1, A1…) and an account for each person. "
               "ADMIN-GUIDE.txt walks through it. Then run one practice call and close it as CANCELLED, with the note "
               "“TEST”."))

    s += [P("After that", h2)]
    s += bullets([
        "<b>Nothing to do day to day.</b> CapitalCAD starts by itself when the server starts.",
        "<b>Backups</b> are made every hour in C:\\CapitalCAD\\data\\backups. Once a week, copy that folder to an "
        "encrypted USB drive or a secure shared drive.",
        "<b>To change a setting later</b> (for example add a network range), edit C:\\CapitalCAD\\config.ini in "
        "Notepad, then double-click INSTALL-ON-SERVER.bat again. Your data and accounts are kept.",
    ])
    s += [P("If something goes wrong", h2),
          table([["Problem", "What to do"],
                 ["“Windows protected your PC” when you double-click the installer", "Click <b>More info</b> → "
                                                                                   "<b>Run anyway</b>."],
                 ["“Python not found” or “installed per-user”", "Run the Python installer again and choose <b>Modify</b> "
                                                                "(or uninstall and reinstall) with “Add to PATH” and "
                                                                "“Install for all users” ticked."],
                 ["“OpenSSL was not found” at the certificate question", "Do step 2 (Git for Windows), then run the "
                                                                         "installer again."],
                 ["A dispatch computer can't connect at all", "Its network isn't in the allowed list. Add its range to "
                                                              "<b>allowed_networks</b> in config.ini and run the "
                                                              "installer again."],
                 ["Call PDFs don't appear on the I: drive", "IT must give the server's computer account (SERVERNAME$) "
                                                            "write access to that folder. The Export tab shows the "
                                                            "exact error."],
                 ["You forgot the admin password", "On the server, open Command Prompt <b>as administrator</b> and type "
                                                   "<b>cd C:\\CapitalCAD</b>, then <b>py manage.py reset-password "
                                                   "yourname</b>."],
                 ["CapitalCAD stops responding", "Restart the server, or open Task Scheduler, find <b>CapitalCAD</b>, "
                                                 "and click <b>Run</b>. The reason is in "
                                                 "C:\\CapitalCAD\\data\\logs\\server.log."]],
                [2.5 * inch, 4.4 * inch]),
          Spacer(1, 4),
          P("The installer was written for Windows but hasn't yet been run on a real Windows machine; if a step stops "
            "with an error, <b>START-HERE-IT.txt</b> describes every step by hand. CapitalCAD will hold criminal "
            "justice information, so let your CJIS coordinator review the setup before real use.", small)]
    doc.build(s, onFirstPage=base.on_page, onLaterPages=base.on_page)


if __name__ == "__main__":
    build(sys.argv[1])
