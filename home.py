
import streamlit as st

# PAGE CONFIG
st.set_page_config(
    page_title="ClausLens",
    page_icon="✳",
    layout="wide",
    initial_sidebar_state="expanded"
)

# DESIGN
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Manrope:wght@400;500;600;700;800&display=swap');

:root {
    --green: #193F30;
    --bg: #F6F7F2;
}

#MainMenu, footer, header {
    visibility: hidden;
}

.stApp {
    background:
      radial-gradient(ellipse at 5% 5%, rgba(193,220,196,.32), transparent 38%),
      radial-gradient(ellipse at 95% 90%, rgba(220,208,239,.25), transparent 38%),
      var(--bg);
}

.block-container {
    max-width: 1190px;
    padding: 55px 36px 65px;
}

* {
    font-family: 'DM Sans', sans-serif;
}

.brand-row {
    display:flex;
    align-items:center;
    gap:12px;
}

.logo {
    width:45px;
    height:45px;
    border-radius:15px;
    background:linear-gradient(145deg,#214F39,#143727);
    display:flex;
    justify-content:center;
    align-items:center;
    color:white;
    font-size:25px;
    box-shadow:0 7px 20px rgba(24,63,48,.20);
}

.brand-name {
    font-family:'Manrope',sans-serif;
    font-size:27px;
    font-weight:800;
    letter-spacing:-1.3px;
    color:#193D30;
}

.brand-name span {
    color:#82A48A;
}

.top-tag {
    margin-left:auto;
    border:1px solid #E5E9E0;
    background:rgba(255,255,255,.75);
    border-radius:30px;
    padding:9px 15px;
    color:#718078;
    font-size:10px;
    font-weight:700;
    letter-spacing:1px;
}

.rule {
    height:1px;
    background:#E7EAE3;
    margin:28px 0 65px;
}

.hero-label {
    color:#64866D;
    font-size:11px;
    font-weight:800;
    letter-spacing:2px;
    margin-bottom:16px;
}

.hero-title {
    font-family:'Manrope',sans-serif;
    font-size:49px;
    line-height:1.13;
    font-weight:800;
    letter-spacing:-2.7px;
    color:#193B2E;
    margin:0;
}

.hero-title span {
    color:#83A68B;
}

.hero-description {
    color:#89948B;
    font-size:15px;
    margin-top:16px;
    margin-bottom:48px;
}

/* FEATURE CARDS */

.card-shell {
    height:355px;
    border-radius:27px;
    padding:25px;
    position:relative;
    overflow:hidden;
    isolation:isolate;
    border:2px solid;
    transition:
        transform .4s cubic-bezier(.2,.8,.2,1),
        box-shadow .4s ease,
        border-color .3s ease;
    animation:floatCard 5s ease-in-out infinite;
}

.card-shell::before {
    content:"";
    position:absolute;
    top:-85px;
    right:-75px;
    width:190px;
    height:190px;
    border-radius:50%;
    background:rgba(255,255,255,.5);
    filter:blur(25px);
    opacity:.8;
    transition:transform .5s ease;
    pointer-events:none;
    z-index:-1;
}

.card-shell:hover {
    transform:translateY(-12px) scale(1.025);
    box-shadow:0 25px 50px rgba(35,50,40,.16);
}

.card-shell:hover::before {
    transform:scale(1.5);
}

@keyframes floatCard {
    0%, 100% { transform:translateY(0); }
    50% { transform:translateY(-7px); }
}

.form-card {
    background:
      radial-gradient(circle at 90% 10%, #BDE8C7 0%, transparent 48%),
      linear-gradient(145deg,#F0FFF1,#DCEFE0);
    border-color:#82BD91;
    box-shadow:0 9px 28px rgba(62,135,79,.14);
    animation-delay:0s;
}

.pdf-card {
    background:
      radial-gradient(circle at 90% 10%, #D4C4FF 0%, transparent 48%),
      linear-gradient(145deg,#F7F2FF,#E7DCFF);
    border-color:#A994DB;
    box-shadow:0 9px 28px rgba(115,79,190,.14);
    animation-delay:.7s;
}

.word-card {
    background:
      radial-gradient(circle at 90% 10%, #FFD1A1 0%, transparent 48%),
      linear-gradient(145deg,#FFF7ED,#FFE5CA);
    border-color:#DCA36C;
    box-shadow:0 9px 28px rgba(199,124,49,.14);
    animation-delay:1.4s;
}

.card-top {
    display:flex;
    justify-content:space-between;
    align-items:center;
}

.card-number {
    font-size:10px;
    font-weight:800;
    letter-spacing:1px;
    color:rgba(35,65,45,.72);
}

.card-tag {
    font-size:9px;
    letter-spacing:.7px;
    font-weight:800;
    padding:8px 11px;
    border-radius:20px;
    background:rgba(255,255,255,.78);
    color:#365A40;
    border:1px solid rgba(40,70,45,.10);
}

.icon-box {
    width:82px;
    height:82px;
    border-radius:25px;
    display:flex;
    align-items:center;
    justify-content:center;
    margin-top:37px;
    background:rgba(255,255,255,.88);
    box-shadow:0 10px 25px rgba(40,50,40,.12);
    transition:transform .45s cubic-bezier(.2,.8,.2,1),
               box-shadow .4s ease;
    animation:iconFloat 3s ease-in-out infinite;
}

@keyframes iconFloat {
    0%, 100% { transform:translateY(0) rotate(0deg); }
    50% { transform:translateY(-4px) rotate(2deg); }
}

.icon-box svg {
    width:42px;
    height:42px;
    filter:drop-shadow(0 2px 2px rgba(20,40,25,.12));
    transition:transform .4s ease;
}

.card-shell:hover .icon-box {
    transform:scale(1.12) rotate(-6deg);
    box-shadow:0 14px 30px rgba(40,50,40,.17);
}

.card-shell:hover .icon-box svg {
    transform:scale(1.08);
}

.card-title {
    font-family:'Manrope',sans-serif;
    font-size:24px;
    font-weight:800;
    letter-spacing:-.8px;
    color:#192D22;
    line-height:1.2;
    margin-top:23px;
}

.card-desc {
    font-family:'DM Sans',sans-serif;
    font-size:13px;
    color:#53665A;
    line-height:1.75;
    max-width:250px;
    margin-top:10px;
}

.card-arrow {
    position:absolute;
    right:24px;
    bottom:24px;
    width:41px;
    height:41px;
    display:flex;
    align-items:center;
    justify-content:center;
    border-radius:50%;
    background:rgba(255,255,255,.9);
    font-size:21px;
    color:#193F30;
    border:1px solid rgba(30,65,40,.12);
    transition:transform .3s ease, background .3s ease;
}

.card-shell:hover .card-arrow {
    transform:translateX(6px);
    background:white;
}

/* BUTTONS */

div.stButton > button {
    margin-top:12px;
    height:49px;
    border-radius:15px;
    border:2px solid #193F30;
    background:#193F30;
    color:white;
    font-weight:800;
    letter-spacing:.2px;
    box-shadow:0 6px 16px rgba(25,63,48,.18);
    transition:all .25s ease;
}

div.stButton > button:hover {
    background:#285D43;
    color:white;
    border-color:#285D43;
    transform:translateY(-3px);
    box-shadow:0 11px 23px rgba(25,63,48,.25);
}

div.stButton > button:active {
    transform:translateY(0) scale(.98);
    box-shadow:0 3px 8px rgba(25,63,48,.15);
}

div.stButton > button:focus {
    outline:3px solid rgba(25,63,48,.22);
    outline-offset:3px;
}

/* MOBILE */

@media(max-width:750px) {
    .block-container {
        padding:30px 18px;
    }

    .hero-title {
        font-size:37px;
        letter-spacing:-1.8px;
    }

    .rule {
        margin:25px 0 45px;
    }

    .card-shell {
        height:330px;
        animation:none;
    }
}

@media(prefers-reduced-motion:reduce) {
    .card-shell,
    .icon-box {
        animation:none;
    }
}
</style>
""", unsafe_allow_html=True)


# BRAND
st.markdown("""
<div class="brand-row">
    <div class="logo">✳</div>
    <div class="brand-name">Claus<span>Lens</span></div>
    <div class="top-tag">YOUR DAILY TOOLKIT</div>
</div>
<div class="rule"></div>
""", unsafe_allow_html=True)


# HERO
st.markdown("""
<div class="hero-label">SIMPLICITY, REIMAGINED</div>
<div class="hero-title">
    Get things done.<br>
    <span>Beautifully.</span>
</div>
<div class="hero-description">
    Everything you need to work smarter with your documents.
</div>
""", unsafe_allow_html=True)


# CARDS
form, pdf, meaning = st.columns(3, gap="medium")


# FORM FILLER
with form:
    st.markdown("""
    <div class="card-shell form-card">
      <div class="card-top">
        <div class="card-number">01 / DOCUMENTS</div>
        <div class="card-tag">SMART FILLING</div>
      </div>
      <div class="icon-box">
        <svg viewBox="0 0 48 48" fill="none" stroke="#28643D"
        stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 5h17l9 9v28H12z"/>
          <path d="M29 5v10h9"/>
          <path d="M19 24h12M19 30h12M19 36h7"/>
          <path d="m29 21 3 3 6-7"/>
        </svg>
      </div>
      <div class="card-title">Form Filler</div>
      <div class="card-desc">
        Applications, forms and paperwork.
        Fill in your details with less effort.
      </div>
      <div class="card-arrow">↗</div>
    </div>
    """, unsafe_allow_html=True)

    if st.button("Open Form Filler →", key="form", use_container_width=True):
        st.switch_page("app.py")


# PDF EDITOR
with pdf:
    st.markdown("""
    <div class="card-shell pdf-card">
      <div class="card-top">
        <div class="card-number">02 / DOCUMENTS</div>
        <div class="card-tag">PDF WORKSPACE</div>
      </div>
      <div class="icon-box">
        <svg viewBox="0 0 48 48" fill="none" stroke="#59418F"
        stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 5h17l9 9v29H12z"/>
          <path d="M29 5v10h9"/>
          <path d="M19 24h12M19 30h12"/>
          <path d="m20 38 5-5 4 3 7-8"/>
        </svg>
      </div>
      <div class="card-title">PDF Editor</div>
      <div class="card-desc">
        Your documents, your control.
        Edit and manage PDFs in one place.
      </div>
      <div class="card-arrow">↗</div>
    </div>
    """, unsafe_allow_html=True)

    if st.button("Open PDF Editor →", key="open_pdf", use_container_width=True):
        st.switch_page("editor.py")


# WORD MEANING
with meaning:
    st.markdown("""
    <div class="card-shell word-card">
      <div class="card-top">
        <div class="card-number">03 / LEARNING</div>
        <div class="card-tag">QUICK MEANINGS</div>
      </div>
      <div class="icon-box">
        <svg viewBox="0 0 48 48" fill="none" stroke="#A65D1E"
        stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M6 10c7-3 13-2 18 2v29c-5-4-11-5-18-2z"/>
          <path d="M42 10c-7-3-13-2-18 2v29c5-4 11-5 18-2z"/>
          <path d="M24 12v29"/>
          <path d="M12 19h6M12 25h6M30 19h6M30 25h6"/>
        </svg>
      </div>
      <div class="card-title">Word Meaning</div>
      <div class="card-desc">
        Difficult words made simple.
        Understand what you read instantly.
      </div>
      <div class="card-arrow">↗</div>
    </div>
    """, unsafe_allow_html=True)

    if st.button("Explore Meanings →", key="meaning", use_container_width=True):
        st.switch_page("meaning.py")
