import threading
import re
from comp import declare
import base64
import hashlib
from pathlib import Path
from billing import paywall
from plan_ui import render_premium_benefits
from limit_popup import go_to_premium

import pymupdf
import streamlit as st
import streamlit.components.v1 as components
from subscription import (
    get_db,
    get_email,
    is_premium,
    reserve_usage,
    finish_usage,
    remaining_usage,
)
st.title("PDF Editor")
# Subscription and daily usage
email = get_email()

if not email:
    st.warning("Please log in with Google to use the PDF Editor.")
    st.stop()

db = get_db()
premium = is_premium(db, email)

limit = 10
remaining = remaining_usage(
    db, email, "pdf_edit", premium
)

if not premium:
    if st.sidebar.button(
        "Buy Premium – ₹79/month",
        type="primary",
        width="stretch",
        key="pdf_buy_premium",
    ):
        st.session_state.pdf_show_paywall = True

    if st.session_state.get("pdf_show_paywall"):
        with st.sidebar:
            render_premium_benefits()
            paywall(db, email)

if premium:
    st.caption("Premium · Unlimited PDF edits")
else:
    st.caption(f"Free plan · {remaining}/{limit} edits remaining this week")

preview = declare(
    "preview_widget", path=str(Path(__file__).parent / "preview_widget"))

FAMILIES = [
    ("calibri", "Carlito"), ("carlito", "Carlito"),
    ("arial", "LiberationSans"), ("helvetica", "LiberationSans"),
    ("liberationsans", "LiberationSans"),
    ("times", "LiberationSerif"), ("liberationserif", "LiberationSerif"),
    ("cambria", "Caladea"), ("caladea", "Caladea"),
    ("opensans", "OpenSans"), ("lato", "Lato"), ("roboto", "Roboto"),
]


def load_fonts():
    d = Path("fonts")
    return {p.stem: str(p) for p in sorted(d.glob("*.ttf"))} if d.exists() else {}


def default_font(orig, fonts, bold, italic):
    n = orig.lower().replace(" ", "").replace("-", "")
    fam = next((f for k, f in FAMILIES if k in n), "LiberationSans")
    bold = bold or "bold" in n
    italic = italic or "italic" in n or "oblique" in n
    style = ("Bold" if bold else "") + ("Italic" if italic else "") or "Regular"
    for cand in (f"{fam}-{style}", f"{fam}-Regular"):
        if cand in fonts:
            return cand
    return list(fonts)[0]


def span_info(page, rect):
    best, area = None, 0
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                a = (pymupdf.Rect(s["bbox"]) & rect).get_area()
                if a > area:
                    best, area = s, a
    if not best:
        return {"size": 11.0, "font": "unknown", "color": (0, 0, 0),
                "bold": False, "italic": False, "oy": rect.y1 - 2}
    fl = best["flags"]
    return {"size": round(best["size"], 1), "font": best["font"],
            "color": pymupdf.sRGB_to_pdf(best["color"]),
            "bold": bool(fl & 16), "italic": bool(fl & 2),
            "oy": best["origin"][1]}


def line_rest(page, rect):
    """Return (words after the match, area to erase, area the new text may use)."""
    for b in page.get_text("rawdict")["blocks"]:
        for l in b.get("lines", []):
            chars = [(c, s["size"]) for s in l["spans"] for c in s["chars"]]
            hit = [i for i, (c, _) in enumerate(chars)
                   if pymupdf.Point((c["bbox"][0] + c["bbox"][2]) / 2,
                                    (c["bbox"][1] + c["bbox"][3]) / 2) in rect]
            if not hit:
                continue
            tail, end = "", rect.x1
            for c, size in chars[hit[-1] + 1:]:
                if c["c"].strip():
                    if c["bbox"][0] - end > size * 1.5:  # big gap, e.g. a date on the right
                        break
                    end = c["bbox"][2]
                tail += c["c"]
            # Stop before any other text on the same row, else at the right margin.
            right = [w[0] - 3 for w in page.get_text("words")
                     if w[0] > end + 1 and w[1] < rect.y1 - 2 and w[3] > rect.y0 + 2]
            limit = max(end, min(right + [page.rect.x1 - 36]))
            return (tail.rstrip(),
                    pymupdf.Rect(rect.x0, rect.y0, end, rect.y1),
                    pymupdf.Rect(rect.x0, rect.y0, limit, rect.y1))
    return "", rect, rect


