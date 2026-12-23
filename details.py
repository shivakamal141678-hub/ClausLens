import streamlit as st

def bulk_add_ui(profile, save_profile, to_key, standard):
    n = st.session_state.get("bulk_n", 0)
    with st.sidebar.expander("➕ Add many details at once"):
        st.caption("One per line, like:  father occupation: farmer")
        text = st.text_area("Paste details", key=f"bulk_text_{n}", height=150)
        if st.button("Add all", key="bulk_btn"):
            for line in text.splitlines():
                k, v = line, ""
                for sep in (":", "="):
                    if sep in line:
                        k, v = line.split(sep, 1)
                        break
                if k.strip():
                    profile[to_key(k)] = v.strip()
            save_profile(profile)
            st.session_state["bulk_n"] = n + 1
            st.rerun()

    custom = [k for k in profile if k not in standard]
    if custom:
        with st.sidebar.expander("🗑️ Remove a detail"):
            k = st.selectbox("Which one", custom, key="del_k")
            if st.button("Remove", key="del_btn"):
                profile.pop(k, None)
                save_profile(profile)
                st.rerun()