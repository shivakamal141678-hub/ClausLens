
import hashlib
import io
import threading
import unicodedata
from collections import OrderedDict
from zoneinfo import ZoneInfo

import streamlit as st
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter

from billing import paywall
from subscription import (
    get_db,
    get_email,
    is_premium,
    get_limit,
    reserve_usage,
    finish_usage,
    remaining_usage,
)


# ---------------------------------
# Settings
# ---------------------------------
MODEL = "gemini-3.1-flash-lite"

CACHE_SIZE = {
    "word": 5000,
    "diagram": 500,
}

IST = ZoneInfo("Asia/Kolkata")

LANGUAGES = {
    "English": "English",
    "Hindi": "Hindi",
    "Telugu": "Telugu",
}


# ---------------------------------
# Shared explanation cache
# ---------------------------------
class Store:
    def __init__(self):
        self.lock = threading.Lock()

        self.cache = {
            "word": OrderedDict(),
            "diagram": OrderedDict(),
        }

        self.key_locks = [
            threading.Lock() for _ in range(64)
        ]

    def get(self, kind, key):
        with self.lock:
            value = self.cache[kind].get(key)

            if value is not None:
                self.cache[kind].move_to_end(key)

            return value

    def set(self, kind, key, value):
        with self.lock:
            self.cache[kind][key] = value
            self.cache[kind].move_to_end(key)

            if len(self.cache[kind]) > CACHE_SIZE[kind]:
                self.cache[kind].popitem(last=False)

    def key_lock(self, key):
        return self.key_locks[
            int(key[:8], 16) % len(self.key_locks)
        ]


@st.cache_resource
def get_store():
    return Store()


class LimitReached(Exception):
    pass


class LoginNeeded(Exception):
    pass


# ---------------------------------
# Text cleanup and cache keys
# ---------------------------------
def tidy(text):
    return " ".join(
        unicodedata.normalize("NFC", text or "").split()
    )


def tidy_word(word):
    word = tidy(word)
    bare = word.strip(".,;:!?\"'“”‘’")

    if (
        bare.isalpha()
        and (bare.islower() or bare.istitle())
        and len(bare) > 1
    ):
        return bare.casefold()

    return word


def make_key(*parts):
    return hashlib.sha256(
        "\x1f".join(map(str, parts)).encode("utf-8")
    ).hexdigest()


