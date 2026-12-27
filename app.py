
import hashlib
import json
import os
import re
import time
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
DAILY_LIMIT = 20


STANDARD = {
    "full_name": "Full name",
    "father_name": "Father's name",
    "mother_name": "Mother's name",
    "spouse_name": "Spouse's name",
    "date_of_birth": "Date of birth",
    "gender": "Gender",
    "age": "Age",
    "phone": "Phone",
    "alt_phone": "Alternate phone",
    "email": "Email",
    "address": "Address",
    "village_town": "Village / town",
    "mandal": "Mandal",
    "district": "District",
    "state": "State",
    "pincode": "Pincode",
    "occupation": "Occupation",
    "education": "Education",
}


# ---------- Profile ----------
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


# ---------- Local profile matching ----------
def match_saved_value(field_name, profile):

    def normalise(s):
        return re.sub(r"[^a-z0-9]", "", str(s).lower())

    label = normalise(field_name)

    aliases = {
        "full_name": [
            "name",
            "applicant name",
            "full name",
            "name of applicant",
            "candidate name",
        ],
        "father_name": [
            "father name",
            "father's name",
            "name of father",
        ],
        "mother_name": [
            "mother name",
            "mother's name",
            "name of mother",
        ],
        "spouse_name": [
            "spouse name",
            "husband name",
            "wife name",
        ],
        "date_of_birth": [
            "date of birth",
            "dob",
            "birth date",
        ],
        "gender": ["gender", "sex"],
        "age": ["age"],
        "phone": [
            "phone",
            "mobile",
            "mobile number",
            "phone number",
            "contact number",
        ],
        "alt_phone": [
            "alternate phone",
            "alternative mobile",
        ],
        "email": [
            "email",
            "email address",
        ],
        "address": [
            "address",
            "residential address",
            "permanent address",
        ],
        "village_town": [
            "village",
            "town",
            "village town",
        ],
        "mandal": [
            "mandal",
            "taluk",
            "taluka",
        ],
        "district": ["district"],
        "state": ["state"],
        "pincode": [
            "pincode",
            "pin code",
            "postal code",
        ],
        "occupation": [
            "occupation",
            "profession",
        ],
        "education": [
            "education",
            "qualification",
        ],
    }

    for key, names in aliases.items():
        if label in [normalise(name) for name in names]:
            value = profile.get(key, "")
            return value or None

    # Exact matching for custom profile fields.
    for key, value in profile.items():
        if value and normalise(key) == label:
            return value

    return None


# ---------- Gemini request ----------
def ask_gemini(contents):
    for attempt in range(4):
        try:
            return client.models.generate_content(
                model=MODEL,
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                },
            )

        except Exception as e:
            print("Gemini error:", e)
            time.sleep(5 * (attempt + 1))

    st.error(
        "Google is busy right now. Wait a minute, "
        "then refresh the page and upload again."
    )
    st.stop()


# ---------- Progress circle ----------
def circle_html(pct, missing):

    color = (
        "#e5484d" if pct < 40
        else "#f5a524" if pct < 80
        else "#30a46c"
    )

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
    </div>
    """


profile = load_profile()


# ---------- Sidebar ----------
st.sidebar.header("My details (saved once)")
progress_box = st.sidebar.empty()

for k in list(profile.keys()):
    profile[k] = st.sidebar.text_input(
        pretty(k),
        profile[k],
        key=f"p_{k}",
    )

st.sidebar.caption("Add a detail (value can be empty for now)")

new_k = st.sidebar.text_input("Detail name", key="new_k")
new_v = st.sidebar.text_input("Its value", key="new_v")

if st.sidebar.button("Add / Save details"):

    if new_k.strip():
        profile[to_key(new_k)] = new_v.strip()

    save_profile(profile)

    st.sidebar.success(
        "Saved. Refresh the page to see the new detail."
    )


bulk_add_ui(profile, save_profile, to_key, STANDARD)
photo_ui(USER)


filled = sum(1 for v in profile.values() if v.strip())
total = len(profile)

pct = round(100 * filled / total) if total else 0

missing = [
    pretty(k)
    for k, v in profile.items()
    if not v.strip()
]

progress_box.markdown(
    circle_html(pct, missing),
    unsafe_allow_html=True,
)

if missing:
    st.sidebar.caption(
        "Still missing: " + ", ".join(missing)
    )


# ---------- Main ----------
st.title("Form Helper")

uploaded = st.file_uploader(
    "Upload a photo of the form",
    type=["jpg", "jpeg", "png"],
)


if uploaded:

    img = ImageOps.exif_transpose(
        Image.open(uploaded)
    )

    st.image(img, width=300)

    pre = hashlib.md5(
        uploaded.getvalue()
    ).hexdigest()[:10]


    # ---------- Read form ----------
    if st.session_state.get("file") != pre:

        if not use_one_scan():
            st.warning(
                "You have reached today's limit. "
                "Please try again tomorrow."
            )
            st.stop()

        prompt = """
