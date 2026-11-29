"""Fill a fillable PDF form (AcroForm) with values. Python standard library only.

Writes an incremental update to the original template: each filled field gets its value (/V) and a freshly
drawn appearance (background, border, text in Helvetica), so the values show in every PDF viewer, and the form
stays editable afterwards. Multi-line fields wrap; text that doesn't fit is shrunk, then cut with an ellipsis.
"""
import re

from .pdfforms import Document, Name, PdfError, Ref, text as pdf_text

# Helvetica advance widths (1/1000 em) for printable ASCII
_HW = dict(zip(range(32, 127), [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
    722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556,
    556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334,
    260, 334, 584]))


def text_width(s, size):
    return sum(_HW.get(ord(ch), 556) for ch in s) * size / 1000.0


# ---------------------------------------------------------------------------
# Serializer for the object model used by pdfforms
# ---------------------------------------------------------------------------
def _name(n):
    out = bytearray(b"/")
    for b in str(n).encode("utf-8"):
        out += (b"#%02X" % b) if (b < 0x21 or b > 0x7E or bytes([b]) in b"()<>[]{}/%#") else bytes([b])
    return bytes(out)


def _lit(b):
    return b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b"\\r") + b")"


def pdf_string(s):
    """Python str -> PDF text string (Latin-1 literal when possible, else UTF-16BE with BOM)."""
    try:
        return _lit(s.encode("latin-1"))
    except UnicodeEncodeError:
        return b"<FEFF" + s.encode("utf-16-be").hex().upper().encode() + b">"


def ser(o):
    if isinstance(o, Name):
        return _name(o)
    if isinstance(o, Ref):
        return b"%d %d R" % (o.num, o.gen)
    if isinstance(o, bool):
        return b"true" if o else b"false"
    if o is None:
        return b"null"
    if isinstance(o, int):
        return str(o).encode()
    if isinstance(o, float):
        return (("%.6f" % o).rstrip("0").rstrip(".") or "0").encode()
    if isinstance(o, bytes):
        return _lit(o)
    if isinstance(o, str):
        return pdf_string(o)
    if isinstance(o, list):
        return b"[" + b" ".join(ser(x) for x in o) + b"]"
    if isinstance(o, dict):
        return b"<<" + b"".join(_name(k) + b" " + ser(v) for k, v in o.items()) + b">>"
    raise PdfError(f"can't write {type(o).__name__}")


def _stream(d, data):
    d = dict(d)
    d["Length"] = len(data)
    return ser(d) + b"\nstream\n" + data + b"\nendstream"


