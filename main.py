import streamlit as st

home = st.Page("home.py", title="Home", default=True)
page = st.navigation([
    home,
    st.Page("app.py", title="Form Filler"),
    st.Page("editor.py", title="PDF Editor"),
    st.Page("meaning.py", title="Word Meaning"),
], position="hidden")

if page.title != "Home":
    st.page_link(home, label="← Home")
page.run()
