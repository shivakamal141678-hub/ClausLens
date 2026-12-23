import os
import streamlit as st
from PIL import Image, ImageOps

def photo_ui(user):
    path = f"users/{user}.photo.png"
    with st.sidebar.expander("🖼️ Passport photo"):
        if os.path.exists(path):
            st.image(path, width=100)
            if st.button("Remove photo", key="rm_photo"):
                os.remove(path)
                st.rerun()
        up = st.file_uploader("Upload passport-size photo", type=["jpg", "jpeg", "png"], key="photo_up")
        if up is not None:
            ImageOps.exif_transpose(Image.open(up)).convert("RGB").save(path)
            st.success("Saved. It shows after the next refresh.")