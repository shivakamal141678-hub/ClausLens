import fitz

def replace_text(page, old, new):
    doc = page.parent
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                chars = span["chars"]
                i = "".join(c["c"] for c in chars).find(old)
                if i == -1:
                    continue
                rect = fitz.Rect(chars[i]["bbox"])
                for c in chars[i:i + len(old)]:
                    rect |= fitz.Rect(c["bbox"])
                pad = rect.height * 0.2
                rect.y0 += pad
                rect.y1 -= pad
                name, buf = "helv", None
                for f in page.get_fonts(full=True):
                    if f[3].split("+")[-1] == span["font"]:
                        data = doc.extract_font(f[0])[3]
                        if data:
                            font = fitz.Font(fontbuffer=data)
                            if all(font.has_glyph(ord(ch)) for ch in new):
                                name, buf = f"F{f[0]}", data
                        break
                page.add_redact_annot(rect)
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                                      graphics=fitz.PDF_REDACT_LINE_ART_NONE)
                if buf:
                    page.insert_font(fontname=name, fontbuffer=buf)
                page.insert_text(chars[i]["origin"], new, fontname=name,
                                 fontsize=span["size"],
                                 color=fitz.sRGB_to_pdf(span["color"]))
                return buf is not None
    return None