def embedded_font(doc, page, orig, text):
    def clean(n):
        return re.sub(r"[^a-z0-9]", "", n.split("+")[-1].lower())
    o = clean(orig)
    if not o or o == "unknown":
        return None
    used = {c["c"] for b in page.get_text("rawdict")["blocks"]
            for l in b.get("lines", []) for s in l["spans"]
            if clean(s["font"]) == o for c in s["chars"]}
    need = {c for c in text if not c.isspace()}
    if not need <= used:
        return None
    for t in page.get_fonts():
        if clean(t[3]) == o and t[1] in ("ttf", "otf"):
            try:
                buf = doc.extract_font(t[0])[3]
                font = pymupdf.Font(fontbuffer=buf)
                if all(font.has_glyph(ord(c)) for c in need):
                    return buf
            except Exception:
                pass
    return None


def find_blocks(page, find):
    out, seen = [], []
    blocks = page.get_text("dict")["blocks"]
    for h in find_rects(page, find):
        for b in blocks:
            if b["type"] != 0:
                continue
            br = pymupdf.Rect(b["bbox"])
            if br.intersects(h):
                if b["bbox"] in seen:
                    break
                seen.append(b["bbox"])
                lines = []
                for l in b["lines"]:
                    sp = [s for s in l["spans"] if s["text"].strip()]
                    if not sp:
                        continue
                    s = sp[0]
                    fl = s["flags"]
                    lines.append({
                        "text": "".join(x["text"] for x in l["spans"]),
                        "x": s["origin"][0], "y": s["origin"][1],
                        "size": round(s["size"], 1), "font": s["font"],
                        "color": pymupdf.sRGB_to_pdf(s["color"]),
                        "bold": bool(fl & 16), "italic": bool(fl & 2)})
                if lines:
                    out.append((br, lines))
                break
    return out


def font_kw(page, buf, fontfile, tag=""):
    # A unique name per font, so a later edit never reuses an earlier font.
    if buf:
        name = "f" + hashlib.md5(buf).hexdigest()[:10]
        page.insert_font(fontname=name, fontbuffer=buf)
        return {"fontname": name}
    if fontfile:
        name = "c" + hashlib.md5(fontfile.encode()).hexdigest()[:10]
        return {"fontname": name, "fontfile": fontfile}
    return {"fontname": "helv"}


def text_width(text, size, buf, fontfile):
    if buf:
        return pymupdf.Font(fontbuffer=buf).text_length(text, fontsize=size)
    if fontfile:
        return pymupdf.Font(fontfile=fontfile).text_length(text, fontsize=size)
    return pymupdf.get_text_length(text, fontname="helv", fontsize=size)


def fit_size(new, start, rect, buf, fontfile):
    size = start
    while size > 4 and text_width(new, size, buf, fontfile) > rect.width + 0.5:
        size -= 0.5
    return size


def exact_plan(doc, page, x, y, text):
    """Before erasing: how to write text with the very font found at (x, y)."""
    name = None
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                r = pymupdf.Rect(s["bbox"])
                if r.x0 - 1 <= x <= r.x1 and abs(s["origin"][1] - y) < 2:
                    name = s["font"]
    if not name:
        return None
    clean = lambda n: re.sub(r"[^a-z0-9]", "", n.split("+")[-1].lower())
    def same(full):  # MuPDF cuts long names short in text results
        full = full.split("+")[-1]
        short = name.split("+")[-1]
        return clean(full) == clean(short) or (len(short) >= 23 and full.startswith(short))
    found = [f for f in page.get_fonts() if same(f[3])]
    if len(found) != 1:
        return None
    xref, kind, enc = found[0][0], found[0][2], found[0][5]
    codes = {}
    for sp in page.get_texttrace():
        if clean(sp["font"]) == clean(name):
            for uni, gid, *_ in sp["chars"]:
                if gid > 0:
                    codes[chr(uni)] = "%04X" % gid
    if kind == "Type0" and enc == "Identity-H":
        if "/CIDToGIDMap" in doc.xref_object(xref) or any(c not in codes for c in text if c != " "):
            return None
        if " " in text and " " not in codes:
            return None
        return xref, "".join(codes[c] for c in text)
    if enc == "WinAnsiEncoding" and all(c in codes or c == " " for c in text):
        return xref, text.encode("cp1252").hex()
    return None

