
import base64
import calendar
import hashlib
import io
import json
import os
import re
import time
import traceback
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import streamlit as st
from google import genai
from PIL import Image, ImageOps
from supabase import create_client

from font_replace import replace_text
from photo import photo_ui
from details import bulk_add_ui
from billing import paywall, admin_panel

from subscription import (
    is_premium,
    reserve_usage,
    finish_usage,
    remaining_usage,
)

from plan_ui import render_premium_benefits
from limit_popup import go_to_premium


# ==================================================
# CONFIGURATION
# ==================================================

IST = ZoneInfo("Asia/Kolkata")

MODEL = "gemini-3.1-flash-lite"

WEEKLY_CREDITS = 1
DAILY_ATTEMPTS = 20

USED_MESSAGE = (
    "You've used your new form detection credits for this week. "
    "You can still reuse saved forms within your plan allowance."
)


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


PROFILE_ALIASES = {
    "full_name": [
        "name", "full name", "applicant name",
        "name of applicant", "candidate name",
        "applicant full name",
    ],
    "father_name": [
        "father name", "father's name",
        "name of father", "father full name",
    ],
    "mother_name": [
        "mother name", "mother's name", "name of mother",
    ],
    "spouse_name": [
        "spouse name", "husband name", "wife name",
    ],
    "date_of_birth": [
        "date of birth", "dob", "birth date",
    ],
    "gender": ["gender", "sex"],
    "age": ["age"],
    "phone": [
        "phone", "mobile", "mobile number",
        "phone number", "contact number",
        "applicant mobile number",
    ],
    "alt_phone": [
        "alternate phone", "alternative mobile",
        "alternate mobile number",
    ],
    "email": ["email", "email address"],
    "address": [
        "address", "residential address",
        "permanent address", "present address",
    ],
    "village_town": ["village", "town", "village town"],
    "mandal": ["mandal", "taluk", "taluka"],
    "district": ["district"],
    "state": ["state"],
    "pincode": ["pincode", "pin code", "postal code"],
    "occupation": ["occupation", "profession"],
    "education": [
        "education", "qualification",
        "educational qualification",
    ],
}


# ==================================================
# LOGIN
# ==================================================

if not st.user.is_logged_in:
    st.title("ClausLens")
    st.button("Log in with Google", on_click=st.login)
    st.stop()

USER = st.user.email
DB_USER = USER.strip().lower()

os.makedirs("users", exist_ok=True)
PROFILE_FILE = f"users/{USER}.profile.json"

st.sidebar.caption(f"Logged in as {USER}")

if st.sidebar.button("Log out"):
    st.logout()


# ==================================================
# API CONFIGURATION
# ==================================================

api_key = (
    st.secrets.get("GEMINI_API_KEY")
    or os.getenv("GEMINI_API_KEY")
)

if not api_key:
    st.error("Gemini API key is not configured.")
    st.stop()

client = genai.Client(api_key=api_key)


# ==================================================
# SUPABASE
# ==================================================

if (
    not st.secrets.get("SUPABASE_URL")
    or not st.secrets.get("SUPABASE_SERVICE_KEY")
):
    st.error("Database is not configured.")
    st.stop()


@st.cache_resource
def get_db():
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SERVICE_KEY"],
    )


db = get_db()


# ==================================================
# DATABASE HELPERS
# ==================================================

def today_ist():
    return datetime.now(IST).date()


def load_account():
    rows = (
        db.table("app_users")
        .select("*")
        .eq("email", DB_USER)
        .execute()
        .data
    )

    if not rows:
        db.table("app_users").upsert(
            {
                "email": DB_USER,
                "billing_start": today_ist().isoformat(),
            },
            on_conflict="email",
            ignore_duplicates=True,
        ).execute()

        rows = (
            db.table("app_users")
            .select("*")
            .eq("email", DB_USER)
            .execute()
            .data
        )

    if not rows:
        raise RuntimeError(
            "Could not create or load user account."
        )

    return rows[0]


account = load_account()


# ==================================================
# BILLING
# ==================================================

def add_months(start, months):
    year, month = divmod(
        start.month - 1 + months,
        12,
    )

    year += start.year
    month += 1

    day = min(
        start.day,
        calendar.monthrange(year, month)[1],
    )

    return date(year, month, day)


def period_start():
    today = today_ist()
    return today - timedelta(days=today.weekday())


# ==================================================
# PREMIUM STATUS AND NEW FORM CREDITS
# ==================================================

