"""Read the filled-in values of a fillable PDF form (AcroForm). Python standard library only.

Handles what form-filling programs (Acrobat, Edge, Chrome, Preview) produce: classic and compressed
cross-reference tables, object streams, incremental updates (newest value wins), field hierarchies,
literal/hex/UTF-16 strings, check boxes and choice lists. Encrypted PDFs are rejected with a clear message.
"""
import re
import zlib

WS = b" \t\r\n\x0c\x00"
DELIM = b"()<>[]{}/%"


class PdfError(Exception):
    pass


class Name(str):
    """A PDF name object, e.g. /Yes."""


class Ref:
    __slots__ = ("num", "gen")

    def __init__(self, num, gen):
        self.num, self.gen = num, gen

    def __repr__(self):
        return f"{self.num} {self.gen} R"


class Stream:
    def __init__(self, d, raw):
        self.dict, self.raw = d, raw


# ---------------------------------------------------------------------------
# Tokenizer / object parser
# ---------------------------------------------------------------------------
class Parser:
    def __init__(self, data, pos=0):
        self.d, self.p = data, pos

    def skip(self):
        d = self.d
        while self.p < len(d):
            c = d[self.p:self.p + 1]
            if c in (b" ", b"\t", b"\r", b"\n", b"\x0c", b"\x00"):
                self.p += 1
            elif c == b"%":
                while self.p < len(d) and d[self.p:self.p + 1] not in (b"\r", b"\n"):
                    self.p += 1
            else:
                break

    def next(self):
        """Consume one token. (Not 'self.p += len(self.token())': token() moves self.p past whitespace first.)"""
        tok = self.token()
        self.p += len(tok)
        return tok

    def token(self):
        self.skip()
        d, p = self.d, self.p
        if p >= len(d):
            raise PdfError("unexpected end of file")
        c = d[p:p + 1]
        if c in (b"[", b"]", b"{", b"}", b"(", b"/"):
            return c
        if c == b"<":
            return b"<<" if d[p:p + 2] == b"<<" else b"<"
        if c == b">":
            if d[p:p + 2] == b">>":
                return b">>"
            raise PdfError("stray '>'")
        e = p
        while e < len(d) and d[e:e + 1] not in WS and d[e:e + 1] not in DELIM:
            e += 1
        return d[p:e]

    def obj(self):
        t = self.token()
        d = self.d
        if t == b"<<":
            self.p += 2
            out = {}
            while True:
                self.skip()
                if d[self.p:self.p + 2] == b">>":
                    self.p += 2
                    break
                key = self.obj()
                if not isinstance(key, Name):
                    raise PdfError("dictionary key is not a name")
                out[str(key)] = self.obj()
            self.skip()
            if d[self.p:self.p + 6] == b"stream":
                self.p += 6
                if d[self.p:self.p + 2] == b"\r\n":
                    self.p += 2
                elif d[self.p:self.p + 1] in (b"\n", b"\r"):
                    self.p += 1
                return ("stream-start", out, self.p)
            return out
        if t == b"[":
            self.p += 1
            arr = []
            while True:
                self.skip()
                if d[self.p:self.p + 1] == b"]":
                    self.p += 1
                    return arr
                arr.append(self.obj())
        if t == b"(":
            return self.literal()
        if t == b"<":
            e = d.index(b">", self.p)
            hx = re.sub(rb"[^0-9A-Fa-f]", b"", d[self.p + 1:e])
            self.p = e + 1
            if len(hx) % 2:
                hx += b"0"
            return bytes.fromhex(hx.decode())
        if t == b"/":
            e = self.p + 1
            while e < len(d) and d[e:e + 1] not in WS and d[e:e + 1] not in DELIM:
                e += 1
            raw = d[self.p + 1:e]
            self.p = e
            return Name(re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw).decode("latin-1"))
        self.p += len(t)
        if t == b"true":
            return True
        if t == b"false":
            return False
        if t == b"null":
            return None
        if re.fullmatch(rb"[+-]?\d+", t):
            save = self.p
            try:
                t2 = self.token()
                if re.fullmatch(rb"\d+", t2):
                    self.p += len(t2)
                    t3 = self.token()
                    if t3 == b"R":
                        self.p += 1
                        return Ref(int(t), int(t2))
            except PdfError:
                pass
            self.p = save
            return int(t)
        if re.fullmatch(rb"[+-]?(\d+\.?\d*|\.\d+)", t):
            return float(t)
        return t  # operators/keywords (obj, endobj, ...)

    def literal(self):
        d = self.d
        self.p += 1
        out = bytearray()
        depth = 1
        esc = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}
        while self.p < len(d):
            c = d[self.p:self.p + 1]
            if c == b"\\":
                n = d[self.p + 1:self.p + 2]
                if n in esc:
                    out += esc[n]
                    self.p += 2
                elif n in (b"\r", b"\n"):  # backslash + line break = line continuation
                    self.p += 2
                    if n == b"\r" and d[self.p:self.p + 1] == b"\n":
                        self.p += 1
                elif n.isdigit():
                    m = re.match(rb"[0-7]{1,3}", d[self.p + 1:self.p + 4])
                    out.append(int(m.group(), 8) & 0xFF)
                    self.p += 1 + len(m.group())
                else:
                    self.p += 1
                continue
            if c == b"(":
                depth += 1
            elif c == b")":
                depth -= 1
                if depth == 0:
                    self.p += 1
                    return bytes(out)
            out += c
            self.p += 1
        raise PdfError("unterminated string")


