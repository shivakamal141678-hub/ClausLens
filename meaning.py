
from comp import declare
import base64
import hashlib
import io

import streamlit as st
import streamlit.components.v1 as components
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter


picker = declare("picker", path="picker")


# ---------------------------------
# AI: Explain selected words
# ---------------------------------
# ---------------------------------
# AI: Explain selected words
# ---------------------------------
@st.cache_data(
    show_spinner=False,
    ttl=60 * 60 * 24 * 30,
    max_entries=1000,
)
def explain(word, sentence, lang):
    client = genai.Client()

    reply = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=(
            f"Explain '{word}' using this context: '{sentence}'. "
            f"If it is a formula, explain what it does and its symbols. "
            f"Use simple {lang}. Maximum 3 short lines."
        ),
        config=types.GenerateContentConfig(
            max_output_tokens=120,
            temperature=0.2,
        ),
    )

    return reply.text or "No explanation generated."


# ---------------------------------
# AI: Explain or teach a PDF page
# ---------------------------------
@st.cache_data(
    show_spinner="Reading the page...",
    ttl=60 * 60 * 24,
    max_entries=20,
)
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
        config=types.GenerateContentConfig(
            max_output_tokens=350,
            temperature=0.2,
        ),
    )

    return reply.text or "No explanation generated."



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
# Main application layout
# ---------------------------------
st.markdown("""
<style>
.block-container {
    max-width: 100% !important;
    padding: 0.6rem 4px 1rem !important;
}

header[data-testid="stHeader"] {
    height: 2rem;
}
</style>
""", unsafe_allow_html=True)


# ---------------------------------
# ClausLens animated brand
# ---------------------------------
components.html("""
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
* {
    box-sizing: border-box;
}

html, body {
    margin: 0;
    padding: 0;
    background: transparent;
    font-family: Arial, sans-serif;
}

.brand {
    display: flex;
    align-items: center;
    gap: 14px;
    height: 78px;
    padding: 5px;
}

/* Book logo */
.book {
    width: 58px;
    height: 54px;
    position: relative;
    flex-shrink: 0;
    perspective: 500px;
    animation: float 3.5s ease-in-out infinite;
}

/* Green book cover */
.cover {
    position: absolute;
    width: 48px;
    height: 36px;
    left: 5px;
    top: 9px;
    background: linear-gradient(145deg, #3b7654, #173626);
    border-radius: 5px 7px 7px 5px;
    box-shadow: 0 5px 14px #17362630;
}

/* Left page */
.left {
    position: absolute;
    left: 9px;
    top: 12px;
    width: 21px;
    height: 30px;
    background: #f5f0df;
    border-radius: 3px 0 0 3px;
    z-index: 2;
}

/* Right page */
.right {
    position: absolute;
    left: 30px;
    top: 12px;
    width: 21px;
    height: 30px;
    background: #fffdf5;
    border-radius: 0 3px 3px 0;
    z-index: 2;
}

/* Lines on pages */
.left::after,
.right::after {
    content: "";
    position: absolute;
    left: 5px;
    top: 8px;
    width: 11px;
    height: 1px;
    background: #b8b09c;
    box-shadow:
        0 5px 0 #b8b09c,
        0 10px 0 #b8b09c;
}

/* Turning page */
.flip {
    position: absolute;
    left: 30px;
    top: 12px;
    width: 21px;
    height: 30px;
    background: #eee6d1;
    border-radius: 0 3px 3px 0;
    transform-origin: left center;
    backface-visibility: hidden;
    z-index: 4;
    animation: turnPage 2.8s ease-in-out infinite;
}

@keyframes turnPage {
    0%, 10% {
        transform: rotateY(0deg);
    }

    45%, 60% {
        transform: rotateY(-175deg);
    }

    90%, 100% {
        transform: rotateY(0deg);
    }
}

@keyframes float {
    0%, 100% {
        transform: translateY(0);
    }

    50% {
        transform: translateY(-3px);
    }
}

/* Text */
.name {
    color: #244b36;
    font-size: 27px;
    font-weight: 800;
    letter-spacing: -1px;
    line-height: 1.15;
}

.tagline {
    color: #77796e;
    font-size: 10px;
    letter-spacing: 1.4px;
    margin-top: 6px;
    font-weight: 600;
}

/* Dark mode */
@media (prefers-color-scheme: dark) {
    .name {
        color: #e5eddf;
    }

    .tagline {
        color: #a9b4a7;
    }
}

/* Accessibility */
@media (prefers-reduced-motion: reduce) {
    .book, .flip {
        animation: none;
    }
}
</style>
</head>

<body>
<div class="brand">

    <div class="book">
        <div class="cover"></div>
        <div class="left"></div>
        <div class="right"></div>
        <div class="flip"></div>
    </div>

    <div class="brand-text">
        <div class="name">ClausLens</div>
        <div class="tagline">READ. UNDERSTAND. LEARN.</div>
    </div>

</div>
</body>
</html>
""", height=82, scrolling=False)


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

    # Current page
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

    # Explain diagrams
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

    # Teach me this page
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