form_premium = is_premium(db, DB_USER)

if form_premium:
    WEEKLY_CREDITS = 10


def credits_left():
    used = (
        db.table("detections")
        .select("id")
        .eq("user_email", DB_USER)
        .eq(
            "period_start",
            period_start().isoformat(),
        )
        .eq("status", "used")
        .execute()
        .data
    )

    return max(
        0,
        WEEKLY_CREDITS - len(used),
    )


def reserve_credit():
    result = db.rpc(
        "reserve_credit",
        {
            "p_user": DB_USER,
            "p_period": period_start().isoformat(),
            "p_limit": WEEKLY_CREDITS,
            "p_daily": DAILY_ATTEMPTS,
        },
    ).execute()

    data = result.data

    if isinstance(data, list):
        return data[0] if data else None

    return data


def release_credit(detection_id):
    (
        db.table("detections")
        .update({"status": "failed"})
        .eq("id", detection_id)
        .eq("user_email", DB_USER)
        .eq("status", "pending")
        .execute()
    )


# ==================================================
# ADMIN PANEL
# ==================================================

if (
    DB_USER
    and DB_USER.lower()
    == st.secrets.get("ADMIN_EMAIL", "").strip().lower()
):
    with st.sidebar.expander("Admin"):
        admin_panel(db, today_ist(), add_months)


# ==================================================
# PAYMENT PANEL
# ==================================================

if not form_premium:
    if st.sidebar.button(
        "Buy Premium – ₹79/month",
        type="primary",
        width="stretch",
        key="form_buy_premium",
    ):
        st.session_state.form_show_paywall = True

    if st.session_state.get("form_show_paywall"):
        with st.sidebar:
            render_premium_benefits()
            paywall(db, DB_USER)



# ==================================================
# IMAGE FINGERPRINTING
# ==================================================

def shrink_gray(img):
    small = img.convert("L")
    small.thumbnail((1400, 1400))
    return np.array(small)


def fingerprint(img):
    gray = shrink_gray(img)

    orb = cv2.ORB_create(nfeatures=2500)

    points, desc = orb.detectAndCompute(
        gray,
        None,
    )

    if desc is None or len(points) < 150:
        return None

    xy = np.array(
        [p.pt for p in points],
        dtype=np.float32,
    )

    return {
        "w": gray.shape[1],
        "h": gray.shape[0],
        "xy": base64.b64encode(
            xy.tobytes()
        ).decode(),
        "desc": base64.b64encode(
            desc.tobytes()
        ).decode(),
    }


def unpack(fp):
    xy = np.frombuffer(
        base64.b64decode(fp["xy"]),
        np.float32,
    ).reshape(-1, 2)

    desc = np.frombuffer(
        base64.b64decode(fp["desc"]),
        np.uint8,
    ).reshape(-1, 32)

    return xy, desc


def grid_cells(xy, w, h):
    return {
        (
            min(3, int(x * 4 / w)),
            min(4, int(y * 5 / h)),
        )
        for x, y in xy
    }


def compare(new, saved):
    new_xy, new_desc = unpack(new)
    old_xy, old_desc = unpack(saved)

    pairs = cv2.BFMatcher(
        cv2.NORM_HAMMING
    ).knnMatch(
        new_desc,
        old_desc,
        k=2,
    )

    good = [
        pair[0]
        for pair in pairs
        if len(pair) == 2
        and pair[0].distance < 0.75 * pair[1].distance
    ]

    if len(good) < 60:
        return 0, None

    src = np.float32([
        new_xy[m.queryIdx]
        for m in good
    ])

    dst = np.float32([
        old_xy[m.trainIdx]
        for m in good
    ])

    matrix, mask = cv2.findHomography(
        src,
        dst,
        cv2.RANSAC,
        4.0,
    )

    if matrix is None or mask is None:
        return 0, None

    inlier_mask = mask.ravel() == 1
    inliers = dst[inlier_mask]

    if (
        len(inliers) < 60
        or len(inliers) / len(good) < 0.4
    ):
        return 0, None

    all_cells = grid_cells(
        old_xy,
        saved["w"],
        saved["h"],
    )

    hit_cells = grid_cells(
        inliers,
        saved["w"],
        saved["h"],
    )

    if not all_cells:
        return 0, None

    if len(hit_cells) / len(all_cells) < 0.7:
        return 0, None

    found = len({
        m.trainIdx
        for i, m in enumerate(good)
        if inlier_mask[i]
    })

    if found / len(old_xy) < 0.12:
        return 0, None

    return len(inliers), matrix


