
from comp import declare
import base64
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


# Mobile layout
st.markdown("""
<style>
.block-container {
    max-width: 100% !important;
    padding-left: 8px !important;
    padding-right: 8px !important;
    padding-top: 1rem !important;
}

.page-pill {
    background: #292929;
    color: white;
    border-radius: 999px;
    padding: 10px 8px;
    text-align: center;
    font-size: 14px;
    font-weight: 600;
    min-height: 42px;
}

div.stButton > button {
    border-radius: 999px !important;
    min-height: 42px !important;
    font-size: 20px !important;
}
</style>
""", unsafe_allow_html=True)


st.title("Word Helper")

file = st.file_uploader("Upload a book", type="pdf")
lang = st.sidebar.radio(
    "Meaning in",
    ["English", "Telugu", "Hindi"]
)

if file:
    pdf_bytes = file.getvalue()
    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)

    # Reset page when a different PDF is uploaded
    if (
        "wh_page" not in st.session_state
        or st.session_state.get("wh_file") != file.name
    ):
        st.session_state.wh_page = 1
        st.session_state.wh_file = file.name

    st.session_state.wh_page = min(
        max(1, st.session_state.wh_page),
        total_pages
    )

    # Page navigation
    left, middle, right = st.columns([1, 3, 1])

    with left:
        if st.button("−", key="wh_prev", use_container_width=True):
            st.session_state.wh_page = max(
                1, st.session_state.wh_page - 1
            )

    with middle:
        st.markdown(
            f'<div class="page-pill">'
            f'{st.session_state.wh_page} / {total_pages}'
            f'</div>',
            unsafe_allow_html=True
        )

    with right:
        if st.button("+", key="wh_next", use_container_width=True):
            st.session_state.wh_page = min(
                total_pages, st.session_state.wh_page + 1
            )

    page = st.session_state.wh_page

    # Word selection and explanation
    picked = st.session_state.get("picker")
    word, meaning = "", ""

    if picked:
        word = picked["word"]
        try:
            meaning = explain(
                word,
                picked["sentence"],
                lang
            )
        except Exception as e:
            meaning = f"Error: {e}"
            print(meaning)

    # PDF viewer
    pdf = base64.b64encode(pdf_bytes).decode()
    picker(
        pdf=pdf,
        page=page,
        word=word,
        meaning=meaning,
        key="picker"
    )

    # Diagram explanation
    if st.sidebar.toggle("Explain diagrams"):
        question = st.sidebar.text_input(
            "Ask about this page (optional)"
        )
        try:
            result = ask_page(
                pdf_bytes,
                page,
                question or "Explain the diagrams on this page.",
                lang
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
                lang
            )
            st.sidebar.write(result)
        except Exception as e:
            st.sidebar.error(f"Error: {e}")