# ---------------------------------------------------------------------------
# Document
# ---------------------------------------------------------------------------
def _unpredict(data, params):
    pred = (params or {}).get("Predictor", 1)
    if pred < 10:
        return data
    cols = (params or {}).get("Columns", 1)
    colors = (params or {}).get("Colors", 1)
    bpc = (params or {}).get("BitsPerComponent", 8)
    bpp = max(1, colors * bpc // 8)
    row = cols * colors * bpc // 8
    out, prev = bytearray(), bytearray(row)
    for i in range(0, len(data), row + 1):
        ft, line = data[i], bytearray(data[i + 1:i + 1 + row])
        for j in range(len(line)):
            a = line[j - bpp] if j >= bpp else 0
            b = prev[j]
            c = prev[j - bpp] if j >= bpp else 0
            if ft == 1:
                line[j] = (line[j] + a) & 0xFF
            elif ft == 2:
                line[j] = (line[j] + b) & 0xFF
            elif ft == 3:
                line[j] = (line[j] + (a + b) // 2) & 0xFF
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[j] = (line[j] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 0xFF
        out += line
        prev = line
    return bytes(out)


class Document:
    def __init__(self, data):
        if not data.startswith(b"%PDF"):
            raise PdfError("not a PDF file")
        self.data = data
        self.offsets = {}   # num -> byte offset (type 1)
        self.in_stream = {}  # num -> (stream num, index) (type 2)
        self.cache = {}
        self.objstm_cache = {}
        self.trailer = {}
        self._read_xref_chain()
        if "Encrypt" in self.trailer:
            raise PdfError("this PDF is password-protected or encrypted; save an unprotected copy and try again")

    # -- cross reference -------------------------------------------------
    def _read_xref_chain(self):
        m = list(re.finditer(rb"startxref\s+(\d+)", self.data))
        if not m:
            raise PdfError("no cross-reference table found")
        pos, seen = int(m[-1].group(1)), set()
        while pos is not None and pos not in seen:
            seen.add(pos)
            pos = self._read_xref_at(pos)
        if "Root" not in self.trailer:
            self._rebuild()

    def _read_xref_at(self, pos):
        d = self.data
        if d[pos:pos + 4] == b"xref":
            p = Parser(d, pos + 4)
            while True:
                p.skip()
                if d[p.p:p.p + 7] == b"trailer":
                    p.p += 7
                    tr = p.obj()
                    break
                start, count = int(p.token()), None
                p.p += len(str(start))
                tk = p.token()
                count = int(tk)
                p.p += len(tk)
                for i in range(count):
                    p.skip()
                    line = d[p.p:p.p + 20]
                    off, _gen, kind = line[:10], line[11:16], line[17:18]
                    num = start + i
                    if kind == b"n" and num not in self.offsets and num not in self.in_stream:
                        self.offsets[num] = int(off)
                    p.p += 18
            for k, v in tr.items():
                self.trailer.setdefault(k, v)
            if "XRefStm" in tr:
                self._read_xref_at(tr["XRefStm"])
            return tr.get("Prev")
        # cross-reference stream
        p = Parser(d, pos)
        for _ in range(3):  # "num gen obj"
            p.next()
        res = p.obj()
        if not (isinstance(res, tuple) and res[0] == "stream-start"):
            raise PdfError("bad cross-reference stream")
        sd, start = res[1], res[2]
        data = self._decode(sd, d[start:start + sd["Length"]])
        w = sd["W"]
        index = sd.get("Index", [0, sd["Size"]])
        rec = sum(w)
        i = 0
        for s, n in zip(index[0::2], index[1::2]):
            for num in range(s, s + n):
                f = [int.from_bytes(data[i + sum(w[:k]):i + sum(w[:k + 1])], "big") if w[k] else None for k in range(3)]
                i += rec
                typ = f[0] if f[0] is not None else 1
                if num in self.offsets or num in self.in_stream:
                    continue
                if typ == 1:
                    self.offsets[num] = f[1]
                elif typ == 2:
                    self.in_stream[num] = (f[1], f[2])
        for k, v in sd.items():
            if k in ("Root", "Info", "Encrypt", "ID", "Size"):
                self.trailer.setdefault(k, v)
        return sd.get("Prev")

    def _rebuild(self):
        """Fallback for damaged files: scan for 'n 0 obj'."""
        for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", self.data):
            self.offsets[int(m.group(1))] = m.start()
        for m in re.finditer(rb"trailer\s*<<", self.data):
            tr = Parser(self.data, m.start() + 7).obj()
            self.trailer.update(tr)
        if "Root" not in self.trailer:
            for num in self.offsets:
                o = self.get(Ref(num, 0))
                if isinstance(o, dict) and o.get("Type") == "Catalog":
                    self.trailer["Root"] = Ref(num, 0)
                    break
        if "Root" not in self.trailer:
            raise PdfError("could not find the document catalog")

    # -- objects -----------------------------------------------------------
    def _decode(self, sd, raw):
        filters = sd.get("Filter")
        if filters is None:
            return raw
        if not isinstance(filters, list):
            filters = [filters]
        parms = sd.get("DecodeParms")
        if not isinstance(parms, list):
            parms = [parms] * len(filters)
        for f, prm in zip(filters, parms):
            prm = self.resolve(prm)
            if f == "FlateDecode":
                try:
                    raw = zlib.decompress(raw)
                except zlib.error:
                    raw = zlib.decompressobj().decompress(raw)
                raw = _unpredict(raw, prm)
            else:
                raise PdfError(f"unsupported stream filter {f}")
        return raw

    def _load_at(self, off):
        p = Parser(self.data, off)
        for _ in range(3):  # "num gen obj"
            p.next()
        res = p.obj()
        if isinstance(res, tuple) and res[0] == "stream-start":
            sd, start = res[1], res[2]
            length = self.resolve(sd.get("Length"))
            raw = self.data[start:start + length] if isinstance(length, int) else b""
            return Stream(sd, raw)
        return res

    def get(self, ref):
        num = ref.num
        if num in self.cache:
            return self.cache[num]
        if num in self.offsets:
            o = self._load_at(self.offsets[num])
        elif num in self.in_stream:
            snum, idx = self.in_stream[num]
            o = self._from_objstm(snum, num, idx)
        else:
            o = None
        self.cache[num] = o
        return o

    def _from_objstm(self, snum, num, idx):
        if snum not in self.objstm_cache:
            st = self.get(Ref(snum, 0))
            data = self._decode(st.dict, st.raw)
            n, first = st.dict["N"], st.dict["First"]
            p = Parser(data)
            pairs = []
            for _ in range(n):
                a = p.token()
                p.p += len(a)
                b = p.token()
                p.p += len(b)
                pairs.append((int(a), int(b)))
            self.objstm_cache[snum] = (data, first, pairs)
        data, first, pairs = self.objstm_cache[snum]
        for onum, off in pairs:
            if onum == num:
                return Parser(data, first + off).obj()
        return None

    def resolve(self, o):
        seen = 0
        while isinstance(o, Ref) and seen < 32:
            o = self.get(o)
            seen += 1
        return o


# PDFDocEncoding differs from Latin-1 in 0x18-0x1F and 0x80-0xA0.
_PDFDOC = {0x18: "\u02d8", 0x19: "\u02c7", 0x1A: "\u02c6", 0x1B: "\u02d9", 0x1C: "\u02dd", 0x1D: "\u02db",
           0x1E: "\u02da", 0x1F: "\u02dc", 0x80: "\u2022", 0x81: "\u2020", 0x82: "\u2021", 0x83: "\u2026",
           0x84: "\u2014", 0x85: "\u2013", 0x86: "\u0192", 0x87: "\u2044", 0x88: "\u2039", 0x89: "\u203a",
           0x8A: "\u2212", 0x8B: "\u2030", 0x8C: "\u201e", 0x8D: "\u201c", 0x8E: "\u201d", 0x8F: "\u2018",
           0x90: "\u2019", 0x91: "\u201a", 0x92: "\u2122", 0x93: "\ufb01", 0x94: "\ufb02", 0x95: "\u0141",
           0x96: "\u0152", 0x97: "\u0160", 0x98: "\u0178", 0x99: "\u017d", 0x9A: "\u0131", 0x9B: "\u0142",
           0x9C: "\u0153", 0x9D: "\u0161", 0x9E: "\u017e", 0xA0: "\u20ac"}


def text(v):
    """PDF string -> str (UTF-16 with BOM, UTF-8 with BOM, else PDFDocEncoding ~ latin-1)."""
    if isinstance(v, bytes):
        if v.startswith(b"\xfe\xff"):
            return v[2:].decode("utf-16-be", "replace")
        if v.startswith(b"\xff\xfe"):
            return v[2:].decode("utf-16-le", "replace")
        if v.startswith(b"\xef\xbb\xbf"):
            return v[3:].decode("utf-8", "replace")
        return "".join(_PDFDOC.get(b, chr(b)) for b in v)
    if isinstance(v, Name):
        return str(v)
    return "" if v is None else str(v)


def read_fields(data):
    """Return {field_name: value} for every terminal field. Check boxes give True/False; lists give a str or list."""
    doc = Document(data)
    root = doc.resolve(doc.trailer.get("Root"))
    acro = doc.resolve(root.get("AcroForm")) if isinstance(root, dict) else None
    if not isinstance(acro, dict) or not acro.get("Fields"):
        raise PdfError("this PDF has no fillable form fields")
    out = {}

    def walk(ref, parent_name, inherited, depth=0):
        node = doc.resolve(ref)
        if not isinstance(node, dict) or depth > 50:
            return
        t = node.get("T")
        name = parent_name
        if t is not None:
            part = text(doc.resolve(t))
            name = f"{parent_name}.{part}" if parent_name else part
        inh = dict(inherited)
        for k in ("FT", "V", "Ff"):
            if k in node:
                inh[k] = doc.resolve(node[k])
        kids = [k for k in (doc.resolve(node.get("Kids")) or []) if isinstance(doc.resolve(k), dict)]
        field_kids = [k for k in kids if "T" in doc.resolve(k)]
        if field_kids:
            for k in field_kids:
                walk(k, name, inh, depth + 1)
            return
        if not name:
            return
        ft, v = inh.get("FT"), inh.get("V")
        if ft == "Btn":
            if (inh.get("Ff") or 0) & (1 << 16):  # push button
                return
            out[name] = isinstance(v, Name) and str(v) not in ("Off", "") and v is not None
        elif isinstance(v, list):
            out[name] = [text(doc.resolve(x)) for x in v]
        else:
            out[name] = text(v).replace("\r\n", "\n").replace("\r", "\n")

    for f in doc.resolve(acro["Fields"]) or []:
        walk(f, "", {})
    return out
