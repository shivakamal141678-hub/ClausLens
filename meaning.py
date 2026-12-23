from comp import declare
import base64
import io
import streamlit as st
import streamlit.components.v1 as components
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter

picker = declare("picker", path="picker")

@st.cache_data(show_spinner=False)
def explain(word, sentence, lang):
    client = genai.Client()
    reply = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=f"Explain '{word}' from this text: '{sentence}'. If it's a formula, say what it does and what each symbol means. Reply only in simple {lang}, max 5 lines.",
    )
    return reply.text

@st.cache_data(show_spinner="Reading the page...")
def ask_page(pdf_bytes, page, question, lang):
    writer = PdfWriter()
    writer.add_page(PdfReader(io.BytesIO(pdf_bytes)).pages[page - 1])
    one = io.BytesIO()
    writer.write(one)
    client = genai.Client()
    reply = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=[
            types.Part.from_bytes(data=one.getvalue(), mime_type="application/pdf"),
            f"{question} Reply in simple {lang}.",
        ],
    )
    return reply.text

st.title("Word Helper")
file = st.file_uploader("Upload a book", type="pdf")
lang = st.sidebar.radio("Meaning in", ["English", "Telugu", "Hindi"])

if file:
    reader = PdfReader(file)
    page = st.number_input("Page", 1, len(reader.pages))

    picked = st.session_state.get("picker")
    word, meaning = "", ""
    if picked:
        word = picked["word"]
        try:
            meaning = explain(word, picked["sentence"], lang)
        except Exception as e:
            meaning = f"Error: {e}"
            print(meaning)

    pdf = base64.b64encode(file.getvalue()).decode()
    picker(pdf=pdf, page=page, word=word, meaning=meaning, key="picker")

    if st.sidebar.toggle("Explain diagrams"):
        question = st.sidebar.text_input("Ask about this page (optional)")
        try:
            st.sidebar.write(ask_page(file.getvalue(), page, question or "Explain the diagrams on this page.", lang))
        except Exception as e:
            st.sidebar.error(f"Error: {e}")
if st.sidebar.button("Teach me this page"):
        try:
            st.sidebar.write(ask_page(file.getvalue(), page, "Explain this page in 3 simple points, then ask me 2 questions to check I understood.", lang))
        except Exception as e:
            st.sidebar.error(f"Error: {e}")