def short_context(word, sentence, limit=600):
    sentence = tidy(sentence)

    if len(sentence) <= limit:
        return sentence

    at = max(
        0,
        sentence.casefold().find(tidy(word).casefold()),
    )

    start = max(0, at - limit // 2)

    return sentence[start:start + limit]


def word_key(word, sentence, lang):
    context = short_context(word, sentence)

    return make_key(
        MODEL,
        tidy_word(word),
        context.casefold(),
        lang,
    )


def diagram_key(file_id, page, question, lang):
    return make_key(
        MODEL,
        file_id,
        page,
        tidy(question).casefold(),
        lang,
    )


# ---------------------------------
# Usage reservation and generation
# ---------------------------------
def cached_or_generate(kind, key, call):

    store = get_store()

    # Cached explanations are always free.
    value = store.get(kind, key)

    if value is not None:
        return value

    email = get_email()

    if not email:
        raise LoginNeeded(
            "Please log in with Google to get new explanations."
        )

    with store.key_lock(key):

        value = store.get(kind, key)

        if value is not None:
            return value

        db = get_db()
        premium = is_premium(db, email)

        reservation = reserve_usage(
            db,
            email,
            kind,
            premium,
        )

        if not reservation["allowed"]:
            limit = get_limit(kind, premium)

            name = (
                "word explanations"
                if kind == "word"
                else "diagram explanations"
            )

            raise LimitReached(
                f"You've used all {limit} new {name} for today. "
                "Saved explanations are still available. "
                "Your limit resets at midnight IST."
            )

        reservation_id = reservation["id"]

        try:
            text = call()

            if not text or not text.strip():
                raise ValueError(
                    "Gemini returned an empty answer."
                )

            result = text.strip()

        except Exception:
            finish_usage(
                db,
                email,
                reservation_id,
                False,
            )
            raise

        store.set(kind, key, result)

        finish_usage(
            db,
            email,
            reservation_id,
            True,
        )

        return result


# ---------------------------------
# AI: Explain selected words
# ---------------------------------
def explain(word, sentence, lang):
    context = short_context(word, sentence)

    def call():
        client = genai.Client()

        reply = client.models.generate_content(
            model=MODEL,
            contents=(
                f"Explain '{tidy(word)}' in this context: "
                f"'{context}'. "
                f"Use simple {lang}. "
                "Give only the direct meaning in ONE short sentence. "
                "Maximum 20 words. No examples or extra details. "
                "For amounts, dates and symbols, explain their contextual meaning."
            ),
            config=types.GenerateContentConfig(
                max_output_tokens=35,
                temperature=0.2,
            ),
        )

        return reply.text

    return cached_or_generate(
        "word",
        word_key(word, sentence, lang),
        call,
    )


# ---------------------------------
# AI: Explain PDF diagrams
# ---------------------------------
def explain_diagram(
    pdf_bytes,
    file_id,
    page,
    question,
    lang,
):
    def call():
        reader = PdfReader(io.BytesIO(pdf_bytes))

        if page < 1 or page > len(reader.pages):
            raise ValueError("Invalid PDF page number.")

        writer = PdfWriter()
        writer.add_page(reader.pages[page - 1])

        one = io.BytesIO()
        writer.write(one)

        prompt = (
            "Explain only the important visual content on this page. "
            "Ignore unrelated text. "
            "If no visual exists, say so briefly. "
        )

        if tidy(question):
            prompt += f"Question: {tidy(question)[:200]}. "

        prompt += (
            f"Use simple {lang}. "
            "Give at most 3 short bullet points. "
            "No introduction or unnecessary details."
        )

        client = genai.Client()

        reply = client.models.generate_content(
            model=MODEL,
            contents=[
                types.Part.from_bytes(
                    data=one.getvalue(),
                    mime_type="application/pdf",
                ),
                prompt,
            ],
            config=types.GenerateContentConfig(
                max_output_tokens=120,
                temperature=0.2,
            ),
        )

        return reply.text

    key = diagram_key(
        file_id,
        page,
        question,
        lang,
    )

    return cached_or_generate(
        "diagram",
        key,
        call,
    )


# ---------------------------------
# PDF helpers
# ---------------------------------
def extract_pdf_text(pdf_bytes):
    reader = PdfReader(io.BytesIO(pdf_bytes))

    pages = []

    for page in reader.pages:
        pages.append(page.extract_text() or "")

    return pages


def find_words(text):
    words = []

    for item in text.split():
        word = item.strip(".,;:!?\"'“”‘’()[]{}")

        if word and word not in words:
            words.append(word)

    return words


# ---------------------------------
# Page interface
# ---------------------------------
st.title("Word Meaning")

st.caption(
    "Understand difficult words, sentences and diagrams "
    "inside your PDF documents."
)

email = get_email()

# Language selection
language_name = st.selectbox(
    "Explanation language",
    list(LANGUAGES.keys()),
    key="meaning_language",
)

language = LANGUAGES[language_name]

# ---------------------------------
# Account and usage information
# ---------------------------------
db = None
premium = False

if email:
    try:
        db = get_db()
        premium = is_premium(db, email)

        word_left = remaining_usage(
            db, email, "word", premium
        )

        diagram_left = remaining_usage(
            db, email, "diagram", premium
        )

        col1, col2 = st.columns(2)

        with col1:
            st.metric(
                "Word explanations left",
                word_left,
            )

        with col2:
            st.metric(
                "Diagram explanations left",
                diagram_left,
            )

        if premium:
            st.caption("Premium account")

        with st.sidebar:
            st.subheader("Your plan")

            if premium:
                st.success("Premium active")
            else:
                st.info("Free plan")
                paywall(db, email)

    except Exception as exc:
        st.warning(
            "Could not load account usage right now. "
            "You can still view the page."
        )
        st.caption(str(exc))

else:
    st.info(
        "Log in with Google to generate new explanations. "
        "Cached explanations are available without a new credit."
    )


st.divider()

# ---------------------------------
# PDF upload
# ---------------------------------
st.subheader("1. Upload a PDF")

uploaded_file = st.file_uploader(
    "Choose a PDF document",
    type=["pdf"],
    key="meaning_pdf",
)

pdf_bytes = None
pdf_pages = []
file_id = None

if uploaded_file is not None:

    pdf_bytes = uploaded_file.getvalue()

    file_id = hashlib.sha256(
        pdf_bytes
    ).hexdigest()

    try:
        pdf_pages = extract_pdf_text(pdf_bytes)

        st.success(
            f"PDF loaded successfully — {len(pdf_pages)} pages."
        )

    except Exception as exc:
        st.error(f"Could not read this PDF: {exc}")


if pdf_bytes is not None and pdf_pages:

    page_number = st.number_input(
        "Select PDF page",
        min_value=1,
        max_value=len(pdf_pages),
        value=1,
        step=1,
        key="meaning_page",
    )

    page_text = pdf_pages[page_number - 1]

    # ---------------------------------
    # Word explanation
    # ---------------------------------
    st.divider()
    st.subheader("2. Understand a word")

    if page_text.strip():

        with st.expander("View extracted PDF text"):
            st.text(page_text[:12000])

        words = find_words(page_text)

        if words:
            selected_word = st.selectbox(
                "Choose a word from this page",
                words,
                key="meaning_selected_word",
            )
        else:
            selected_word = ""

        manual_word = st.text_input(
            "Or enter a word manually",
            key="meaning_manual_word",
        )

        word = tidy(manual_word) or selected_word

        sentence = st.text_area(
            "Sentence or context",
            value=page_text[:2000],
            height=130,
            key="meaning_context",
        )

        if st.button(
            "Explain word",
            type="primary",
            use_container_width=True,
            disabled=not word,
        ):

            try:
                with st.spinner("Understanding the word..."):
                    result = explain(
                        word,
                        sentence,
                        language,
                    )

                st.session_state["meaning_last_word"] = word
                st.session_state["meaning_last_result"] = result

            except LoginNeeded as exc:
                st.warning(str(exc))

            except LimitReached as exc:
                st.warning(str(exc))

            except Exception as exc:
                st.error(
                    "Could not generate the explanation. "
                    "Please try again."
                )
                st.caption(str(exc))

    else:
        st.warning(
            "No selectable text was found on this PDF page. "
            "You can still use diagram explanation below."
        )

        word = st.text_input(
            "Enter a word manually",
            key="meaning_manual_word_empty",
        )

        sentence = st.text_area(
            "Enter its sentence or context",
            key="meaning_manual_context",
        )

        if st.button(
            "Explain word",
            type="primary",
            disabled=not word,
            use_container_width=True,
        ):
            try:
                with st.spinner("Understanding the word..."):
                    result = explain(
                        word,
                        sentence,
                        language,
                    )

                st.session_state["meaning_last_word"] = word
                st.session_state["meaning_last_result"] = result

            except (LoginNeeded, LimitReached) as exc:
                st.warning(str(exc))

            except Exception as exc:
                st.error(f"Explanation failed: {exc}")

    if st.session_state.get("meaning_last_result"):
        st.markdown("### Meaning")
        st.write(st.session_state["meaning_last_result"])

    # ---------------------------------
    # Diagram explanation
    # ---------------------------------
    st.divider()
    st.subheader("3. Understand a diagram")

    st.caption(
        "Ask Gemini to explain a chart, diagram, table or "
        "other important visual content on the selected page."
    )

    diagram_question = st.text_input(
        "What would you like to understand? (Optional)",
        placeholder="Example: Explain this flowchart",
        key="meaning_diagram_question",
    )

    if st.button(
        "Explain diagram",
        use_container_width=True,
    ):

        try:
            with st.spinner("Analysing the PDF page..."):
                result = explain_diagram(
                    pdf_bytes,
                    file_id,
                    int(page_number),
                    diagram_question,
                    language,
                )

            st.session_state["meaning_last_diagram"] = result

        except LoginNeeded as exc:
            st.warning(str(exc))

        except LimitReached as exc:
            st.warning(str(exc))

        except Exception as exc:
            st.error(
                "Could not explain this diagram. "
                "Please try again."
            )
            st.caption(str(exc))

    if st.session_state.get("meaning_last_diagram"):
        st.markdown("### Diagram explanation")
        st.markdown(
            st.session_state["meaning_last_diagram"]
        )

elif uploaded_file is None:
    st.info(
        "Upload a PDF to get started. "
        "You can select words from its text or ask questions "
        "about diagrams on individual pages."
    )

st.divider()

st.caption(
    "Cached explanations do not consume daily credits. "
    "New explanations use your daily allowance."
)
