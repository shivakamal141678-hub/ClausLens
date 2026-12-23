import streamlit as st

st.markdown("""<style>
div[class*="st-key-card"] {background:rgba(128,128,128,.08); border-radius:24px; padding:22px;
  box-shadow:0 6px 24px rgba(40,50,110,.08);}
</style>""", unsafe_allow_html=True)

st.markdown("### ✦ Aquraes")
st.title("AI Assistance")
st.caption("Choose a tool to get started")

tools = [
    ("app.py", "📝", "Form Filler", "Photo of a form in, filled form out."),
    ("editor.py", "✏️", "PDF Editor", "Change one line in a PDF."),
    ("meaning.py", "📖", "Word Meaning", "Understand a hard word."),
]
for i, (page, icon, name, text) in enumerate(tools):
    with st.container(key=f"card{i}"):
        st.subheader(f"{icon} {name}")
        st.write(text)
        st.page_link(page, label="Open →")
