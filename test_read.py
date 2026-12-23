import json
import streamlit as st
from google import genai
from PIL import Image, ImageDraw, ImageOps

st.title("Blank finder test")
c = genai.Client()
up = st.file_uploader("Upload a form", type=["jpg", "jpeg", "png"])

if up:
    img = ImageOps.exif_transpose(Image.open(up)).convert("RGB")
    small = img.copy()
    small.thumbnail((1400, 1400))
    prompt = """List every blank on this form where a person writes something.
Return JSON only: a list of objects with "field_en", "type" (text, number, date, checkbox, signature, photo),
and "box" as [ymin, xmin, ymax, xmax] on a 0-1000 scale covering the empty writing space
(the line or box where the answer goes, not the printed label)."""
    with st.spinner("Reading..."):
        r = c.models.generate_content(model="gemini-3.5-flash-lite", contents=[small, prompt],
                                      config={"response_mime_type": "application/json"})
    fields = json.loads(r.text)
    W, H = img.size
    d = ImageDraw.Draw(img)
    n = 0
    for f in fields:
        b = f.get("box")
        if b and len(b) == 4:
            n += 1
            y0, x0, y1, x1 = b
            d.rectangle([x0 * W / 1000, y0 * H / 1000, x1 * W / 1000, y1 * H / 1000],
                        outline=(255, 0, 0), width=3)
    st.write(f"{len(fields)} blanks found, {n} with positions")
    st.image(img, use_container_width=True)