# ---------------------------------------------------------------------------
# Appearance streams
# ---------------------------------------------------------------------------
def _enc(s):
    b = s.encode("cp1252", errors="replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _wrap(value, width, size):
    lines = []
    for para in value.split("\n"):
        words, cur = para.split(" "), ""
        for w in words:
            cand = (cur + " " + w) if cur else w
            if text_width(cand, size) <= width:
                cur = cand
                continue
            if cur:
                lines.append(cur)
            while text_width(w, size) > width and len(w) > 1:  # break very long words
                k = len(w)
                while k > 1 and text_width(w[:k], size) > width:
                    k -= 1
                lines.append(w[:k])
                w = w[k:]
            cur = w
        lines.append(cur)
    return lines


def appearance(widget, value, multiline):
    x1, y1, x2, y2 = [float(v) for v in widget["Rect"]]
    w, h = abs(x2 - x1), abs(y2 - y1)
    mk = widget.get("MK") or {}
    bs = widget.get("BS") or {}
    bw = float(bs.get("W", 1)) if mk.get("BC") else 0.0
    pad = 2 + bw
    ops = [b"q"]
    bg = mk.get("BG")
    if isinstance(bg, list) and len(bg) == 3:
        ops.append(b"%s rg 0 0 %s %s re f" % (b" ".join(ser(float(c)) for c in bg), ser(w), ser(h)))
    bc = mk.get("BC")
    if isinstance(bc, list) and len(bc) == 3 and bw:
        ops.append(b"%s RG %s w %s %s %s %s re S" % (b" ".join(ser(float(c)) for c in bc), ser(bw), ser(bw / 2),
                                                       ser(bw / 2), ser(w - bw), ser(h - bw)))
    ops.append(b"Q")
    da = pdf_text(widget.get("DA")) if widget.get("DA") else ""
    m = re.search(r"([\d.]+)\s+Tf", da)
    size = float(m.group(1)) if m and float(m.group(1)) > 0 else 0
    color = re.search(r"([\d.]+\s+g|[\d.]+\s+[\d.]+\s+[\d.]+\s+rg)\s*(?:/|$)", da + " /")
    color_op = color.group(1).encode() if color else b"0 g"
    avail_w = w - 2 * pad
    if multiline:
        size = size or 9.0
        lines = _wrap(value, avail_w, size)
        while size > 6 and len(lines) * size * 1.15 > h - 2 * pad:
            size -= 0.5
            lines = _wrap(value, avail_w, size)
        lead = size * 1.15
        max_lines = max(1, int((h - 2 * pad) // lead))
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while last and text_width(last + "…", size) > avail_w:
                last = last[:-1]
            lines[-1] = last + "…"
        y = h - pad - size
    else:
        value = " ".join(value.split())
        size = size or min(10.0, max(6.0, (h - 2 * pad) * 0.72))
        while size > 6 and text_width(value, size) > avail_w:
            size -= 0.5
        if text_width(value, size) > avail_w:
            while value and text_width(value + "…", size) > avail_w:
                value = value[:-1]
            value += "…"
        lines, lead = [value], 0
        y = (h - size) / 2 + size * 0.22
    ops += [b"/Tx BMC", b"q", b"%s %s %s %s re W n" % (ser(pad / 2), ser(pad / 2), ser(w - pad), ser(h - pad)),
            b"BT", b"/CadF %s Tf" % ser(size), color_op, b"%s TL" % ser(lead), b"%s %s Td" % (ser(pad), ser(y))]
    for i, line in enumerate(lines):
        ops.append((b"T* " if i else b"") + b"(" + _enc(line) + b") Tj")
    ops += [b"ET", b"Q", b"EMC"]
    content = b"\n".join(ops)
    d = {"Type": Name("XObject"), "Subtype": Name("Form"), "BBox": [0, 0, w, h],
         "Resources": {"Font": {"CadF": {"Type": Name("Font"), "Subtype": Name("Type1"), "BaseFont": Name("Helvetica"),
                                         "Encoding": Name("WinAnsiEncoding")}}}}
    return d, content


# ---------------------------------------------------------------------------
# Fill
# ---------------------------------------------------------------------------
def fill_form(template, values):
    """Return a new PDF (bytes): template + incremental update setting the given field values."""
    doc = Document(template)
    if re.search(rb"/Type\s*/XRef", template):
        raise PdfError("templates with compressed cross-reference streams are not supported")
    root_ref = doc.trailer["Root"]
    root = doc.resolve(root_ref)
    acro = doc.resolve(root.get("AcroForm"))
    if not isinstance(acro, dict):
        raise PdfError("the template has no form fields")
    # Collect terminal fields: name -> (ref, dict, [widget refs])
    found = {}

    def walk(ref, parent, inh):
        node = doc.resolve(ref)
        if not isinstance(node, dict):
            return
        name = parent
        if "T" in node:
            part = pdf_text(doc.resolve(node["T"]))
            name = f"{parent}.{part}" if parent else part
        inh = dict(inh)
        for k in ("FT", "Ff"):
            if k in node:
                inh[k] = doc.resolve(node[k])
        kids = [k for k in (doc.resolve(node.get("Kids")) or [])]
        field_kids = [k for k in kids if isinstance(doc.resolve(k), dict) and "T" in doc.resolve(k)]
        if field_kids:
            for k in field_kids:
                walk(k, name, inh)
            return
        widgets = kids if kids else [ref]
        found[name] = (ref, node, widgets, inh)

    for f in doc.resolve(acro["Fields"]) or []:
        walk(f, "", {})
    unknown = [k for k in values if k not in found]
    if unknown:
        raise PdfError(f"the template has no field(s) named {', '.join(unknown)}")

    size = int(doc.trailer.get("Size", 0))
    next_num = max([size] + [n + 1 for n in list(doc.offsets) + list(doc.in_stream)])
    updates = {}  # num -> (gen, bytes)
    for name, value in values.items():
        ref, node, widgets, inh = found[name]
        if value is None:
            continue
        value = str(value)
        ft = inh.get("FT")
        if ft not in ("Tx", "Ch"):
            continue  # check boxes / buttons are not filled here
        multiline = bool((inh.get("Ff") or 0) & (1 << 12))
        field = dict(node)
        field["V"] = value
        for wref in widgets:
            wnode = node if wref is ref else dict(doc.resolve(wref))
            ap_dict, content = appearance(wnode, value, multiline)
            ap_num = next_num
            next_num += 1
            updates[ap_num] = (0, _stream(ap_dict, content))
            if wref is ref:
                field["AP"] = {"N": Ref(ap_num, 0)}
            else:
                wnode["AP"] = {"N": Ref(ap_num, 0)}
                updates[wref.num] = (wref.gen, ser(wnode))
        if isinstance(ref, Ref):
            updates[ref.num] = (ref.gen, ser(field))
    if not updates:
        return template
    out = bytearray(template)
    if not out.endswith(b"\n"):
        out += b"\n"
    offsets = {}
    for num in sorted(updates):
        gen, body = updates[num]
        offsets[num] = (len(out), gen)
        out += b"%d %d obj\n" % (num, gen) + body + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n"
    nums = sorted(offsets)
    i = 0
    while i < len(nums):  # contiguous subsections
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out += b"%d %d\n" % (nums[i], j - i + 1)
        for n in nums[i:j + 1]:
            off, gen = offsets[n]
            out += b"%010d %05d n \n" % (off, gen)
        i = j + 1
    prev = int(re.findall(rb"startxref\s+(\d+)", template)[-1])
    trailer = {"Size": max(next_num, size), "Root": root_ref, "Prev": prev}
    for k in ("Info", "ID"):
        if k in doc.trailer:
            trailer[k] = doc.trailer[k]
    out += b"trailer\n" + ser(trailer) + b"\nstartxref\n%d\n%%%%EOF\n" % xref_pos
    return bytes(out)