Read this form and identify every blank the applicant must fill.

Return JSON only: a list of objects containing:
- field_en: short English label for the blank
- box: [ymin, xmin, ymax, xmax] coordinates on a 0-1000 scale
- type: text, number, date, signature, or photo

Include passport-size photo boxes as type photo.
Identify signature boxes as type signature.
Do not return Hindi or Telugu translations.
Do not return answers or personal information.
Keep labels short and coordinates accurate.
"""

        with st.spinner("Reading the form..."):

            small = img.copy()
            small.thumbnail((1400, 1400))

            resp = ask_gemini([
                small,
                prompt,
            ])

        try:

            fields = json.loads(resp.text)

            if not isinstance(fields, list):
                raise ValueError("Invalid form response")

            # Fill saved values locally without sending
            # the user's profile to Gemini.
            for f in fields:

                if not isinstance(f, dict):
                    raise ValueError("Invalid field")

                f["value"] = match_saved_value(
                    f.get("field_en", ""),
                    profile,
                )

                f.setdefault("type", "text")

            st.session_state["fields"] = fields

        except (json.JSONDecodeError, TypeError, ValueError):
            st.error(
                "Could not read this form. Try a clearer photo."
            )
            st.stop()

        st.session_state["file"] = pre


    # ---------- Edit answers ----------
    to_remember = {}

    for i, f in enumerate(st.session_state["fields"]):

        if f["type"] in ("signature", "photo"):
            continue

        key = f"{pre}_f{i}"

        label = f["field_en"]

        if key not in st.session_state:
            st.session_state[key] = f.get("value") or ""

        val = st.text_input(
            label,
            key=key,
        )

        sensitive = re.search(
            r"aadhaar|aadhar|\bpan\b|account|ifsc|caste|religion",
            f["field_en"],
            re.I,
        )

        if f["type"] == "text" and val.strip() and not sensitive:
            to_remember[to_key(f["field_en"])] = val.strip()


    # ---------- Remember answers ----------
    if st.button("Remember these answers for next time"):

        profile.update(to_remember)
        save_profile(profile)

        st.success(
            "Saved. Refresh the page to see them in the sidebar."
        )


    # ---------- PDF overlay ----------
    from overlay import overlay_pdf

    vals = [
        ""
        if f["type"] in ("signature", "photo")
        else str(
            st.session_state.get(f"{pre}_f{i}") or ""
        )
        for i, f in enumerate(st.session_state["fields"])
    ]

    preview = None

    try:

        pdf_bytes, preview = overlay_pdf(
            img,
            st.session_state["fields"],
            vals,
            USER,
        )

        st.image(
            preview,
            caption="Preview: answers on your form",
            use_container_width=True,
        )

        st.download_button(
            "Download form with answers (print)",
            data=pdf_bytes,
            file_name="form_with_answers.pdf",
            mime="application/pdf",
            key="ov",
        )

    except Exception as e:

        st.error(
            f"Could not place answers on the form: {e}"
        )


    # ---------- PNG download ----------
    if preview is not None:

        import io

        png = io.BytesIO()
        preview.save(png, format="PNG")

        st.download_button(
            "Download as image (PNG)",
            data=png.getvalue(),
            file_name="form_with_answers.png",
            mime="image/png",
            key="ovpng",
        )


    # ---------- Summary ----------
    fl = st.session_state["fields"]

    st.info(
        f"{len(fl)} blanks found | "
        f"{sum(1 for f in fl if f.get('box'))} have positions | "
        f"{sum(1 for i, f in enumerate(fl) if st.session_state.get(f'{pre}_f{i}'))} have an answer"
    )