def exact_write(doc, page, plan, x, y, size, color):
    xref, hexcodes = plan
    res = "X%d" % xref
    target, path = page.xref, "Resources/Font/" + res
    kind, val = doc.xref_get_key(page.xref, "Resources")
    if kind == "xref":
        target, path = int(val.split()[0]), "Font/" + res
    kind, val = doc.xref_get_key(target, path.rsplit("/", 1)[0])
    if kind == "xref":
        target, path = int(val.split()[0]), res
    doc.xref_set_key(target, path, "%d 0 R" % xref)
    page.wrap_contents()
    p = pymupdf.Point(x, y) * ~page.transformation_matrix
    data = "q BT /%s %f Tf %f %f %f rg 1 0 0 1 %f %f Tm <%s> Tj ET Q" % (
        res, size, *color, p.x, p.y, hexcodes)
    new = doc.get_new_xref()
    doc.update_object(new, "<<>>")
    doc.update_stream(new, data.encode())
    refs = " ".join("%d 0 R" % c for c in page.get_contents() + [new])
    doc.xref_set_key(page.xref, "Contents", "[%s]" % refs)


def replace_one(doc, pno, rect, new, size, fontfile, color, buf, oy, dx=0.0, dy=0.0):
    page = doc[pno]
    exact = globals().get("match", True)
    kw = font_kw(page, buf, fontfile)
    width = lambda t: text_width(t, size, buf, fontfile)

    # Left edge of the line being edited: wrapped text continues from here.
    left = rect.x0
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            r = pymupdf.Rect(l["bbox"])
            if r.y0 < (rect.y0 + rect.y1) / 2 < r.y1 and r.x0 <= rect.x0 + 1 <= r.x1:
                left = r.x0
    words = page.get_text("words")
    margin = min(page.rect.x1 - 10, max([page.rect.x1 - 36] + [w[2] for w in words]))
    # Do not run into other text further right on the same row.
    right = min([margin] + [w[0] - 3 for w in words
                if w[0] > rect.x1 + 1 and w[1] < oy - 2 < w[3]])

    lines, cur, start = [], "", rect.x0
    # Stop at a table or box border, if one is drawn to the right.
    mid = (rect.y0 + rect.y1) / 2
    for d in page.get_drawings():
        for item in d["items"]:
            xs = []
            if item[0] == "l" and abs(item[1].x - item[2].x) < 1:
                if min(item[1].y, item[2].y) <= mid <= max(item[1].y, item[2].y):
                    xs = [item[1].x]
            elif item[0] == "re" and item[1].y0 <= mid <= item[1].y1:
                xs = [item[1].x0, item[1].x1]
            for x in xs:
                if x > rect.x1 - 1:
                    margin = min(margin, x - 3)
                    right = min(right, x - 3)

    # Cut words that are wider than a whole line (long text with no spaces).
    pieces = []
    for word in re.findall(r"\S+\s*", new):
        while len(word) > 1 and width(word.rstrip()) > margin - left:
            n = 1
            while n < len(word) and width(word[:n + 1]) <= min(margin - left, right - rect.x0):
                n += 1
            pieces.append(word[:n])
            word = word[n:]
        pieces.append(word)

    for word in pieces:
        if width((cur + word).rstrip()) > right - start and (cur or start > left):
            lines.append((start, cur.rstrip()))
            cur, start, right = "", left, margin
        cur += word
    lines.append((start, cur.rstrip()))

    plans = [exact_plan(doc, page, rect.x0 + 1, oy, t) if exact and t else None
             for _, t in lines]
    erase(page, rect)

    step, fits = size * 1.25, True
    others = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
    for k, ((x, t), plan) in enumerate(zip(lines, plans)):
        y = oy + k * step
        end = x + width(t)
        if k:  # is the space below free?
            area = pymupdf.Rect(x, y - size * 0.7, end, y + size * 0.1)
            if y > page.rect.y1 - 5 or any(area.intersects(o) for o in others):
                fits = False
        if end > page.rect.x1 - 5:
            fits = False
        if not t:
            continue
        if plan:
            exact_write(doc, page, plan, x + dx, y + dy, size, color)
        else:
            page.insert_text((x + dx, y + dy), t, fontsize=size, color=color, **kw)
    st.session_state["wrap_box"] = (
        min(x for x, _ in lines) + dx, oy - size + dy,
        max(x + width(t) for x, t in lines) + dx,
        oy + (len(lines) - 1) * step + size * 0.3 + dy)
    return fits


