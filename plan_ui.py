import streamlit as st


def render_plan_card(title, premium, details):
    """Show a compact, consistent plan and usage summary."""
    with st.container(border=True):
        left, right = st.columns([3, 1])

        with left:
            st.markdown(f"**{title}**")

        with right:
            st.markdown("**Premium**" if premium else "**Free**")

        for detail in details:
            st.caption(detail)


def render_premium_benefits(premium=False):
    """Display Free and Premium comparison cards."""
    mine = " ✅ Your plan"
    free_tag = "" if premium else mine
    paid_tag = mine if premium else ""

    st.html(f"""
<style>
.plan {{
    border-radius:18px;
    padding:18px 20px;
    margin-bottom:14px;
    line-height:1.9;
    transition:transform .2s, box-shadow .2s;
}}
.plan:hover {{ transform:translateY(-4px); }}
.plan h4 {{ margin:0 0 8px; padding:0; color:inherit; }}
.plan ul {{ list-style:none; margin:0; padding:0; }}
.plan li {{ margin:0; }}
.plan.free {{
    color:#1e293b;
    border:1px solid #cbd5e1;
    background:
        radial-gradient(#94a3b855 1px, transparent 1.5px) 0 0/14px 14px,
        linear-gradient(145deg, #ffffff, #e8eefc);
    box-shadow:0 6px 16px #0f172a1f;
}}
.plan.paid {{
    color:#3b2600;
    border:1px solid #f59e0b;
    background:
        repeating-linear-gradient(45deg, #ffffff40 0 8px, transparent 8px 18px),
        linear-gradient(135deg, #fff3c4, #ffd166 55%, #ffb347);
    box-shadow:0 8px 26px #f59e0b66;
}}
.plan small {{ opacity:.75; }}
</style>

<div class="plan free">
  <h4>Free · ₹0{free_tag}</h4>
  <ul>
    <li>📝 <b>1</b> new form per week</li>
    <li>♻️ <b>5</b> saved-form reuses per week</li>
    <li>✏️ <b>10</b> saved-form edits per week</li>
    <li>⚡ Automatic profile autofill</li>
    <li>✏️ <b>10</b> PDF edits per week</li>
    <li>📖 <b>20</b> new word explanations per day</li>
    <li>📊 <b>3</b> image explanations per day</li>
    <li>💾 Unlimited cached explanations</li>
    <li>🚫 Ad-free experience</li>
  </ul>
</div>

<div class="plan paid">
  <h4>⭐ Premium · ₹79/month{paid_tag}</h4>
  <ul>
    <li>📝 <b>10</b> new forms per week</li>
    <li>♻️ Unlimited saved-form reuse and edits</li>
    <li>⚡ Automatic profile autofill</li>
    <li>✏️ <b>Unlimited</b> PDF edits</li>
    <li>📖 <b>75</b> new word explanations per day</li>
    <li>📊 <b>6</b> image explanations per day</li>
    <li>💾 Unlimited cached explanations</li>
    <li>🚫 Ad-free experience</li>
  </ul>
  <small>Starts after your payment is approved.</small>
</div>
""")