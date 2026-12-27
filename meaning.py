from comp import declare
import base64
import hashlib
import io
import threading
import unicodedata
from collections import OrderedDict
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter


picker = declare("picker", path="picker")


# ---------------------------------
# Settings
# ---------------------------------
MODEL = "gemini-3.1-flash-lite"
LIMITS = {"word": 45, "diagram": 4}
CACHE_SIZE = {"word": 5000, "diagram": 500}
IST = ZoneInfo("Asia/Kolkata")


# ---------------------------------
# Shared cache and daily counters
# (in memory: lost on restart or redeploy)
# ---------------------------------
class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {kind: OrderedDict() for kind in LIMITS}
        self.used = {}      # (day, email, kind) -> successful generations
        self.pending = {}   # (day, email, kind) -> calls still running
        # Stops two users paying for the same explanation at the same time
        self.key_locks = [threading.Lock() for _ in range(64)]

    def get(self, kind, key):
        with self.lock:
            value = self.cache[kind].get(key)
            if value is not None:
                self.cache[kind].move_to_end(key)
            return value

    def key_lock(self, key):
        return self.key_locks[int(key[:8], 16) % len(self.key_locks)]

    def reserve(self, kind, email):
        """Hold one credit while Gemini runs. Returns None if none are left."""
        today = datetime.now(IST).date()
        slot = (today, email, kind)
        with self.lock:
            # Drop counters from earlier days
            for old in [k for k in self.used if k[0] < today]:
                del self.used[old]
            total = self.used.get(slot, 0) + self.pending.get(slot, 0)
            if total >= LIMITS[kind]:
                return None
            self.pending[slot] = self.pending.get(slot, 0) + 1
            return slot

    def finish(self, kind, key, slot, value):
        """value=None means the call failed, so no credit is used."""
        with self.lock:
            self.pending[slot] -= 1
            if not self.pending[slot]:
                del self.pending[slot]
            if value is not None:
                self.cache[kind][key] = value
                if len(self.cache[kind]) > CACHE_SIZE[kind]:
                    self.cache[kind].popitem(last=False)
                self.used[slot] = self.used.get(slot, 0) + 1

    def remaining(self, kind, email):
        slot = (datetime.now(IST).date(), email, kind)
        with self.lock:
            return max(0, LIMITS[kind] - self.used.get(slot, 0))


@st.cache_resource
def get_store():
    return Store()


class LimitReached(Exception):
    pass


class LoginNeeded(Exception):
    pass


def get_email():
    email = getattr(st.user, "email", None)
    return email.strip().lower() if email else None


def cached_or_generate(kind, key, call):
    """Cache first. Only a cache miss checks credits and calls Gemini."""
    store = get_store()

    value = store.get(kind, key)
    if value is not None:
        return value

    email = get_email()
    if not email:
        raise LoginNeeded("Please log in with Google to get new explanations.")

    with store.key_lock(key):
        # Someone else may have generated it while we were waiting
        value = store.get(kind, key)
        if value is not None:
            return value

        slot = store.reserve(kind, email)
        if slot is None:
            name = "word" if kind == "word" else "diagram"
            raise LimitReached(
                f"You've used all {LIMITS[kind]} new {name} explanations for today. "
                "Saved explanations still work. Resets at midnight IST."
            )

        result = None
        try:
            text = call()
            if not text or not text.strip():
                raise ValueError("Gemini returned an empty answer. No credit used.")
            result = text.strip()
        finally:
            store.finish(kind, key, slot, result)

        return result


# ---------------------------------
# Cache keys
# ---------------------------------
def tidy(text):
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def tidy_word(word):
    word = tidy(word)
    bare = word.strip(".,;:!?\"'“”‘’")
    # Ignore case and punctuation for ordinary words only.
    # Symbols such as M/m or US/us stay different.
    if bare.isalpha() and (bare.islower() or bare.istitle()) and len(bare) > 1:
        return bare.casefold()
    return word


def make_key(*parts):
    return hashlib.sha256("\x1f".join(map(str, parts)).encode("utf-8")).hexdigest()