def line_specs(doc, page, new_lines, lines, match, fonts, choice_file):
    step = (lines[-1]["y"] - lines[-2]["y"]) if len(lines) > 1 else lines[0]["size"] * 1.2
    specs = []
    for i, t in enumerate(new_lines):
        if i < len(lines):
            o, y = lines[i], lines[i]["y"]
        else:
            o = lines[-1]
            y = o["y"] + step * (i - len(lines) + 1)
        buf, ff = None, choice_file
        if match:
            if t.strip():
                buf = embedded_font(doc, page, o["font"], t)
            if fonts:
                ff = fonts[default_font(o["font"], fonts, o["bold"], o["italic"])]
        specs.append({"text": t, "x": o["x"], "y": y, "size": o["size"],
                      "color": o["color"], "buf": buf, "fontfile": ff})
    return specs


def fit_lines(specs, start, base, limit):
    size = start
    while size > 4:
        d = size - base
        if all(s["x"] + text_width(s["text"], max(4, s["size"] + d), s["buf"], s["fontfile"]) <= limit
               for s in specs if s["text"].strip()):
            break
        size -= 0.5
    return size


def replace_lines(doc, pno, rect, specs, delta, dx=0.0, dy=0.0):
    page = doc[pno]
    limit = page.rect.x1 - 5
    fits = all(s["x"] + dx + text_width(s["text"], max(4, s["size"] + delta), s["buf"], s["fontfile"]) <= limit
               for s in specs if s["text"].strip())
    erase(page, rect)
    for i, s in enumerate(specs):
        if not s["text"].strip():
            continue
        kw = font_kw(page, s["buf"], s["fontfile"], str(i))
        page.insert_text((s["x"] + dx, s["y"] + dy), s["text"],
                         fontsize=max(4, s["size"] + delta), color=s["color"], **kw)
    return fits


def nudge(a, b):
    st.session_state.dx += a
    st.session_state.dy += b


def erase(page, rect):
    # Erase a thin middle band of EACH line inside rect, so neighbours survive.
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            r = pymupdf.Rect(l["bbox"])
            if not rect.y0 <= (r.y0 + r.y1) / 2 <= rect.y1:
                continue
            x0, x1 = max(r.x0, rect.x0), min(r.x1, rect.x1)
            if x1 - x0 < 1:
                continue
            h = r.height
            page.add_redact_annot(pymupdf.Rect(x0 + 0.3, r.y0 + h * 0.4,
                                               x1 - 0.3, r.y1 - h * 0.4), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)


