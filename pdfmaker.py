import glob
from fpdf import FPDF

def find_font(pattern):
    hits = sorted(glob.glob(pattern))
    return hits[0] if hits else None

def make_pdf2(rows, sigs, lang):
    base = "/usr/share/fonts/truetype/noto/"
    fonts = {
        "Telugu": find_font(base + "NotoSansTelugu*.ttf"),
        "Hindi": find_font(base + "NotoSansDevanagari*.ttf"),
        "English": find_font(base + "NotoSans-Regular.ttf"),
    }
    if not fonts[lang]:
        raise RuntimeError(f"{lang} font not found. Run: sudo apt install fonts-noto-core")
    titles = {"Telugu": "పూరించిన ఫారం", "Hindi": "भरा हुआ फॉर्म", "English": "Filled Form"}
    pdf = FPDF()
    pdf.add_page()
    loaded = []
    for name, path in fonts.items():
        if path:
            pdf.add_font(name, fname=path)
            loaded.append(name)
    pdf.set_fallback_fonts([n for n in loaded if n != lang])
    pdf.set_text_shaping(True)
    pdf.set_font(lang, size=14)
    pdf.multi_cell(0, 10, titles[lang], new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    for name, val in rows:
        pdf.multi_cell(0, 9, f"{name}: {val}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
    for s in sigs:
        pdf.ln(8)
        pdf.multi_cell(0, 9, f"{s}: ______________________", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())