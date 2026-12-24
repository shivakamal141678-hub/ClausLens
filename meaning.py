
from comp import declare
import base64
import hashlib
import io
import streamlit as st
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter

picker = declare("picker", path="picker")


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


# Use the full available screen width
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

st.title("Word Helper")

# Keep upload and settings out of the reading area
file = st.sidebar.file_uploader("Upload or replace a book", type="pdf")

lang = st.sidebar.radio(
    "Meaning in",
    ["English", "Telugu", "Hindi"],
)

if file:
    pdf_bytes = file.getvalue()
    file_id = hashlib.sha256(pdf_bytes).hexdigest()
    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)

    # Reset reading state when a different PDF is uploaded
    if st.session_state.get("wh_file") != file_id:
        st.session_state.wh_file = file_id
        st.session_state.wh_page = 1
        st.session_state.wh_word = ""
        st.session_state.wh_sentence = ""
        st.session_state.wh_last_event = None

    # Read the latest event sent by the PDF viewer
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

    # Keep page within the PDF
    page = min(
        max(1, st.session_state.get("wh_page", 1)),
        total_pages,
    )
    st.session_state.wh_page = page

    # Explain the selected word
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

    # Teach this page
    if st.sidebar.button("Teach me this page"):
        try:
            result = ask_page(
                pdf_bytes,
                page,
                "Explain this page in 3 simple points, "
                "then ask me 2 questions to check I understood.",
                lang,
            )
            st.sidebar.write(result)
        except Exception as e:
            st.sidebar.error(f"Error: {e}")

else:
    st.info("Upload a PDF using the sidebar to start reading.")

