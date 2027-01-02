from comp import declare
import base64
import hashlib
from plan_ui import render_plan_card, render_premium_benefits
from billing import paywall
import io
import threading
import unicodedata
from collections import OrderedDict
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter

from subscription import (
    get_db,
    get_email,
    is_premium,
    get_limit,
    reserve_usage,
    finish_usage,
    remaining_usage,
)

picker = declare("picker", path="picker")


# ---------------------------------
# Settings
# ---------------------------------
MODEL = "gemini-3.1-flash-lite"

CACHE_SIZE = {
    "word": 5000,
    "diagram": 500,
}

IST = ZoneInfo("Asia/Kolkata")


# ---------------------------------
# Shared explanation cache
# Usage is stored in Supabase.
# Cache remains in memory.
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
# Cache first, then Supabase usage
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

        # Check again in case another request generated it.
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

        # Call Gemini. Failed calls do not consume credits.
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

        # Save the successful result in cache.
        store.set(kind, key, result)

        # Only successful new explanations consume usage.
        finish_usage(
            db,
            email,
            reservation_id,
            True,
        )

        return result


# ---------------------------------
# Cache keys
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


# ---------------------------------
# AI: Explain selected words
# ---------------------------------
def word_key(word, sentence, lang):
    context = short_context(word, sentence)

    return make_key(
        MODEL,
        tidy_word(word),
        context.casefold(),
        lang,
    )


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

        usage = getattr(reply, "usage_metadata", None)

        if usage:
            print("\n========== CLAUSLENS WORD TOKEN USAGE ==========")
            print("Model:", MODEL)
            print("Input tokens:", getattr(usage, "prompt_token_count", 0))
            print("Output tokens:", getattr(usage, "candidates_token_count", 0))
            print("Total tokens:", getattr(usage, "total_token_count", 0))
            print("================================================\n")
        else:
            print("Word explanation: Gemini usage metadata unavailable.")

        usage = getattr(reply, "usage_metadata", None)

        if usage:
            print("\n========== CLAUSLENS WORD TOKEN USAGE ==========")
            print("Model:", MODEL)
            print("Input tokens:", getattr(usage, "prompt_token_count", 0))
            print("Output tokens:", getattr(usage, "candidates_token_count", 0))
            print("Total tokens:", getattr(usage, "total_token_count", 0))
            print("================================================\n")
        else:
            print("Word explanation: Gemini usage metadata unavailable.")

        return reply.text

    return cached_or_generate(
        "word",
        word_key(word, sentence, lang),
        call,
    )


# ---------------------------------
# AI: Explain diagrams on a PDF page
# ---------------------------------
def diagram_key(file_id, page, question, lang):
    return make_key(
        MODEL,
        file_id,
        page,
        tidy(question).casefold(),
        lang,
    )


def explain_diagram(
    pdf_bytes,
    file_id,
    page,
    question,
    lang,
):

    def call():
        writer = PdfWriter()

        writer.add_page(
            PdfReader(
                io.BytesIO(pdf_bytes)
            ).pages[page - 1]
        )

        one = io.BytesIO()
        writer.write(one)

        prompt = (
            "Explain only the important diagrams, charts, images, "
            "or other visual content on this page. "
            "Ignore unrelated text. "
            "If no visual content exists, say so briefly. "
        )

        if tidy(question):
            prompt += (
                f"Question about the visual: {tidy(question)[:200]}. "
            )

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

        usage = getattr(reply, "usage_metadata", None)

        if usage:
            print("\n========== CLAUSLENS DIAGRAM TOKEN USAGE ==========")
            print("Model:", MODEL)
            print("Input tokens:", getattr(usage, "prompt_token_count", 0))
            print("Output tokens:", getattr(usage, "candidates_token_count", 0))
            print("Total tokens:", getattr(usage, "total_token_count", 0))
            print("===================================================\n")
        else:
            print("Diagram explanation: Gemini usage metadata unavailable.")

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
# Main application layout
# ---------------------------------
st.markdown("""
<style>
.block-container {
    max-width: 100% !important;
    padding: 2rem 4px 0 !important;
}
header[data-testid="stHeader"] {
    height: 2rem;
}
.block-container [data-testid="stVerticalBlock"] {
    gap: 0.25rem;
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

.book {
    width: 58px;
    height: 54px;
    position: relative;
    flex-shrink: 0;
    perspective: 500px;
    animation: float 3.5s ease-in-out infinite;
}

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

@media (prefers-color-scheme: dark) {
    .name {
        color: #e5eddf;
    }
    .tagline {
        color: #a9b4a7;
    }
}

@media (prefers-reduced-motion: reduce) {
    .book, .flip {
        animation: none;
    }
}

.brand {
    zoom: 0.55;
}

.tagline {
    display: none;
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
""", height=44, scrolling=False)


