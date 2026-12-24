
from comp import declare
import base64
import hashlib
import io

import streamlit as st
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter


picker = declare("picker", path="picker")


# -----------------------------
# AI: Explain selected words
# -----------------------------
@st.cache_data(show_spinner=False)
def explain(word, sentence, lang):
    client = genai.Client()

    reply = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=(
            f"Explain '{word}' from this text: '{sentence}'. "
            f"If it's a formula, say what it does and what each "
            f"symbol means. Reply only in simple {lang}, max 5 lines."
        ),
    )

    return reply.text


# -----------------------------
# AI: Explain or teach a PDF page
# -----------------------------
@st.cache_data(show_spinner="Reading the page...")
def ask_page(pdf_bytes, page, question, lang):
    writer = PdfWriter()

    writer.add_page(
        PdfReader(io.BytesIO(pdf_bytes)).pages[page - 1]
    )

    one = io.BytesIO()
    writer.write(one)

    client = genai.Client()

    reply = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=[
            types.Part.from_bytes(
                data=one.getvalue(),
                mime_type="application/pdf",
            ),
            f"{question} Reply in simple {lang}.",
        ],
    )

    return reply.text


# -----------------------------
# App styling and branding
# -----------------------------
st.markdown("""
<style>

/* Main application layout */
.block-container {
    max-width: 100% !important;
    padding: 0.6rem 4px 1rem !important;
}

header[data-testid="stHeader"] {
    height: 2rem;
}

/* Aquraes brand header */
.brand-header {
    display: flex;
    align-items: center;
    gap: 13px;
    padding: 8px 4px 16px;
}

/* Animated A logo */
.brand-logo {
    width: 48px;
    height: 48px;
    flex-shrink: 0;
    border-radius: 16px;
    display: grid;
    place-items: center;
    position: relative;

    background: linear-gradient(
        145deg,
        #315e45,
        #142f23
    );

    color: #f5f0df;
    font-size: 29px;
    font-weight: 800;

    box-shadow: 0 5px 18px #244c3b35;

    animation: logoFloat 3s ease-in-out infinite;
}

/* Soft glowing ring */
.brand-logo::after {
    content: "";
    position: absolute;
    inset: -4px;
    border: 1px solid #548866;
    border-radius: 19px;
    opacity: 0;

    animation: logoGlow 3s ease-out infinite;
}

/* Brand name */
.brand-name {
    font-size: 25px;
    font-weight: 800;
    letter-spacing: -1px;
    line-height: 1.2;
}

/* Tagline */
.brand-tagline {
    font-size: 12px;
    opacity: .65;
    margin-top: 4px;
    letter-spacing: .3px;
}

/* Gentle floating animation */
@keyframes logoFloat {
    0%, 100% {
        transform: translateY(0);
    }

    50% {
        transform: translateY(-3px);
    }
}

/* Expanding glow animation */
@keyframes logoGlow {
    0% {
        transform: scale(.95);
        opacity: .7;
    }

    100% {
        transform: scale(1.3);
        opacity: 0;
    }
}

/* Respect reduced-motion settings */
@media (prefers-reduced-motion: reduce) {
    .brand-logo,
    .brand-logo::after {
        animation: none;
    }
}

</style>
""", unsafe_allow_html=True)


# -----------------------------
# Aquraes Reader branding
# -----------------------------
st.markdown("""
<div class="brand-header">
    <div class="brand-logo">A</div>

    <div>
        <div class="brand-name">Aquraes Reader</div>
        <div class="brand-tagline">
            Read. Understand. Learn.
        </div>
    </div>
</div>
""", unsafe_allow_html=True)


# -----------------------------
# Sidebar settings
# -----------------------------
file = st.sidebar.file_uploader(
    "Upload or replace a book",
    type="pdf",
)

lang = st.sidebar.radio(
    "Meaning in",
    ["English", "Telugu", "Hindi"],
)


# -----------------------------
# PDF reading
# -----------------------------
if file:

    pdf_bytes = file.getvalue()

    file_id = hashlib.sha256(pdf_bytes).hexdigest()

    reader = PdfReader(io.BytesIO(pdf_bytes))

    total_pages = len(reader.pages)

    # Reset state when a different PDF is uploaded
    if st.session_state.get("wh_file") != file_id:

        st.session_state.wh_file = file_id
        st.session_state.wh_page = 1
        st.session_state.wh_word = ""
        st.session_state.wh_sentence = ""
        st.session_state.wh_last_event = None

    # Read events from PDF viewer
    event = st.session_state.get("picker")

    if isinstance(event, dict):

        event_id = event.get("event_id")

        if event_id and event_id != st.session_state.wh_last_event:

            st.session_state.wh_last_event = event_id

            if event.get("action") == "page":

                new_page = event.get("page", 1)

                if isinstance(new_page, int):

                    st.session_state.wh_page = min(
                        max(1, new_page),
                        total_pages,
                    )

            elif event.get("action") == "word":

                st.session_state.wh_word = event.get("word", "")

                st.session_state.wh_sentence = event.get(
                    "sentence", ""
                )

    # Keep page within PDF boundaries
    page = min(
        max(1, st.session_state.get("wh_page", 1)),
        total_pages,
    )

    st.session_state.wh_page = page

    # Selected word
    word = st.session_state.get("wh_word", "")

    sentence = st.session_state.get("wh_sentence", "")

    meaning = ""

    if word:

        try:
            meaning = explain(word, sentence, lang)

        except Exception as e:
            meaning = f"Error: {e}"

    # Convert PDF to Base64
    pdf = base64.b64encode(pdf_bytes).decode("ascii")

    # Render PDF viewer
    picker(
        pdf=pdf,
        page=page,
        total_pages=total_pages,
        word=word,
        meaning=meaning,
        key="picker",
    )

    # -----------------------------
    # Explain diagrams
    # -----------------------------
    if st.sidebar.toggle("Explain diagrams"):

        question = st.sidebar.text_input(
            "Ask about this page (optional)"
        )

        if st.sidebar.button("Explain this page"):

            try:

                result = ask_page(
                    pdf_bytes,
                    page,
                    question or "Explain the diagrams on this page.",
                    lang,
                )

                st.sidebar.write(result)

            except Exception as e:
                st.sidebar.error(f"Error: {e}")

    # -----------------------------
    # Teach me this page
    # -----------------------------
    if st.sidebar.button("Teach me this page"):

        try:

            result = ask_page(
                pdf_bytes,
                page,
                (
                    "Explain this page in 3 simple points, "
                    "then ask me 2 questions to check I understood."
                ),
                lang,
            )

            st.sidebar.write(result)

        except Exception as e:
            st.sidebar.error(f"Error: {e}")

else:

    st.info("Upload a PDF using the sidebar to start reading.")