def short_context(word, sentence, limit=600):
    """Very long context costs tokens, so keep the part around the word."""
    sentence = tidy(sentence)
    if len(sentence) <= limit:
        return sentence
    at = max(0, sentence.casefold().find(tidy(word).casefold()))
    start = max(0, at - limit // 2)
    return sentence[start:start + limit]


# ---------------------------------
# AI: Explain selected words
# ---------------------------------
def word_key(word, sentence, lang):
    context = short_context(word, sentence)
    return make_key(MODEL, tidy_word(word), context.casefold(), lang)


def explain(word, sentence, lang):
    context = short_context(word, sentence)

    def call():
        client = genai.Client()
        reply = client.models.generate_content(
            model=MODEL,
            contents=(
                f"Explain '{tidy(word)}' using this context: '{context}'. "
                f"If it is a formula, explain what it does and its symbols. "
                f"Use simple {lang}. Maximum 3 short lines."
            ),
            config=types.GenerateContentConfig(
                max_output_tokens=250,
                temperature=0.2,
            ),
        )
        return reply.text

    return cached_or_generate("word", word_key(word, sentence, lang), call)


# ---------------------------------
# AI: Explain diagrams on a PDF page
# ---------------------------------
def diagram_key(file_id, page, question, lang):
    return make_key(MODEL, file_id, page, tidy(question).casefold(), lang)


def explain_diagram(pdf_bytes, file_id, page, question, lang):
    def call():
        writer = PdfWriter()
        writer.add_page(PdfReader(io.BytesIO(pdf_bytes)).pages[page - 1])
        one = io.BytesIO()
        writer.write(one)

        prompt = (
            "Explain only the diagrams, charts, images or other visual content "
            "on this page. Do not teach or summarise the rest of the page. "
            "If there is no visual content, say so in one line. "
        )
        if tidy(question):
            prompt += f"The reader asks about the visuals: {tidy(question)[:300]} "
        prompt += f"Reply in simple {lang}, in at most 8 short lines."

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
                max_output_tokens=600,
                temperature=0.2,
            ),
        )
        return reply.text

    key = diagram_key(file_id, page, question, lang)
    return cached_or_generate("diagram", key, call)


# ---------------------------------
# Main application layout
# ---------------------------------
st.markdown("""
<style>
<style>
.block-container {
    max-width: 100% !important;
    padding: 2rem 4px 0 !important;
}
header[data-testid="stHeader"] { height: 2rem; }
.block-container [data-testid="stVerticalBlock"] { gap: 0.25rem; }
</style>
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
.brand { zoom: 0.55; }
.tagline { display: none; }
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
""", height=44, scrolling=False)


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

# Filled at the end, so the numbers include this run
usage_box = st.sidebar.empty()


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
        st.session_state.wh_failed = None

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
                # Selecting a word again retries a failed call
                st.session_state.wh_failed = None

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
        key = word_key(word, sentence, lang)
        failed = st.session_state.get("wh_failed")

        if failed and failed[0] == key:
            # Don't call Gemini again on every rerun after an error
            meaning = get_store().get("word", key) or failed[1]
        else:
            try:
                meaning = explain(word, sentence, lang)
            except (LimitReached, LoginNeeded) as e:
                meaning = str(e)
            except Exception as e:
                meaning = f"Error: {e}"
                st.session_state.wh_failed = (key, meaning)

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
            "Ask about this page (optional)",
            max_chars=300,
        )

        # A saved explanation is shown straight away, for free
        result = get_store().get(
            "diagram",
            diagram_key(file_id, page, question, lang),
        )

        if result is None and st.sidebar.button("Explain this page"):

            try:
                with st.sidebar:
                    with st.spinner("Reading the page..."):
                        result = explain_diagram(
                            pdf_bytes, file_id, page, question, lang
                        )

            except (LimitReached, LoginNeeded) as e:
                st.sidebar.warning(str(e))

            except Exception as e:
                st.sidebar.error(f"Error: {e}")

        if result:
            st.sidebar.write(result)

else:
    st.info("Upload a PDF using the sidebar to start reading.")


# ---------------------------------
# Remaining daily usage
# ---------------------------------
email = get_email()

if email:
    words_left = get_store().remaining("word", email)
    diagrams_left = get_store().remaining("diagram", email)
    usage_box.caption(
        f"Left today: {words_left}/{LIMITS['word']} words · "
        f"{diagrams_left}/{LIMITS['diagram']} diagrams"
    )
else:
    usage_box.warning("Log in with Google to get new explanations.")
