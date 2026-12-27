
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


# ==================================================
# GOOGLE LOGIN
# ==================================================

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


# ==================================================
# GEMINI CONFIGURATION
# ==================================================

api_key = (
    st.secrets.get("GEMINI_API_KEY")
    or os.getenv("GEMINI_API_KEY")
)

if not api_key:
    st.error("Gemini API key is not configured.")
    st.stop()

client = genai.Client(api_key=api_key)

MODEL = "gemini-3.5-flash-lite"
DAILY_LIMIT = 20


# ==================================================
# STANDARD PROFILE FIELDS
# ==================================================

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


# ==================================================
# PROFILE ALIASES
# ==================================================

PROFILE_ALIASES = {
    "full_name": [
        "name",
        "full name",
        "applicant name",
        "name of applicant",
        "candidate name",
        "applicant full name",
    ],

    "father_name": [
        "father name",
        "father's name",
        "name of father",
        "father full name",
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

    "gender": [
        "gender",
        "sex",
    ],

    "age": [
        "age",
    ],

    "phone": [
        "phone",
        "mobile",
        "mobile number",
        "phone number",
        "contact number",
        "applicant mobile number",
    ],

    "alt_phone": [
        "alternate phone",
        "alternative mobile",
        "alternate mobile number",
    ],

    "email": [
        "email",
        "email address",
    ],

    "address": [
        "address",
        "residential address",
        "permanent address",
        "present address",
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

    "district": [
        "district",
    ],

    "state": [
        "state",
    ],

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
        "educational qualification",
    ],
}


# ==================================================
# PROFILE FUNCTIONS
# ==================================================

def load_profile():
    profile = {}

    if os.path.exists(PROFILE_FILE):
        try:
            with open(PROFILE_FILE, encoding="utf-8") as f:
                profile = json.load(f)

            if not isinstance(profile, dict):
                profile = {}

        except (json.JSONDecodeError, OSError):
            profile = {}

    if "name" in profile and not profile.get("full_name"):
        profile["full_name"] = profile.pop("name")

    for key in STANDARD:
        profile.setdefault(key, "")

    return profile


def save_profile(profile):
    with open(PROFILE_FILE, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False)


def to_key(text):
    return re.sub(r"\W+", "_", text.strip().lower())


def pretty(key):
    return STANDARD.get(
        key,
        key.replace("_", " ").title()
    )


def normalise_label(value):
    return re.sub(
        r"[^a-z0-9]",
        "",
        str(value).lower()
    )


# ==================================================
# LOCAL PROFILE MATCHING
# ==================================================

def canonical_profile_key(field_name):

    label = normalise_label(field_name)

    for key, aliases in PROFILE_ALIASES.items():

        if label == normalise_label(key):
            return key

        for alias in aliases:
            if label == normalise_label(alias):
                return key

    return to_key(field_name)


def match_saved_value(field_name, profile):

    key = canonical_profile_key(field_name)

    value = profile.get(key, "")

    if value:
        return value

    # Check older custom profile fields.
    label = normalise_label(field_name)

    for old_key, old_value in profile.items():

        if (
            old_value
            and normalise_label(old_key) == label
        ):
            return old_value

    return None


# ==================================================
# SAVE FORM ANSWERS CALLBACK
# ==================================================

def save_form_answers(answers):

    # Reload the latest profile to avoid overwriting
    # changes that may have been saved elsewhere.
    profile = load_profile()

    profile.update(answers)

    save_profile(profile)

    # Callback executes before Streamlit recreates
    # sidebar widgets on the next rerun.
    for key, value in answers.items():
        st.session_state[f"p_{key}"] = value

    st.session_state["profile_save_success"] = len(answers)


# ==================================================
# SAVE CUSTOM SIDEBAR DETAIL CALLBACK
# ==================================================

def save_custom_detail():

    name = st.session_state.get("new_k", "").strip()
    value = st.session_state.get("new_v", "").strip()

    if not name:
        st.session_state["custom_save_error"] = (
            "Enter a detail name first."
        )
        return

    key = to_key(name)

    profile = load_profile()
    profile[key] = value

    save_profile(profile)

    # Update widget state inside the callback,
    # before the next script execution.
    st.session_state[f"p_{key}"] = value

    st.session_state["custom_save_success"] = True


# ==================================================
# DAILY SCAN LIMIT
# ==================================================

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


# ==================================================
# GEMINI REQUEST
# ==================================================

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
        "Google is busy right now. "
        "Wait a minute, then refresh the page and upload again."
    )

    st.stop()


# ==================================================
# PROFILE COMPLETION CIRCLE
# ==================================================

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