def align(img, fp, saved, matrix):
    scale = min(
        2.0,
        max(
            1.0,
            max(img.size) / max(
                saved["w"],
                saved["h"],
            ),
        ),
    )

    to_small = np.diag([
        fp["w"] / img.width,
        fp["h"] / img.height,
        1.0,
    ])

    to_output = np.diag([
        scale,
        scale,
        1.0,
    ])

    size = (
        int(saved["w"] * scale),
        int(saved["h"] * scale),
    )

    warped = cv2.warpPerspective(
        np.array(img.convert("RGB")),
        to_output @ matrix @ to_small,
        size,
        borderValue=(255, 255, 255),
    )

    return Image.fromarray(warped)


# ==================================================
# SAVED TEMPLATES
# ==================================================

def find_template(file_hash, fp):
    rows = (
        db.table("form_templates")
        .select("*")
        .eq("user_email", DB_USER)
        .order("created_at", desc=True)
        .execute()
        .data
    )

    for row in rows:
        if row.get("image_hash") == file_hash:
            return row, None

    best_score = 0
    best_row = None
    best_matrix = None

    if fp is not None:
        for row in rows:
            saved_fp = row.get("fingerprint")

            if not saved_fp:
                continue

            try:
                score, matrix = compare(
                    fp,
                    saved_fp,
                )

                if score > best_score:
                    best_score = score
                    best_row = row
                    best_matrix = matrix

            except Exception:
                traceback.print_exc()
                continue

    return best_row, best_matrix


# ==================================================
# PROFILE
# ==================================================

def load_local_profile():
    if os.path.exists(PROFILE_FILE):
        try:
            with open(
                PROFILE_FILE,
                encoding="utf-8",
            ) as f:
                data = json.load(f)

            if isinstance(data, dict):
                return data

        except (json.JSONDecodeError, OSError):
            pass

    return {}


def load_profile():
    rows = (
        db.table("app_users")
        .select("profile")
        .eq("email", DB_USER)
        .execute()
        .data
    )

    saved = (
        rows[0].get("profile")
        if rows
        else None
    ) or load_local_profile()

    saved = dict(saved)

    if "name" in saved and not saved.get("full_name"):
        saved["full_name"] = saved.pop("name")

    profile = {
        key: saved.pop(key, "") or ""
        for key in STANDARD
    }

    profile.update({
        key: saved[key] or ""
        for key in sorted(saved)
    })

    return profile


def save_profile(profile):
    db.table("app_users").update(
        {"profile": profile}
    ).eq(
        "email",
        DB_USER,
    ).execute()


def to_key(text):
    return re.sub(
        r"\W+",
        "_",
        text.strip().lower(),
    )


def pretty(key):
    return STANDARD.get(
        key,
        key.replace("_", " ").title(),
    )


def normalise_label(value):
    return re.sub(
        r"[^a-z0-9]",
        "",
        str(value).lower(),
    )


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

    label = normalise_label(field_name)

    for old_key, old_value in profile.items():
        if (
            old_value
            and normalise_label(old_key) == label
        ):
            return old_value

    return None


# ==================================================
# PROFILE SAVE CALLBACKS
# ==================================================

def save_sidebar_field(key):
    profile = load_profile()

    profile[key] = st.session_state.get(
        f"p_{key}",
        "",
    )

    save_profile(profile)


def save_form_answers(answers):
    profile = load_profile()
    profile.update(answers)

    save_profile(profile)

    st.session_state["pending_profile_updates"] = answers
    st.session_state["profile_save_success"] = len(answers)


def save_custom_detail():
    name = st.session_state.get(
        "new_k",
        "",
    ).strip()

    value = st.session_state.get(
        "new_v",
        "",
    ).strip()

    if not name:
        st.session_state["custom_save_error"] = (
            "Enter a detail name first."
        )
        return

    key = to_key(name)

    profile = load_profile()
    profile[key] = value

    save_profile(profile)

    st.session_state["pending_profile_updates"] = {
        key: value
    }

    st.session_state["custom_save_success"] = True


# ==================================================
# APPLY PENDING PROFILE UPDATES
# ==================================================

pending = st.session_state.pop(
    "pending_profile_updates",
    {},
)

for key, value in pending.items():
    st.session_state[f"p_{key}"] = value


# ==================================================
# GEMINI
# ==================================================

