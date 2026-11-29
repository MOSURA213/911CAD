#!/usr/bin/env python3
"""Bundle the real CAD screens + the in-browser stand-in server into one self-contained demo page.

    python demo/build_demo.py OUTPUT.html               (page fragment for hosting)
    python demo/build_demo.py OUTPUT.html --standalone  (complete file to open by double-clicking)

The demo uses a fictional agency and data, keeps everything in memory, and never contacts a server.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


css = read("static", "app.css")
light = re.search(r':root\[data-theme="light"\] \{(.*?)\}', css, re.S).group(1)
demo_css = f"""
/* Demo page: follow the viewer's light/dark setting when no explicit choice is made. */
@media (prefers-color-scheme: light) {{ :root:not([data-theme="dark"]) {{{light}}} }}
html, body {{ height: 100%; }}
body {{ display: flex; flex-direction: column; }}
#app {{ flex: 1; min-height: 0; }}
.shell {{ height: 100%; }}
.demo-ribbon {{
  background: var(--warn); color: #111; font-weight: 600; font-size: 12px; text-align: center;
  padding-block: 4px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
}}
header.top, .officerbar, .view {{
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
}}
.board {{ padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
.modal-bg {{ padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
.drawer {{ padding-right: env(safe-area-inset-right, 0px); }}
.view table, .panel > .body {{ overflow-x: auto; }}
"""

sys.path.insert(0, ROOT)
from cad import nibrs, reports  # noqa: E402  (reference codes are taken from the real system)

demo_ref = json.dumps({
    "ref": reports.reference(),
    "rules": {"weapon_required": sorted(nibrs.WEAPON_REQUIRED), "injury_required": sorted(nibrs.INJURY_REQUIRED),
              "property_required": sorted(nibrs.PROPERTY_REQUIRED)},
})

page = f"""<title>CapitalCAD Demo</title>
<meta name="claude:viewport-fit-sides" content="cover">
<meta name="robots" content="noindex, nofollow">
<style>
{css}
{demo_css}
</style>
<div class="demo-ribbon" role="note">DEMO · fictional agency and data · nothing is saved · do not enter real information</div>
<div id="app"><div class="loading">Loading…</div></div>
<div id="toast" role="status" aria-live="polite"></div>
<script>
window.CAD_DEMO_REF = {demo_ref};
{read("demo", "mock.js")}
</script>
<script>
{read("static", "app.js")}
</script>
"""
if "</script" in read("demo", "mock.js") + read("static", "app.js"):
    sys.exit("Refusing to inline: a script contains '</script'.")
args = [a for a in sys.argv[1:] if not a.startswith("--")]
if "--standalone" in sys.argv:
    # A complete HTML document that opens by double-clicking (e.g. from an email attachment).
    head, body = page.split("</style>\n", 1)
    page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            + head + '</style>\n</head>\n<body>\n' + body + '</body>\n</html>\n')
out = args[0] if args else os.path.join(ROOT, "cad-demo.html")
with open(out, "w", encoding="utf-8") as f:
    f.write(page)
print(f"Wrote {out} ({len(page):,} bytes)")