# ==================================================
# LOAD PROFILE
# ==================================================

profile = load_profile()


# ==================================================
# SIDEBAR
# ==================================================

st.sidebar.header("My details (saved once)")

progress_box = st.sidebar.empty()

for key in list(profile.keys()):

    profile[key] = st.sidebar.text_input(
        pretty(key),
        profile[key],
        key=f"p_{key}",
    )


st.sidebar.caption("Add a detail (value can be empty for now)")

st.sidebar.text_input(
    "Detail name",
    key="new_k",
)

st.sidebar.text_input(
    "Its value",
    key="new_v",
)

st.sidebar.button(
    "Add / Save details",
    on_click=save_custom_detail,
)

if st.session_state.get("custom_save_success"):
    st.sidebar.success("Detail saved successfully.")
    del st.session_state["custom_save_success"]

if st.session_state.get("custom_save_error"):
    st.sidebar.warning(
        st.session_state["custom_save_error"]
    )
    del st.session_state["custom_save_error"]


# Existing modules
bulk_add_ui(
    profile,
    save_profile,
    to_key,
    STANDARD,
)

photo_ui(USER)


# Profile completion
filled = sum(
    1 for value in profile.values()
    if value.strip()
)

total = len(profile)

pct = round(100 * filled / total) if total else 0

missing = [
    pretty(key)
    for key, value in profile.items()
    if not value.strip()
]

progress_box.markdown(
    circle_html(pct, missing),
    unsafe_allow_html=True,
)

if missing:
    st.sidebar.caption(
        "Still missing: " + ", ".join(missing)
    )


# ==================================================
# MAIN APPLICATION
# ==================================================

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


    # ==============================================
    # READ FORM
    # ==============================================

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


        # ==========================================
        # PARSE GEMINI RESPONSE
        # ==========================================

        try:

            fields = json.loads(resp.text)

            if not isinstance(fields, list):
                raise ValueError("Invalid form response")

            for field in fields:

                if not isinstance(field, dict):
                    raise ValueError("Invalid field")

                field["field_en"] = str(
                    field.get("field_en", "")
                ).strip()

                if not field["field_en"]:
                    raise ValueError("Missing field label")

                field.setdefault("type", "text")

                if field["type"] not in (
                    "text",
                    "number",
                    "date",
                    "signature",
                    "photo",
                ):
                    field["type"] = "text"

                field["value"] = match_saved_value(
                    field["field_en"],
                    profile,
                )

            st.session_state["fields"] = fields

        except (json.JSONDecodeError, TypeError, ValueError):

            st.error(
                "Could not read this form. Try a clearer photo."
            )

            st.stop()


        st.session_state["file"] = pre


    # ==============================================
    # EDIT ANSWERS
    # ==============================================

    to_remember = {}

    for i, field in enumerate(st.session_state["fields"]):

        if field["type"] in ("signature", "photo"):
            continue

        key = f"{pre}_f{i}"

        label = field["field_en"]

        if key not in st.session_state:
            st.session_state[key] = field.get("value") or ""

        val = st.text_input(
            label,
            key=key,
        )

        sensitive = re.search(
            r"aadhaar|aadhar|\bpan\b|account|ifsc|caste|religion",
            field["field_en"],
            re.I,
        )

        if (
            field["type"] in ("text", "number", "date")
            and val.strip()
            and not sensitive
        ):

            profile_key = canonical_profile_key(
                field["field_en"]
            )

            to_remember[profile_key] = val.strip()


    # ==============================================
    # SAVE ANSWERS
    # ==============================================

    st.button(
        "Remember these answers for next time",
        on_click=save_form_answers,
        args=(to_remember,),
    )

    if "profile_save_success" in st.session_state:

        st.success(
            f"Saved {st.session_state['profile_save_success']} "
            "details to your profile."
        )

        del st.session_state["profile_save_success"]


    # ==============================================
    # PDF OVERLAY
    # ==============================================

    from overlay import overlay_pdf

    vals = [
        ""
        if field["type"] in ("signature", "photo")
        else str(
            st.session_state.get(f"{pre}_f{i}") or ""
        )
        for i, field in enumerate(st.session_state["fields"])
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


    # ==============================================
    # PNG DOWNLOAD
    # ==============================================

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


    # ==============================================
    # SUMMARY
    # ==============================================

    fields = st.session_state["fields"]

    st.info(
        f"{len(fields)} blanks found | "
        f"{sum(1 for field in fields if field.get('box'))} have positions | "
        f"{sum(1 for i in range(len(fields)) if st.session_state.get(f'{pre}_f{i}'))} have an answer"
    )