# ---------------------------------
# Sidebar settings
# ---------------------------------
if st.button("🏠 Home", key="go_home"):
    st.session_state.pop("first_pdf", None)
    st.switch_page("home.py")

file = st.sidebar.file_uploader(
    "Upload or replace a book",
    type="pdf",
)

# auto_sidebar: open with no PDF, close after upload
import streamlit.components.v1 as sidebar_js

pdf_id = f"{file.name}-{file.size}" if file else "none"
if file:
    st.session_state.setdefault("first_pdf", pdf_id)
if not file or pdf_id == st.session_state["first_pdf"]:
    sidebar_js.html("""<script>
// PDF_ID
const wantOpen = WANT_OPEN;
let tries = 0;
const timer = setInterval(() => {
  const doc = window.parent.document;
  const bar = doc.querySelector('[data-testid="stSidebar"]');
  if (++tries > 20) clearInterval(timer);
  if (!bar) return;
  if ((bar.getAttribute("aria-expanded") === "true") === wantOpen) {
    clearInterval(timer);
    return;
  }
  const btn = doc.querySelector(wantOpen
    ? '[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] button, [data-testid="collapsedControl"] button'
    : '[data-testid="stSidebarCollapseButton"] button');
  if (btn) btn.click();
}, 300);
</script>""".replace("PDF_ID", str(hash(pdf_id))).replace("WANT_OPEN", "false" if file else "true"), height=0)

lang = st.sidebar.radio(
    "Meaning in",
    ["English", "Telugu", "Hindi"],
)

usage_box = st.sidebar.empty()

email = get_email()
if email:
    usage_db = get_db()
    premium = is_premium(usage_db, email)
    word_left = remaining_usage(usage_db, email, "word", premium)
    diagram_left = remaining_usage(usage_db, email, "diagram", premium)
    word_limit = get_limit("word", premium)
    diagram_limit = get_limit("diagram", premium)

    with usage_box.container():
        render_plan_card(
            "Word Meaning",
            premium,
            [
                f"{word_left}/{word_limit} word explanations remaining today.",
                f"{diagram_left}/{diagram_limit} diagram explanations remaining today.",
                "Saved explanations do not use daily credits.",
            ],
        )

    if not premium:
        if st.sidebar.button(
            "Buy Premium – ₹79/month",
            type="primary",
            width="stretch",
            key="wm_buy_premium",
        ):
            st.session_state.wm_show_paywall = True

        if st.session_state.get("wm_show_paywall"):
            with st.sidebar:
                render_premium_benefits()
                paywall(usage_db, email)
else:
    with usage_box.container():
        render_plan_card(
            "Word Meaning",
            False,
            ["Log in with Google to generate new explanations."],
        )