def ask_gemini(contents):
    last_error = None

    for attempt in range(4):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                },
            )

            usage = getattr(
                response,
                "usage_metadata",
                None,
            )

            if usage:
                print("\n========== CLAUSLENS TOKEN USAGE ==========")
                print("Tool: Form Filler")
                print("Model:", MODEL)
                print(
                    "Input tokens:",
                    getattr(usage, "prompt_token_count", 0),
                )
                print(
                    "Output tokens:",
                    getattr(usage, "candidates_token_count", 0),
                )
                print(
                    "Thought tokens:",
                    getattr(usage, "thoughts_token_count", 0),
                )
                print(
                    "Total tokens:",
                    getattr(usage, "total_token_count", 0),
                )
                print("===========================================\n")

            else:
                print(
                    "Gemini usage metadata was not returned."
                )

            return response

        except Exception as e:
            last_error = e

            print(
                f"Gemini attempt {attempt + 1} failed:",
                repr(e),
            )

            if attempt < 3:
                time.sleep(2)

    raise RuntimeError(
        f"Gemini failed after 4 attempts: {last_error}"
    )


PROMPT = """
Recognize all user-fillable fields in this document.
Return JSON only as a list containing:
field_en, box [ymin,xmin,ymax,xmax] (0-1000), type.
Include text, number, date, signature and photo fields.
Return only actual fillable areas with accurate coordinates.
"""


# ==================================================
# VALIDATE GEMINI OUTPUT
# ==================================================

def parse_fields(response_text):
    if not response_text:
        raise ValueError(
            "Gemini returned an empty response."
        )

    data = json.loads(response_text)

    if not isinstance(data, list) or not data:
        raise ValueError(
            "Invalid form response."
        )

    fields = []

    for item in data:
        if not isinstance(item, dict):
            raise ValueError("Invalid field.")

        label = str(
            item.get("field_en", "")
        ).strip()

        if not label:
            raise ValueError(
                "Missing field label."
            )

        kind = item.get("type", "text")

        if kind not in (
            "text",
            "number",
            "date",
            "signature",
            "photo",
        ):
            kind = "text"

        field = {
            "field_en": label,
            "type": kind,
        }

        box = item.get("box")

        if (
            isinstance(box, list)
            and len(box) == 4
            and all(
                isinstance(n, (int, float))
                and 0 <= n <= 1000
                for n in box
            )
            and box[0] < box[2]
            and box[1] < box[3]
        ):
            field["box"] = box

        fields.append(field)

    if not any(
        "box" in field
        for field in fields
    ):
        raise ValueError(
            "No valid positions found."
        )

    return fields


# ==================================================
# DETECT AND SAVE NEW FORM
# ==================================================

def detect_new_form(img, file_hash, fp):
    detection_id = reserve_credit()

    if not detection_id:
        st.warning(
            USED_MESSAGE
            if credits_left() == 0
            else (
                "A form is already being processed, "
                "or you made too many attempts today. "
                "Please try again later."
            )
        )
        st.stop()

    done = False

    try:
        with st.spinner("Reading the form..."):
            small = img.copy()
            small.thumbnail((1400, 1400))

            response = ask_gemini([
                small,
                PROMPT,
            ])

            fields = parse_fields(
                response.text
            )

            result = db.rpc(
                "finish_detection",
                {
                    "p_id": detection_id,
                    "p_user": DB_USER,
                    "p_hash": file_hash,
                    "p_fingerprint": fp,
                    "p_fields": fields,
                },
            ).execute()

            print(
                "finish_detection result:",
                repr(result.data),
            )

            done = bool(result.data)

        if not done:
            raise RuntimeError(
                "The database did not confirm saving the form."
            )

        return fields

    except Exception as e:
        print("FORM DETECTION ERROR:")
        traceback.print_exc()

        st.error(
            f"Form detection failed: "
            f"{type(e).__name__}: {e}"
        )

        st.stop()

    finally:
        if not done:
            try:
                release_credit(detection_id)
            except Exception:
                print("CREDIT RELEASE ERROR:")
                traceback.print_exc()


# ==================================================
# PROFILE COMPLETION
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
        value=profile[key],
        key=f"p_{key}",
        on_change=save_sidebar_field,
        args=(key,),
    )


st.sidebar.caption(
    "Add a detail (value can be empty for now)"
)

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
    st.sidebar.success(
        "Detail saved successfully."
    )
    del st.session_state["custom_save_success"]


if st.session_state.get("custom_save_error"):
    st.sidebar.warning(
        st.session_state["custom_save_error"]
    )
    del st.session_state["custom_save_error"]


