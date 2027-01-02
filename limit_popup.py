import time
import streamlit as st
import streamlit.components.v1 as components
from plan_ui import render_premium_benefits

JS = """<script>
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
</script>"""

def go_to_premium(flag, paywall, db, email):
    shown_before = st.session_state.get(flag)
    st.session_state[flag] = True
    with st.sidebar:
        components.html(JS.replace("TAP", str(time.time())), height=1)
        if not shown_before:
            render_premium_benefits()
            paywall(db, email)
