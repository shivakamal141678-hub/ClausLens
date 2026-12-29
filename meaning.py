
from comp import declare
import base64
import hashlib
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
        get_store().set(kind, key, result)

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
        

        return reply.text

    return cached_or_generate(
        "word",
        word_key(word, sentence, lang),
        call,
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
            "Explain only the important visual content on this page. "
            "Ignore unrelated text. "
            "If no visual exists, say so briefly. "
        )

        if tidy(question):
            prompt += (
                f"Question: {tidy(question)[:200]}. "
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
