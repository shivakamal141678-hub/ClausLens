
from comp import declare
import base64
import hashlib
import io

import streamlit as st
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter


picker = declare("picker", path="picker")


# ---------------------------------
# AI: Explain selected words
# ---------------------------------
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


# ---------------------------------
# AI: Explain or teach a PDF page
# ---------------------------------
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


# ---------------------------------
# ClausLens design
# ---------------------------------
st.markdown("""
<style>

/* Main layout */
.block-container {
    max-width: 100% !important;
    padding: 0.6rem 4px 1rem !important;
}

header[data-testid="stHeader"] {
    height: 2rem;
}

/* Brand */
.brand-header {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 8px 5px 18px;
}

/* Book logo container */
.book-logo {
    width: 54px;
    height: 48px;
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    perspective: 300px;
    animation: bookFloat 3.5s ease-in-out infinite;
}

/* Book cover */
.book-cover {
    position: absolute;
    width: 43px;
    height: 34px;
    background: linear-gradient(145deg, #315e45, #173626);
    border-radius: 5px 7px 7px 5px;
    box-shadow: 0 5px 14px #17362635;
}

/* Left page */
.book-left {
    position: absolute;
    left: 5px;
    width: 21px;
    height: 29px;
    background: #f5f0df;
    border-radius: 3px 0 0 3px;
    transform-origin: right center;
    z-index: 2;
}

/* Right page */
.book-right {
    position: absolute;
    right: 5px;
    width: 21px;
    height: 29px;
    background: #fffdf5;
    border-radius: 0 3px 3px 0;
    transform-origin: left center;
    z-index: 2;
}

/* Page lines */
.book-left::after,
.book-right::after {
    content: "";
    position: absolute;
    top: 8px;
    left: 5px;
    width: 11px;
    height: 1px;
    background: #b6b19f;
    box-shadow:
        0 5px 0 #b6b19f,
        0 10px 0 #b6b19f;
}

/* Animated turning page */
.book-flip {
    position: absolute;
    right: 5px;
    width: 21px;
    height: 29px;
    background: #e9e2ce;
    border-radius: 0 3px 3px 0;
    transform-origin: left center;
    z-index: 3;
    animation: pageTurn 2.4s ease-in-out infinite;
}

/* Page turning */
@keyframes pageTurn {
    0%, 12% {
        transform: rotateY(0deg);
    }

    42%, 58% {
        transform: rotateY(-165deg);
    }

    88%, 100% {
        transform: rotateY(0deg);
    }
}

/* Gentle floating */
@keyframes bookFloat {
    0%, 100% {
        transform: translateY(0);
    }

    50% {
        transform: translateY(-3px);
    }
}

/* Name */
.brand-name {
    font-size: 26px;
    font-weight: 800;
    letter-spacing: -1px;
    line-height: 1.15;
    color: var(--text-color);
}

/* Tagline */
.brand-tagline {
    font-size: 11px;
    letter-spacing: 1.2px;
    margin-top: 5px;
    opacity: 0.65;
    text-transform: uppercase;
}

/* Reduced motion accessibility */
@media (prefers-reduced-motion: reduce) {
    .book-logo,
    .book-flip {
        animation: none;
    }
}

</style>

<div class="brand-header">

    <div class="book-logo">
        <div class="book-cover"></div>
        <div class="book-left"></div>
        <div class="book-right"></div>
        <div class="book-flip"></div>
    </div>

    <div>
        <div class="brand-name">ClausLens</div>
        <div class="brand-tagline">
            Read. Understand. Learn.
        </div>
    </div>

</div>
""", unsafe_allow_html=True)


# ---------------------------------
# Sidebar settings
# ---------------------------------
file = st.sidebar.file_uploader(
    "Upload or replace a book",
    type="pdf",
)

lang = st.sidebar.radio(
    "Meaning in",
    ["English", "Telugu", "Hindi"],
)


# ---------------------------------
# PDF reader
# ---------------------------------
if file:

    pdf_bytes = file.getvalue()

    file_id = hashlib.sha256(pdf_bytes).hexdigest()

    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)

    # Reset when a different PDF is uploaded
    if st.session_state.get("wh_file") != file_id:

        st.session_state.wh_file = file_id
        st.session_state.wh_page = 1
        st.session_state.wh_word = ""
        st.session_state.wh_sentence = ""
        st.session_state.wh_last_event = None

    # Read PDF viewer events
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

    # Validate current page
    page = min(
        max(1, st.session_state.get("wh_page", 1)),
        total_pages,
    )

    st.session_state.wh_page = page

    # Selected word explanation
    word = st.session_state.get("wh_word", "")
    sentence = st.session_state.get("wh_sentence", "")

    meaning = ""

    if word:

        try:
            meaning = explain(word, sentence, lang)

        except Exception as e:
            meaning = f"Error: {e}"

    # PDF viewer
    pdf = base64.b64encode(pdf_bytes).decode("ascii")

    picker(
        pdf=pdf,
        page=page,
        total_pages=total_pages,
        word=word,
        meaning=meaning,
        key="picker",
    )

    # ---------------------------------
    # Explain diagrams
    # ---------------------------------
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

    # ---------------------------------
    # Teach me this page
    # ---------------------------------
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

