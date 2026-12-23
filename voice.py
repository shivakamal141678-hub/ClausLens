import base64, io, os
import streamlit as st
from sarvamai import SarvamAI

sarvam = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])
LANG = "te-IN"

def speak(text):
    try:
        r = sarvam.text_to_speech.convert(text=text, target_language_code=LANG)
    except TypeError:
        r = sarvam.text_to_speech.convert(text=text, language_code=LANG)
    audio = r.audios[0] if hasattr(r, "audios") else r
    return base64.b64decode(audio) if isinstance(audio, str) else audio

def hear(wav_bytes, lang="te-IN"):
    f = io.BytesIO(wav_bytes)
    f.name = "audio.wav"
    kwargs = dict(file=f, model="saaras:v4", mode="transcribe")
    if lang != "auto":
        kwargs["language_code"] = lang
    try:
        r = sarvam.speech_to_text.transcribe(**kwargs)
    except Exception:
        f.seek(0)
        kwargs.pop("language_code", None)
        r = sarvam.speech_to_text.transcribe(**kwargs)
    return (r.transcript or "").strip()

def _confirm(key, fixkey):
    st.session_state[key] = st.session_state[fixkey].strip()

def _again(tk):
    st.session_state[tk] = st.session_state.get(tk, 0) + 1
    st.session_state.pop(f"played_{tk}", None)

def _skip(key):
    st.session_state.setdefault("skipped", []).append(key)

def _replay(key):
    st.session_state.pop(f"played_{key}", None)

def voice_agent(todo, pre):
    on = f"{pre}_on"
    if not st.session_state.get(on):
        st.button("🎙️ Start voice assistant",
                  on_click=lambda: st.session_state.update({on: True}))
        return

    skipped = st.session_state.get("skipped", [])
    pending = [t for t in todo
               if not st.session_state.get(t[0]) and t[0] not in skipped]
    if not pending:
        st.success("All blanks are filled. Check below and download the PDF.")
        return

    key, te, en = pending[0]
    lang = st.selectbox("I will speak in", ["te-IN", "hi-IN", "en-IN", "auto"], key="spk")
    st.caption("After changing the language, tap Say again.")
    st.write(f"**{te}** ({en})  —  {len(pending)} left")
    tk = f"try_{key}"
    attempt = st.session_state.get(tk, 0)

    qk = f"q_{key}"
    if qk not in st.session_state:
        try:
            st.session_state[qk] = speak(f"దయచేసి మీ {te} చెప్పండి")
        except Exception as e:
            st.session_state[qk] = None
            st.warning(f"Voice question failed: {e}")
    if st.session_state[qk]:
        autoplay = not st.session_state.get(f"played_{tk}")
        st.audio(st.session_state[qk], format="audio/wav", autoplay=autoplay)
        st.session_state[f"played_{tk}"] = True
        st.button("🔊 Ask again", on_click=_replay, args=(tk,), key=f"rp_{key}_{attempt}")

    audio = st.audio_input("Tap, then answer", key=f"rec_{key}_{attempt}")
    if audio is not None:
        st.audio(audio)
        hk = f"heard_{key}_{attempt}"
        if hk not in st.session_state:
            try:
                with st.spinner("Listening..."):
                    st.session_state[hk] = hear(audio.getvalue(), lang)
            except Exception as e:
                st.session_state[hk] = ""
                st.error(f"Could not listen: {e}. Type the answer below.")
        fixkey = f"fix_{key}_{attempt}"
        st.text_input("I heard (fix it if wrong)", value=st.session_state[hk], key=fixkey)
        c1, c2 = st.columns(2)
        c1.button("✅ Confirm", on_click=_confirm, args=(key, fixkey), key=f"ok_{key}_{attempt}")
        c2.button("🔁 Say again", on_click=_again, args=(tk,), key=f"ag_{key}_{attempt}")
    st.button("Skip this one", on_click=_skip, args=(key,), key=f"sk_{key}_{attempt}")