bulk_add_ui(
    profile,
    save_profile,
    to_key,
    STANDARD,
)

photo_ui(USER)


# ==================================================
# PROFILE COMPLETION
# ==================================================

filled = sum(
    1
    for value in profile.values()
    if str(value).strip()
)

total = len(profile)

pct = (
    round(100 * filled / total)
    if total
    else 0
)

missing = [
    pretty(key)
    for key, value in profile.items()
    if not str(value).strip()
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

st.title("ClausLens")

usage_box = st.empty()


def show_usage():
    left = credits_left()

    with usage_box.container():
        st.caption(
            f"New form credits: "
            f"{left}/{WEEKLY_CREDITS} remaining this week"
        )

        if left == 0:
            st.info(USED_MESSAGE)


show_usage()


uploaded = st.file_uploader(
    "Upload a photo of the form",
    type=["jpg", "jpeg", "png"],
)


if uploaded:
    original = ImageOps.exif_transpose(
        Image.open(uploaded)
    ).convert("RGB")

    st.image(
        original,
        width=300,
    )

    file_bytes = uploaded.getvalue()

    file_hash = hashlib.sha256(
        file_bytes
    ).hexdigest()

    pre = file_hash[:10]


    # ==============================================
    # RECOGNISE OR READ FORM
    # ==============================================

    if st.session_state.get("file") != pre:
        forced_new = (
            st.session_state.get("force_new") == pre
        )

        fp = fingerprint(original)

        if forced_new:
            row, matrix = None, None
        else:
            row, matrix = find_template(
                file_hash,
                fp,
            )


        # ------------------------------------------
        # SAVED FORM
        # ------------------------------------------

        if row:
            fields = row.get("fields") or []

            if not fields:
                st.error(
                    "The saved form has no detected fields. "
                    "Please treat it as a new form."
                )
                st.stop()

            # Enforce the weekly saved-form reuse limit.
            reuse = reserve_usage(
                db,
                DB_USER,
                "form_reuse",
                form_premium,
            )

            if not reuse["allowed"]:
                st.error(
                    "You've reached your limit of "
                    "5 saved-form reuses this week."
                )

                st.info(
                    "Upgrade to Premium for ₹79/month "
                    "for unlimited saved-form reuse."
                )

                go_to_premium("form_show_paywall", paywall, db, DB_USER)
                st.stop()

            finish_usage(
                db,
                DB_USER,
                reuse["id"],
                True,
            )

            img = original

            if (
                matrix is not None
                and fp is not None
                and row.get("fingerprint")
            ):
                img = align(
                    original,
                    fp,
                    row["fingerprint"],
                    matrix,
                )

            st.session_state["source"] = "saved"


        # ------------------------------------------
        # NEW FORM
        # ------------------------------------------

        else:
            if credits_left() == 0:
                st.warning(USED_MESSAGE)

                if not form_premium:
                    if (
                        st.session_state.get("form_scrolled")
                        != uploaded.file_id
                    ):
                        st.session_state["form_scrolled"] = (
                            uploaded.file_id
                        )

                        import streamlit.components.v1 as form_js

                        form_js.html(
                            f"""
                            <script>
                            // {time.time()}
                            setTimeout(
                                () => window.frameElement.scrollIntoView(
                                    {{behavior: "smooth"}}
                                ),
                                600
                            );
                            </script>
                            """,
                            height=1,
                        )

                    go_to_premium("form_show_paywall", paywall, db, DB_USER)

                st.stop()

            st.write(
                "This looks like a new form."
            )

            if not st.button(
                "Read this new form (uses 1 credit)"
            ):
                st.stop()

            fields = detect_new_form(
                original,
                file_hash,
                fp,
            )

            img = original

            st.session_state["source"] = "new"

            st.session_state.pop(
                "force_new",
                None,
            )


        # ------------------------------------------
        # FILL FROM SAVED PROFILE
        # ------------------------------------------

        for i, field in enumerate(fields):
            field["value"] = match_saved_value(
                field["field_en"],
                profile,
            )

            st.session_state.pop(
                f"{pre}_f{i}",
                None,
            )

        st.session_state["fields"] = fields
        st.session_state["form_img"] = img
        st.session_state["file"] = pre

        # Reset prepared-download state for a new upload.
        st.session_state.pop(
            "form_edit_ready_signature",
            None,
        )


    img = st.session_state["form_img"]


    # ==============================================
    # SAVED FORM MESSAGE
    # ==============================================

    if st.session_state.get("source") == "saved":
        st.success(
            "Saved form recognised."
        )

        if (
            (form_premium or credits_left() > 0)
            and st.button(
                "Wrong form? Treat it as new"
            )
        ):
            st.session_state["force_new"] = pre

            st.session_state.pop(
                "file",
                None,
            )

            st.rerun()


    # ==============================================
    # EDIT ANSWERS
    # ==============================================

    to_remember = {}

    for i, field in enumerate(
        st.session_state["fields"]
    ):
        if field["type"] in (
            "signature",
            "photo",
        ):
            continue

        key = f"{pre}_f{i}"

        label = field["field_en"]

        if key not in st.session_state:
            st.session_state[key] = (
                field.get("value") or ""
            )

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
            field["type"] in (
                "text",
                "number",
                "date",
            )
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
            f"Saved "
            f"{st.session_state['profile_save_success']} "
            "details to your profile."
        )

        del st.session_state["profile_save_success"]


    # ==============================================
    # PDF OVERLAY
    # ==============================================

    from overlay import overlay_pdf

    vals = [
        ""
        if field["type"] in (
            "signature",
            "photo",
        )
        else str(
            st.session_state.get(
                f"{pre}_f{i}"
            ) or ""
        )
        for i, field in enumerate(
            st.session_state["fields"]
        )
    ]

    preview = None

    try:
        pdf_bytes, preview = overlay_pdf(
            img,
            st.session_state["fields"],
            vals,
            USER,
        )

        from tap_fill import tap_to_fill

        tap_to_fill(
            img,
            st.session_state["fields"],
            vals,
            USER,
        )

    except Exception as e:
        st.error(
            f"Could not place answers on the form: {e}"
        )


    # ==============================================
    # PNG DOWNLOAD AND SAVED-FORM EDIT LIMIT
    # ==============================================

    if preview is not None:
        png = io.BytesIO()

        preview.save(
            png,
            format="PNG",
        )

        png_data = png.getvalue()

        is_saved_form = (
            st.session_state.get("source") == "saved"
        )

        # New forms and Premium users have unlimited edits.
        if not is_saved_form or form_premium:
            st.download_button(
                "Download as image (PNG)",
                data=png_data,
                file_name="form_with_answers.png",
                mime="image/png",
                key="ovpng",
            )

        else:
            # Generate a unique signature for this output.
            edit_signature = hashlib.sha256(
                (
                    pre
                    + json.dumps(
                        vals,
                        ensure_ascii=False,
                    )
                ).encode("utf-8")
            ).hexdigest()

            ready_signature = st.session_state.get(
                "form_edit_ready_signature"
            )

            # If answers changed, the previous preparation
            # is no longer valid.
            if ready_signature != edit_signature:
                st.session_state[
                    "form_edit_ready_signature"
                ] = None

                ready_signature = None

            remaining = remaining_usage(
                db,
                DB_USER,
                "form_edit",
                False,
            )

            st.caption(
                f"Saved-form edits remaining this week: "
                f"{remaining}/10"
            )

            if ready_signature != edit_signature:

                if st.button(
                    "Prepare download",
                    key="prepare_form_download",
                ):
                    reservation = reserve_usage(
                        db,
                        DB_USER,
                        "form_edit",
                        False,
                    )

                    if reservation["allowed"]:
                        finish_usage(
                            db,
                            DB_USER,
                            reservation["id"],
                            True,
                        )

                        st.session_state[
                            "form_edit_ready_signature"
                        ] = edit_signature

                        st.rerun()

                    else:
                        st.error(
                            "You've reached your 10 saved-form "
                            "edits for this week."
                        )

                        st.info(
                            "Upgrade to Premium for ₹79/month "
                            "for unlimited saved-form edits."
                        )

                        go_to_premium("form_show_paywall", paywall, db, DB_USER)

            else:
                st.success(
                    "Your saved-form edit is ready."
                )

                st.download_button(
                    "Download as image (PNG)",
                    data=png_data,
                    file_name="form_with_answers.png",
                    mime="image/png",
                    key="saved_form_download",
                )


    # ==============================================
    # SUMMARY
    # ==============================================

    fields = st.session_state["fields"]

    st.info(
        f"{len(fields)} blanks found | "
        f"{sum(1 for field in fields if field.get('box'))} "
        f"have positions | "
        f"{sum(1 for i in range(len(fields)) if st.session_state.get(f'{pre}_f{i}'))} "
        f"have an answer"
    )
