
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")

FREE_LIMITS = {
    "pdf_edit": 10,
    "form_edit": 10,
    "form_reuse": 5,
    "word": 20,
    "diagram": 3,
}

PREMIUM_LIMITS = {
    "pdf_edit": None,
    "form_edit": None,
    "form_reuse": None,
    "word": 75,
    "diagram": 6,
}


def get_db():
    from supabase import create_client

    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SERVICE_KEY"],
    )


def get_email():
    email = getattr(st.user, "email", None)
    return email.strip().lower() if email else None


def today_ist():
    return datetime.now(IST).date()


def is_premium(db, email):
    rows = (
        db.table("app_users")
        .select("paid_until")
        .eq("email", email)
        .execute()
        .data
    )

    if not rows or not rows[0].get("paid_until"):
        return False

    return date.fromisoformat(rows[0]["paid_until"]) >= today_ist()


def get_limit(feature, premium):
    limits = PREMIUM_LIMITS if premium else FREE_LIMITS
    return limits[feature]


def usage_period(feature):
    today = today_ist()

    if feature in ("pdf_edit", "form_edit", "form_reuse"):
        # Monday is the start of the PDF editing week.
        return (today - timedelta(days=today.weekday())).isoformat()

    # Word and diagram limits reset daily.
    return today.isoformat()


def reserve_usage(db, email, feature, premium=False):
    limit = get_limit(feature, premium)

    if limit is None:
        return {"allowed": True, "id": None}

    result = db.rpc(
        "reserve_daily_usage",
        {
            "p_user": email,
            "p_date": usage_period(feature),
            "p_feature": feature,
            "p_limit": limit,
        },
    ).execute()

    reservation_id = result.data

    if not reservation_id:
        return {"allowed": False, "id": None}

    return {"allowed": True, "id": str(reservation_id)}


def finish_usage(db, email, reservation_id, success):
    if reservation_id is None:
        return

    db.rpc(
        "finish_daily_usage",
        {
            "p_id": reservation_id,
            "p_user": email,
            "p_success": success,
        },
    ).execute()


def remaining_usage(db, email, feature, premium=False):
    limit = get_limit(feature, premium)

    if limit is None:
        return None

    rows = (
        db.table("daily_usage")
        .select("id")
        .eq("user_email", email)
        .eq("usage_date", usage_period(feature))
        .eq("feature", feature)
        .eq("status", "used")
        .execute()
        .data
    )

    return max(0, limit - len(rows))
