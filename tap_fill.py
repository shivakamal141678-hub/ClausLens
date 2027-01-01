import hashlib
import io

import streamlit as st
from PIL import Image, ImageDraw, ImageFont
from streamlit_image_coordinates import streamlit_image_coordinates


def _font(text, size):
    if any("\u0C00" <= c <= "\u0C7F" for c in text):
        path = "fonts/NotoSansTelugu-Regular.ttf"
    else:
        path = "fonts/NotoSansDevanagari-Regular.ttf"  # Hindi + English
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        st.warning(f"Font missing: {path} (Telugu/Hindi will not show)")
        return ImageFont.load_default(size=size)


def _render(base):
    canvas = base.copy()
    draw = ImageDraw.Draw(canvas)
    for x, y, text, size in st.session_state.tap_items:
        draw.text((x, y), text, font=_font(text, size), fill="black", anchor="lm")
    return canvas


def _png(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@st.dialog("Tap an empty space to fill it", width="large", on_dismiss="rerun")
def _big_view(base):
    state = st.session_state
    zoom = st.radio("Zoom", [1, 2, 3], horizontal=True, format_func=lambda z: f"{z}x")
    w, h = base.width // zoom, base.height // zoom
    left = top = 0
    if zoom > 1:
        left = int((base.width - w) * st.slider("Move left / right", 0, 100, 0) / 100)
        top = int((base.height - h) * st.slider("Move up / down", 0, 100, 0) / 100)

    # Text box sits above the form so the phone keyboard doesn't hide it
    with st.form("tap_add", clear_on_submit=True):
        text = st.text_input("Text")
        size = st.slider("Text size", 10, 80, max(12, min(80, base.width // 60)))
        add = st.form_submit_button("Add")
    if add and text:
        if state.tap_point:
            state.tap_items.append((*state.tap_point, text, size))
            state.tap_point = None
            st.rerun(scope="fragment")
        st.warning("Tap on the form first.")

    view = _render(base)
    if state.tap_point:  # red dot shows where the text will go
        x, y = state.tap_point
        r = max(4, base.width // 150)
        ImageDraw.Draw(view).ellipse((x - r, y - r, x + r, y + r), fill="red")
    view = view.crop((left, top, left + w, top + h))

    click = streamlit_image_coordinates(view, key=f"tap_{zoom}_{left}_{top}", width="stretch")
    if click and click.get("unix_time") != state.tap_seen:
        state.tap_seen = click.get("unix_time")
        state.tap_point = (
            left + int(click["x"] * w / click["width"]),
            top + int(click["y"] * h / click["height"]),
        )
        st.rerun(scope="fragment")

    if state.tap_items and st.button("Undo last"):
        state.tap_items.pop()
        st.rerun(scope="fragment")
    st.download_button("Download PNG", _png(_render(base)), "filled_form.png",
                       "image/png", key="dl_big")


def tap_to_fill(filled_img: Image.Image):
    """Preview the filled form, edit it in a big view, download as PNG."""
    base = filled_img.convert("RGB")
    form_id = hashlib.md5(base.tobytes()).hexdigest()
    if st.session_state.get("tap_form") != form_id:
        st.session_state.update(tap_form=form_id, tap_items=[], tap_point=None, tap_seen=None)

    st.subheader("Preview")
    final = _render(base)
    st.image(final, width="stretch")
    if st.button("🔍 Open big view to fill empty boxes"):
        _big_view(base)
    st.download_button("Download PNG", _png(final), "filled_form.png", "image/png", key="dl_main")
