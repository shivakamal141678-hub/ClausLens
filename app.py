import hashlib
import json, os, re, time
from datetime import datetime

import streamlit as st
from google import genai
from PIL import Image, ImageOps

from photo import photo_ui
from details import bulk_add_ui

# ---------- Google login ----------
if not st.user.is_logged_in:
    st.title("Form Helper")
    st.button("Log in with Google", on_click=st.login)
    st.stop()

USER = st.user.email
os.makedirs("users", exist_ok=True)
PROFILE_FILE = f"users/{USER}.profile.json"

st.sidebar.caption(f"Logged in as {USER}")
if st.sidebar.button("Log out"):
    st.logout()

# ---------- Gemini ----------
api_key = st.secrets.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY")
if not api_key:
    st.error("Gemini API key is not configured.")
    st.stop()

client = genai.Client(api_key=api_key)
MODEL = "gemini-3.5-flash-lite"
DAILY_LIMIT = 20  # forms per user per day

STANDARD = {
    "full_name": "Full name", "father_name": "Father's name",
    "mother_name": "Mother's name", "spouse_name": "Spouse's name",
    "date_of_birth": "Date of birth", "gender": "Gender", "age": "Age",
    "phone": "Phone", "alt_phone": "Alternate phone", "email": "Email",
    "address": "Address", "village_town": "Village / town",
    "mandal": "Mandal", "district": "District", "state": "State",
    "pincode": "Pincode", "occupation": "Occupation", "education": "Education",
}

def load_profile():
    p = {}
    if os.path.exists(PROFILE_FILE):
        with open(PROFILE_FILE, encoding="utf-8") as f:
            p = json.load(f)
    if "name" in p and not p.get("full_name"):
        p["full_name"] = p.pop("name")
    for k in STANDARD:
        p.setdefault(k, "")
    return p

def save_profile(p):
    with open(PROFILE_FILE, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False)

def use_one_scan():
    path = f"users/{USER}.usage.json"
    today = datetime.now().strftime("%Y-%m-%d")
    data = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    count = data.get(today, 0)
    if count >= DAILY_LIMIT:
        return False
    with open(path, "w") as f:
        json.dump({today: count + 1}, f)
    return True

def to_key(text):
    return re.sub(r"\W+", "_", text.strip().lower())

def pretty(k):
    return STANDARD.get(k, k.replace("_", " ").title())

def ask_gemini(contents):
    for attempt in range(4):
        try:
            return client.models.generate_content(
                model=MODEL,
                contents=contents,
                config={"response_mime_type": "application/json"},
            )
        except Exception as e:
            print("Gemini error:", e)
            time.sleep(5 * (attempt + 1))
    st.error("Google is busy right now. Wait a minute, then refresh the page and upload again.")
    st.stop()

def circle_html(pct, missing):
    color = "#e5484d" if pct < 40 else "#f5a524" if pct < 80 else "#30a46c"
    return f"""
    <div style="display:flex;align-items:center;gap:14px;margin-bottom:8px">
      <div style="width:90px;height:90px;border-radius:50%;
           background:conic-gradient({color} {pct}%, #3a3a3a 0);
           display:flex;align-items:center;justify-content:center">
        <div style="width:68px;height:68px;border-radius:50%;background:#fff;
             display:flex;align-items:center;justify-content:center;
             font-weight:700;font-size:20px;color:#0B1230">{pct}%</div>
      </div>
      <div style="font-size:14px">Profile complete<br>
        <span style="opacity:0.7">{len(missing)} still missing</span></div>
    </div>"""

profile = load_profile()

# ---------- sidebar ----------
st.sidebar.header("My details (saved once)")
progress_box = st.sidebar.empty()

for k in list(profile.keys()):
    profile[k] = st.sidebar.text_input(pretty(k), profile[k], key=f"p_{k}")

st.sidebar.caption("Add a detail (value can be empty for now)")
new_k = st.sidebar.text_input("Detail name", key="new_k")
new_v = st.sidebar.text_input("Its value", key="new_v")
if st.sidebar.button("Add / Save details"):
    if new_k.strip():
        profile[to_key(new_k)] = new_v.strip()
    save_profile(profile)
    st.sidebar.success("Saved. Refresh the page to see the new detail.")

bulk_add_ui(profile, save_profile, to_key, STANDARD)
photo_ui(USER)

