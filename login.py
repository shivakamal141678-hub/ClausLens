
import streamlit as st
import json
import os
import hashlib
import secrets

USERS_DIR = "users"
os.makedirs(USERS_DIR, exist_ok=True)

def hash_pin(pin, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", pin.encode(), salt, 200000
    ).hex()

def login_gate():
    users_file = os.path.join(USERS_DIR, "accounts.json")

    if "user_phone" in st.session_state:
        return st.session_state.user_phone

    st.title("Form Helper")
    st.subheader("Login / Create account")

    phone = st.text_input("Phone number", max_chars=10)
    pin = st.text_input("Create or enter 4-digit PIN", type="password", max_chars=4)

    if st.button("Continue"):
        if not phone.isdigit() or len(phone) != 10:
            st.error("Enter a valid 10-digit phone number.")
            st.stop()

        if not pin.isdigit() or len(pin) != 4:
            st.error("Enter a 4-digit PIN.")
            st.stop()

        accounts = {}
        if os.path.exists(users_file):
            with open(users_file, "r") as f:
                accounts = json.load(f)

        if phone in accounts:
            salt = bytes.fromhex(accounts[phone]["salt"])
            if hash_pin(pin, salt) != accounts[phone]["pin_hash"]:
                st.error("Incorrect PIN.")
                st.stop()
        else:
            salt = secrets.token_bytes(16)
            accounts[phone] = {
                "salt": salt.hex(),
                "pin_hash": hash_pin(pin, salt)
            }
            with open(users_file, "w") as f:
                json.dump(accounts, f, indent=2)

        st.session_state.user_phone = phone
        st.rerun()

    st.stop()
