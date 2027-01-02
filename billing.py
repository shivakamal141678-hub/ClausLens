
import base64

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

    # UPI payment link
    upi_link = (
        "upi://pay?"
        "pa=bachu.karunakar@ybl"
        "&pn=BACHCHU%20KARNAKAR"
        "&am=79.00"
        "&cu=INR"
        "&tn=ClausLens%20Premium"
    )

    st.subheader("Upgrade to ClausLens Premium")
    st.write("Pay ₹79 for one month of Premium.")

    # Make QR image clickable
    try:
        with open("qr.png", "rb") as f:
            qr_base64 = base64.b64encode(f.read()).decode()

        st.markdown(
            f"""
            <a href="{upi_link}"
               style="display:block;text-align:center;">
                <img
                    src="data:image/png;base64,{qr_base64}"
                    style="
                        width:250px;
                        max-width:100%;
                        cursor:pointer;
                        border-radius:10px;
                    "
                />
            </a>
            <p style="text-align:center;">
                Tap the image to open your UPI payment app.
            </p>
            """,
            unsafe_allow_html=True,
        )

    except FileNotFoundError:
        st.error("Payment QR image not found.")

    st.link_button("Pay ₹79 with UPI", upi_link, type="primary")
    st.write("Or pay using this UPI ID (amount ₹79):")
    st.code("bachu.karunakar@ybl", language=None)
    try:
        with open("qr.png", "rb") as f:
            st.download_button("Save QR image", f.read(), "clauslens_qr.png", "image/png")
    except FileNotFoundError:
        pass
    st.caption("If the payment app does not open, use the QR code with another device.")

    # UTR submission
    st.divider()
    st.write("**After completing payment:**")

    utr = st.text_input(
        "Enter your 12-digit UTR",
        max_chars=12,
        key="premium_payment_utr",
    ).strip()

    if st.button("Submit payment", type="primary"):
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