filled = sum(1 for v in profile.values() if v.strip())
total = len(profile)
pct = round(100 * filled / total) if total else 0
missing = [pretty(k) for k, v in profile.items() if not v.strip()]
progress_box.markdown(circle_html(pct, missing), unsafe_allow_html=True)
if missing:
    st.sidebar.caption("Still missing: " + ", ".join(missing))

# ---------- main ----------
st.title("Form Helper")
uploaded = st.file_uploader("Upload a photo of the form", type=["jpg", "jpeg", "png"])

if uploaded:
    img = ImageOps.exif_transpose(Image.open(uploaded))
    st.image(img, width=300)
    pre = hashlib.md5(uploaded.getvalue()).hexdigest()[:10]

    if st.session_state.get("file") != pre:
        if not use_one_scan():
            st.warning("You have reached today's limit. Please try again tomorrow.")
            st.stop()
        known = {k: v for k, v in profile.items() if v}
        now = datetime.now()
        known["today_date_use_only_for_application_or_form_date"] = now.strftime("%d/%m/%Y")
        known["current_time"] = now.strftime("%I:%M %p")
        prompt = f"""Look at this form. List every blank the person must fill in.
Saved details of the person: {json.dumps(known, ensure_ascii=False)}
Return JSON only: a list of objects with
"field_en", "field_te", "field_hi", "box" (the empty area where the answer is written, as [ymin, xmin, ymax, xmax] on a 0-1000 scale), "type" (text, number, date, signature, or photo for a passport-size photo box),
and "value": fill it from the saved details only if it clearly matches, otherwise null. Never guess or invent any value: if a detail is not in the saved details, return null. If the form has a box for a passport-size photo (for example Affix photo, Paste photo here, Passport size photo), include it as its own item with type photo, field_en Passport photo, value null, and its box. Write every value in English exactly as saved, even if the form is in Telugu or Hindi. field_en must always be an English translation of the blank, even if the form is not in English."""
        with st.spinner("Reading the form..."):
            small = img.copy()
            small.thumbnail((1400, 1400))
            resp = ask_gemini([small, prompt])
        try:
            st.session_state["fields"] = json.loads(resp.text)
        except (json.JSONDecodeError, TypeError):
            st.error("Could not read this form. Try a clearer photo.")
            st.stop()
        st.session_state["file"] = pre

    to_remember = {}
    for i, f in enumerate(st.session_state["fields"]):
        if f["type"] in ("signature", "photo"):
            continue
        key = f"{pre}_f{i}"
        label = f'{f["field_en"]} ({f.get("field_te", "")})'
        if key not in st.session_state:
            st.session_state[key] = f.get("value") or ""
        val = st.text_input(label, key=key)
        sensitive = re.search(r"aadhaar|aadhar|\bpan\b|account|ifsc|caste|religion", f["field_en"], re.I)
        if f["type"] == "text" and val.strip() and not sensitive:
            to_remember[to_key(f["field_en"])] = val.strip()

    if st.button("Remember these answers for next time"):
        profile.update(to_remember)
        save_profile(profile)
        st.success("Saved. Refresh the page to see them in the sidebar.")

    from overlay import overlay_pdf
    vals = [
        "" if f["type"] in ("signature", "photo") else str(st.session_state.get(f"{pre}_f{i}") or "")
        for i, f in enumerate(st.session_state["fields"])
    ]
    preview = None
    try:
        pdf_bytes, preview = overlay_pdf(img, st.session_state["fields"], vals, USER)
        st.image(preview, caption="Preview: answers on your form", use_container_width=True)
        st.download_button(
            "Download form with answers (print)",
            data=pdf_bytes,
            file_name="form_with_answers.pdf",
            mime="application/pdf",
            key="ov",
        )
    except Exception as e:
        st.error(f"Could not place answers on the form: {e}")

    if preview is not None:
        import io
        png = io.BytesIO()
        preview.save(png, format="PNG")
        st.download_button("Download as image (PNG)", data=png.getvalue(),
                           file_name="form_with_answers.png", mime="image/png", key="ovpng")

    fl = st.session_state["fields"]
    st.info(f"{len(fl)} blanks found | {sum(1 for f in fl if f.get('box'))} have positions | "
            f"{sum(1 for i, f in enumerate(fl) if st.session_state.get(f'{pre}_f{i}'))} have an answer")