# ---------------------------------
# PDF reader
# ---------------------------------
if file:

    pdf_bytes = file.getvalue()
    file_id = hashlib.sha256(pdf_bytes).hexdigest()

    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)

    if st.session_state.get("wh_file") != file_id:
        st.session_state.wh_file = file_id
        st.session_state.wh_page = 1
        st.session_state.wh_word = ""
        st.session_state.wh_sentence = ""
        st.session_state.wh_last_event = None
        st.session_state.wh_failed = None

    event = st.session_state.get("picker")

    if isinstance(event, dict):

        event_id = event.get("event_id")

        if (
            event_id
            and event_id != st.session_state.wh_last_event
        ):

            st.session_state.wh_last_event = event_id

            if event.get("action") == "page":

                new_page = event.get("page", 1)

                if isinstance(new_page, int):
                    st.session_state.wh_page = min(
                        max(1, new_page),
                        total_pages,
                    )

            elif event.get("action") == "word":

                st.session_state.wh_word = event.get(
                    "word", ""
                )

                st.session_state.wh_sentence = event.get(
                    "sentence", ""
                )

                st.session_state.wh_failed = None

    page = min(
        max(1, st.session_state.get("wh_page", 1)),
        total_pages,
    )

    st.session_state.wh_page = page

    word = st.session_state.get("wh_word", "")
    sentence = st.session_state.get("wh_sentence", "")
    meaning = ""

    word_limit_hit = False
    meaning = ""

    if word:
        key = word_key(word, sentence, lang)
        failed = st.session_state.get("wh_failed")

        if failed and failed[0] == key:
            meaning = (
                get_store().get("word", key)
                or failed[1]
            )

        else:
            try:
                meaning = explain(
                    word,
                    sentence,
                    lang,
                )

            except LimitReached as e:
                meaning = str(e)
                word_limit_hit = True

            except LoginNeeded as e:
                meaning = str(e)

            except Exception as e:
                meaning = f"Error: {e}"
                st.session_state.wh_failed = (
                    key,
                    meaning,
                )

    pdf = base64.b64encode(pdf_bytes).decode("ascii")

    picker(
        pdf=pdf,
        page=page,
        total_pages=total_pages,
        word=word,
        meaning=meaning,
        key="picker",
    )

    # Word meaning upgrade option
    if word_limit_hit:
        st.warning(
            "You've reached your daily word explanation limit."
        )

        if not premium:
            st.caption("Use Buy Premium in the sidebar.")
            shown_before = st.session_state.get("wm_show_paywall")
            import time
            import streamlit.components.v1 as limit_js
            st.session_state["wm_show_paywall"] = True
            with st.sidebar:
                limit_js.html("""<script>
            // TAP
            setTimeout(() => {
              const doc = window.parent.document;
              const bar = doc.querySelector('[data-testid="stSidebar"]');
              if (!bar) return;
              if (bar.getAttribute("aria-expanded") !== "true") {
                const btn = doc.querySelector('[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] button, [data-testid="collapsedControl"] button');
                if (btn) btn.click();
              }
              setTimeout(() => {
                const buy = [...bar.querySelectorAll("button")].find(b => b.innerText.includes("Buy Premium"));
                if (buy) buy.scrollIntoView({behavior: "smooth", block: "start"});
              }, 500);
            }, 600);
            </script>""".replace("TAP", str(time.time())), height=1)
                if not shown_before:
                    render_premium_benefits()
                    paywall(usage_db, email)

    # ---------------------------------
    # Explain diagrams
    # ---------------------------------
    if st.sidebar.toggle("Explain diagrams"):

        question = st.sidebar.text_input(
            "Ask about this page (optional)",
            max_chars=300,
        )

        result = get_store().get(
            "diagram",
            diagram_key(
                file_id,
                page,
                question,
                lang,
            ),
        )

        if (
            result is None
            and st.sidebar.button("Explain this page")
        ):

            try:
                with st.sidebar:
                    with st.spinner("Reading the page..."):

                        result = explain_diagram(
                            pdf_bytes,
                            file_id,
                            page,
                            question,
                            lang,
                        )

            except LimitReached as e:
                st.sidebar.warning(str(e))

            except LoginNeeded as e:
                st.sidebar.warning(str(e))

            except Exception as e:
                st.sidebar.error(f"Error: {e}")

        if result:
            st.sidebar.write(result)