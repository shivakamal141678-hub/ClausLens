
from datetime import timedelta

import streamlit as st
from postgrest.exceptions import APIError


def paywall(db, email):
    pending = (
        db.table("payments")
        .select("utr")
        .eq("user_id", email)
        .eq("status", "pending")
        .execute()
        .data
    )

    if pending:
        st.info("Payment under review.")
        return

    st.image("qr.png", caption="Scan and pay ₹69", width=250)

    utr = st.text_input(
        "Enter the 12-digit UTR after paying"
    ).strip()

    if st.button("Submit payment"):
        if not (utr.isdigit() and len(utr) == 12):
            st.error("UTR must be 12 digits.")
            return

        try:
            db.table("payments").insert({
                "utr": utr,
                "user_id": email,
            }).execute()

            st.success("Payment submitted successfully!")
            st.rerun()

        except APIError as e:
            if e.code == "23505":
                st.error("This UTR was already used.")
            else:
                st.error("Could not save payment. Try again.")


def admin_panel(db, today, add_months):
    payments = (
        db.table("payments")
        .select("*")
        .eq("status", "pending")
        .execute()
        .data
    )

    if not payments:
        st.info("No pending payments.")
        return

    for p in payments:
        utr = p["utr"]
        email = p["user_id"]

        st.write(f"{email} | UTR: {utr}")

        if st.button("Approve", key="a" + utr):
            users = (
                db.table("app_users")
                .select("paid_until")
                .eq("email", email)
                .execute()
                .data
            )

            if not users:
                st.error("User account not found.")
                continue

            current_expiry = users[0].get("paid_until")

            if current_expiry:
                from datetime import date

                expiry = date.fromisoformat(current_expiry)
                start = max(today, expiry)
            else:
                start = today

            end = add_months(start, 1)

            db.table("app_users").update({
                "billing_start": today.isoformat(),
                "paid_until": end.isoformat(),
                "plan": "premium",
            }).eq("email", email).execute()

            db.table("payments").update({
                "status": "approved"
            }).eq("utr", utr).execute()

            st.success(f"Premium activated for {email}!")
            st.rerun()

        if st.button("Reject", key="r" + utr):
            db.table("payments").update({
                "status": "rejected"
            }).eq("utr", utr).execute()

            st.success("Payment rejected.")
            st.rerun()
