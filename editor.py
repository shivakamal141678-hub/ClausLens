from comp import declare
import base64
import hashlib
from pathlib import Path
from billing import paywall
from plan_ui import render_premium_benefits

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

if premium:
    st.caption("Premium · Unlimited PDF edits")
else:
    st.caption(f"Free plan · {remaining}/{limit} edits remaining today")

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
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                if pymupdf.Rect(s["bbox"]).intersects(rect):
                    fl = s["flags"]
                    return {"size": round(s["size"], 1), "font": s["font"],
                            "color": pymupdf.sRGB_to_pdf(s["color"]),
                            "bold": bool(fl & 16), "italic": bool(fl & 2),
                            "oy": s["origin"][1]}
    return {"size": 11.0, "font": "unknown", "color": (0, 0, 0),
            "bold": False, "italic": False, "oy": rect.y1 - 2}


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
    o = orig.split("+")[-1].lower()
    if not o or o == "unknown":
        return None
    for t in page.get_fonts():
        xref, ext, base = t[0], t[1], t[3]
        if o in base.lower() and ext in ("ttf", "otf"):
            try:
                buf = doc.extract_font(xref)[3]
                font = pymupdf.Font(fontbuffer=buf)
                if all(font.has_glyph(ord(c)) for c in text if not c.isspace()):
                    return buf
            except Exception:
                pass
    return None


def find_blocks(page, find):
    out, seen = [], []
    blocks = page.get_text("dict")["blocks"]
    for h in page.search_for(find):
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
    if buf:
        page.insert_font(fontname="orig" + tag, fontbuffer=buf)
        return {"fontname": "orig" + tag}
    if fontfile:
        return {"fontname": "cf" + tag, "fontfile": fontfile}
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


def replace_one(doc, pno, rect, new, size, fontfile, color, buf, oy, dx=0.0, dy=0.0):
    page = doc[pno]
    page.add_redact_annot(rect, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    kw = font_kw(page, buf, fontfile)
    page.insert_text((rect.x0 + dx, oy + dy), new, fontsize=size, color=color, **kw)
    return True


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
    page.add_redact_annot(rect, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    for i, s in enumerate(specs):
        if not s["text"].strip():
            continue
        kw = font_kw(page, s["buf"], s["fontfile"], str(i))
        page.insert_text((s["x"] + dx, s["y"] + dy), s["text"],
                         fontsize=max(4, s["size"] + delta), color=s["color"], **kw)
    return fits


def all_hits(page, find):
    return [r for r in page.search_for(find) if find in page.get_textbox(r)]


def replace_all(doc, find, new, fonts, match, choice_file, autofit):
    count = 0
    for page in doc:
        hits = sorted(all_hits(page, find), key=lambda r: (r.y0, r.x0), reverse=True)
        for i, r in enumerate(hits):
            info = span_info(page, r)
            tail, erase, room = line_rest(page, r)
            text = new + tail
            fontfile, buf = choice_file, None
            if match:
                if fonts:
                    fontfile = fonts[default_font(info["font"], fonts, info["bold"], info["italic"])]
                buf = embedded_font(doc, page, info["font"], text)
            size = fit_size(text, info["size"], room, buf, fontfile) if autofit else info["size"]
            page.add_redact_annot(erase, fill=False)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
            kw = font_kw(page, buf, fontfile, f"a{i}")
            page.insert_text((r.x0, info["oy"]), text, fontsize=size, color=info["color"], **kw)
            count += 1
    return count


def nudge(a, b):
    st.session_state.dx += a
    st.session_state.dy += b


fonts = load_fonts()
if not fonts:
    st.warning("No fonts found in the fonts/ folder. Using Helvetica only.")

if st.session_state.get("flash"):
    st.success(st.session_state.pop("flash"))

f = st.file_uploader("Upload PDF", type="pdf")

if f:
    # Hash the original upload so saved edits survive Streamlit reruns.
    uploaded_pdf_bytes = f.getvalue()
    uploaded_pdf_hash = hashlib.sha256(uploaded_pdf_bytes).hexdigest()

    if st.session_state.get("upload_hash") != uploaded_pdf_hash or "pdf" not in st.session_state:
        st.session_state.upload_hash = uploaded_pdf_hash
        st.session_state.name = f.name
        st.session_state.pdf = uploaded_pdf_bytes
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
            rects = page.search_for(find)

    pick = 0
    fontfile = None
    color = (0, 0, 0)
    buf = None
    info = None
    specs = []

    if rects:
        pick = st.selectbox("Change which one? (tick the box below the preview for all)", range(len(rects)),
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

        typed = new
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
                    st.session_state.size = fit_size(new, info["size"], room,
                                                     buf, fontfile)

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

    click = preview(img=base64.b64encode(png).decode(), boxes=boxes, pick=pick,
                    size=float(st.session_state.size), edit=edit, key="pv", default=None)
    if click and click.get("id") != st.session_state.get("last_click"):
        st.session_state.last_click = click["id"]
        st.session_state.size = max(4.0, min(72.0, float(click["size"])))
        st.session_state.dx += float(click.get("mx", 0)) * W
        st.session_state.dy += float(click.get("my", 0)) * H
        st.rerun()

   

    if not ok:
        st.warning("Text runs off the page at this size. Pinch the blue box smaller.")

    can_enter = bool(rects and new and ok)
    all_pages = False
    if rects and new and not whole:
        all_pages = st.checkbox(f"Change all {sum(len(all_hits(pg, find)) for pg in doc)} matches in this PDF")
        if all_pages:
            found = [len(all_hits(pg, find)) for pg in doc]
            st.info(f"{sum(found)} matches on {sum(1 for n in found if n)} pages will change.")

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
            if all_pages:
                edit_ok = replace_all(committed_doc, find, typed, fonts, match, fontfile, autofit) > 0
            elif whole:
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
                        "You've reached your daily limit of 10 PDF edits."
                    )

                    st.info(
                        "Upgrade to Premium for ₹69/month "
                        "and get unlimited PDF editing."
                    )

                    with st.expander("Upgrade to Premium – ₹69/month", expanded=True):
                        render_premium_benefits()
                        paywall(db, email)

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