def find_rects(page, find):
    chars = []
    for b in page.get_text("rawdict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                for c in s["chars"]:
                    chars.append((c["origin"][1], c["bbox"][0], c["c"],
                                  pymupdf.Rect(c["bbox"]), s["size"]))
    rows = []
    for ch in sorted(chars, key=lambda c: c[0]):
        if rows and ch[0] - rows[-1][-1][0] < 2:
            rows[-1].append(ch)
        else:
            rows.append([ch])
    target, out = " ".join(find.lower().split()), []
    if not target:
        return out
    for row in rows:
        text, boxes, prev = "", [], None
        for _, x, c, box, size in sorted(row, key=lambda c: c[1]):
            c = " " if c.isspace() else c.lower()[:1]
            if prev:
                if c == prev[0] and abs(x - prev[1].x0) < 1:
                    continue
                if x - prev[1].x1 > size * 0.25 and c != " " and prev[0] != " ":
                    text += " "
                    boxes.append(None)
            prev = (c, box)
            if c == " " and text.endswith(" "):
                continue
            text += c
            boxes.append(box)
        i = text.find(target)
        while i >= 0:
            end = i + len(target)
            part = ((i > 0 and text[i-1].isalnum() and target[0].isalnum()) or
                    (end < len(text) and text[end].isalnum() and target[-1].isalnum()))
            if not part:
                r = pymupdf.Rect()
                for box in boxes[i:end]:
                    if box:
                        r |= box
                out.append(r)
            i = text.find(target, end)
    return out


def normalize(data):
    # Turn rotated pages upright so the boxes and new text line up.
    d = pymupdf.open(stream=data, filetype="pdf")
    if d.needs_pass:
        raise ValueError("password protected")
    if not any(p.rotation for p in d):
        return data
    for p in d:
        if p.rotation:
            p.remove_rotation()
    return d.tobytes(garbage=3, deflate=True)


@st.cache_resource
def pdf_lock():
    # PyMuPDF is not thread safe: let one user's run use it at a time.
    return threading.RLock()


fonts = load_fonts()
if not fonts:
    st.warning("No fonts found in the fonts/ folder. Using Helvetica only.")

if st.session_state.get("flash"):
    st.success(st.session_state.pop("flash"))

f = st.file_uploader("Upload PDF", type="pdf")

if f:
    with pdf_lock():
        # Hash the original upload so saved edits survive Streamlit reruns.
        uploaded_pdf_bytes = f.getvalue()
        uploaded_pdf_hash = hashlib.sha256(uploaded_pdf_bytes).hexdigest()

        if st.session_state.get("upload_hash") != uploaded_pdf_hash or "pdf" not in st.session_state:
            st.session_state.upload_hash = uploaded_pdf_hash
            st.session_state.name = f.name
            try:
                st.session_state.pdf = normalize(uploaded_pdf_bytes)
            except Exception:
                st.session_state.pop("upload_hash", None)
                st.error("This PDF is damaged or password protected. Upload another one.")
                st.stop()
            st.session_state.history = []
            st.session_state.n = 0
            st.session_state.key = None
            st.session_state.fitkey = None
            st.session_state.size = 11.0
            st.session_state.log = []
            st.session_state.dx = 0.0
            st.session_state.dy = 0.0
            st.session_state.last_click = None

        doc = pymupdf.open(stream=st.session_state.pdf, filetype="pdf")
        pno = int(st.number_input("Page", 1, len(doc), 1)) - 1
        page = doc[pno]

        # Scanned pages and "Print to PDF" files can have no real text to edit.
        if not any(p.get_text().strip() for p in doc):
            st.error("This PDF can't be edited: it has no real text, only pictures or shapes "
                     "of letters (common with scans and 'Print to PDF').")
            st.info("Open the original Word file, choose Save As → PDF, and upload that one.")
            st.image(page.get_pixmap(dpi=100).tobytes("png"))
            st.stop()
        if not page.get_text().strip():
            st.warning("This page has no editable text. Try another page.")

        with st.expander("Show text on this page (copy a line into Find)"):
            st.code(page.get_text(), language=None)

        n = st.session_state.n
        find = st.text_input("Find (first line of the text you want to change)",
                             key=f"find_{n}").strip()
        new = st.text_area("Replace with (paste one or many lines)",
                           key=f"new_{n}", height=180) if find else ""
        new = new.strip("\n")
        whole = "\n" in new

        action_bar = st.container()

        rects, blines = [], []
        if find:
            if whole:
                found = find_blocks(page, find)
                rects = [r for r, _ in found]
                blines = [l for _, l in found]
            else:
                rects = find_rects(page, find)

        pick = 0
        fontfile = None
        color = (0, 0, 0)
        buf = None
        info = None
        specs = []

        if rects:
            pick = st.selectbox("Which match?", range(len(rects)),
                                format_func=lambda i: f"Match {i + 1} of {len(rects)}")
            key = (pno, find, pick, whole)
            if st.session_state.get("key") != key:
                st.session_state.key = key
                st.session_state.dx = 0.0
                st.session_state.dy = 0.0
                if whole:
                    l0 = blines[pick][0]
                    st.session_state.info = {"size": l0["size"], "font": l0["font"],
                                             "color": l0["color"], "bold": l0["bold"],
                                             "italic": l0["italic"], "oy": l0["y"]}
                else:
                    st.session_state.info = span_info(page, rects[pick])
                st.session_state.size = st.session_state.info["size"]

            info = st.session_state.info
            color = info["color"]

            if not whole and new:
                tail, rects[pick], room = line_rest(page, rects[pick])
                new += tail

            match = st.checkbox("Match original font", value=True)
            autofit = st.checkbox("Auto-fit size when text changes", value=True)
            st.caption(f"Original font: {info['font']}")

            if fonts:
                names = list(fonts)
                idx = names.index(default_font(info["font"], fonts, info["bold"], info["italic"]))
                choice = st.selectbox("Font (used when 'Match original font' is off)", names,
                                      index=idx, key=f"font_{pno}_{find}_{pick}_{whole}")
                fontfile = fonts[choice]

            if whole:
                if new:
                    nl = new.split("\n")
                    specs = line_specs(doc, page, nl, blines[pick], match, fonts, fontfile)
                    st.caption("Each line uses its own original font, size and color.")
                    if len(nl) > len(blines[pick]):
                        st.caption(f"You have {len(nl) - len(blines[pick])} more line(s) than the original. "
                                   "They are placed below and may overlap other text.")
            elif match and new:
                buf = embedded_font(doc, page, info["font"], new)
                st.caption("Using the PDF's own font." if buf else
                           "Original font can't type these letters. Using the closest lookalike.")

            if autofit and new:
                fk = (key, new, fontfile, match)
                if st.session_state.get("fitkey") != fk:
                    st.session_state.fitkey = fk
                    if whole:
                        st.session_state.size = fit_lines(specs, info["size"], info["size"],
                                                          rects[pick].x1)
                    else:
                        st.session_state.size = info["size"]

        dx = st.session_state.dx
        dy = st.session_state.dy

        pdoc = pymupdf.open(stream=st.session_state.pdf, filetype="pdf")
        ok = True
        if rects and new:
            if whole:
                ok = replace_lines(pdoc, pno, rects[pick], specs,
                                   st.session_state.size - info["size"], dx, dy)
            else:
                ok = replace_one(pdoc, pno, rects[pick], new, st.session_state.size,
                                 fontfile, color, buf, info["oy"], dx, dy)
        ppage = pdoc[pno]

        W, H = ppage.rect.width, ppage.rect.height
        boxes = [[r.x0 / W, r.y0 / H, r.x1 / W, r.y1 / H] for r in rects]


        png = ppage.get_pixmap(dpi=110).tobytes("png")


        edit = None
        if rects and new:
            r = rects[pick]
            if whole:
                d = st.session_state.size - info["size"]
                x0s, x1s, y0s, y1s = [], [], [], []
                for s in specs:
                    if not s["text"].strip():
                        continue
                    sz = max(4, s["size"] + d)
                    x0s.append(s["x"] + dx)
                    x1s.append(s["x"] + dx + text_width(s["text"], sz, s["buf"], s["fontfile"]))
                    y0s.append(s["y"] + dy - sz)
                    y1s.append(s["y"] + dy + sz * 0.3)
                if x0s:
                    edit = [min(x0s) / W, min(y0s) / H, max(x1s) / W, max(y1s) / H]
            else:
                sz = st.session_state.size
                w = text_width(new, sz, buf, fontfile)
                edit = [(r.x0 + dx) / W, (info["oy"] + dy - sz) / H,
                        (r.x0 + dx + w) / W, (info["oy"] + dy + sz * 0.3) / H]

        if edit and not whole:
            x0, y0, x1, y1 = st.session_state["wrap_box"]
            edit = [x0 / W, y0 / H, x1 / W, y1 / H]
        click = preview(img=base64.b64encode(png).decode(), boxes=boxes, pick=pick,
                        size=float(st.session_state.size), edit=edit, key="pv", default=None)
        if click and click.get("id") != st.session_state.get("last_click"):
            st.session_state.last_click = click["id"]
            st.session_state.size = max(4.0, min(72.0, st.session_state.size + float(click.get("delta", 0))))
            st.session_state.dx += float(click.get("mx", 0)) * W
            st.session_state.dy += float(click.get("my", 0)) * H
            st.rerun()

   

        if not ok:
            st.warning("Not enough free space below. Shorten the text or make it smaller.")

        can_enter = bool(rects and new and ok)

        with action_bar:
            c1, c2, c3 = st.columns([1, 1, 3])

            enter_clicked = c1.button(
                "✓ Enter",
                type="primary",
                disabled=not can_enter,
                key="enter_btn"
            )

            undo_clicked = c2.button(
                "↶ Undo",
                disabled=not st.session_state.history,
                key="undo_btn"
            )

    
        if undo_clicked and st.session_state.history:
            st.session_state.pdf = st.session_state.history.pop()
            if st.session_state.log:
                st.session_state.log.pop()
            st.session_state.n += 1
            st.session_state.key = None
            st.session_state.fitkey = None
            st.rerun()

        # Apply PDF edit
        if enter_clicked and can_enter:
            reservation = None
            committed_doc = None

            try:
                # Start from the latest saved PDF.
                committed_doc = pymupdf.open(
                    stream=st.session_state.pdf,
                    filetype="pdf"
                )

                # Apply the requested edit.
                if whole:
                    edit_ok = replace_lines(
                        committed_doc,
                        pno,
                        rects[pick],
                        specs,
                        st.session_state.size - info["size"],
                        dx,
                        dy
                    )
                else:
                    edit_ok = replace_one(
                        committed_doc,
                        pno,
                        rects[pick],
                        new,
                        st.session_state.size,
                        fontfile,
                        color,
                        buf,
                        info["oy"],
                        dx,
                        dy
                    )

                if not edit_ok:
                    st.error("The edit could not be applied. No credit was used.")

                else:
                    updated_pdf = committed_doc.tobytes(
                        garbage=3,
                        deflate=True
                    )

                    reservation = reserve_usage(
                        db, email, "pdf_edit", premium
                    )

                    if not reservation["allowed"]:
                        # scroll_to_limit
                        import time
                        import streamlit.components.v1 as scroll_js
                        scroll_js.html(f"""<script>
                        // {time.time()}
                        setTimeout(() => {{
                          const spot = window.frameElement;
                          spot.style.scrollMarginTop = '70px';
                          spot.scrollIntoView({{behavior: 'smooth', block: 'start'}});
                        }}, 600);
                        </script>""", height=1)
                        st.error(
                            "You've reached your weekly limit of 10 PDF edits. Your limit resets on Monday."
                        )

                        st.info(
                            "Upgrade to Premium for ₹79/month "
                            "and get unlimited PDF editing."
                        )

                        go_to_premium("pdf_show_paywall", paywall, db, email)

                    else:
                        st.session_state.history.append(
                            st.session_state.pdf
                        )

                        st.session_state.pdf = updated_pdf

                        st.session_state.log.append(
                            f"{find[:30]} → {new.splitlines()[0][:30]}"
                        )

                        finish_usage(
                            db, email, reservation["id"], True
                        )

                        st.session_state.n += 1
                        st.session_state.key = None
                        st.session_state.flash = "Edit applied successfully."

                        st.rerun()

            except Exception:
                if reservation and reservation["id"]:
                    finish_usage(
                        db, email, reservation["id"], False
                    )
                raise

            finally:
                if committed_doc:
                    committed_doc.close()

        if st.session_state.log:
            st.subheader(f"Applied edits ({len(st.session_state.log)})")
            for i, c in enumerate(st.session_state.log, 1):
                st.write(f"{i}. {c}")
            out = pymupdf.open(stream=st.session_state.pdf, filetype="pdf")
            for pg in out:
                pg.insert_text((20, pg.rect.height - 12), "Edited with ClausLens",
                               fontsize=8, color=(0.4, 0.4, 0.4))
            st.download_button("Download edited PDF", out.tobytes(),
                               f"{Path(f.name).stem}_edited.pdf", mime="application/pdf")