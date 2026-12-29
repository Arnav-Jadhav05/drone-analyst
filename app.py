import html, os
from datetime import datetime
import pandas as pd
import streamlit as st
import agent
import video

st.set_page_config(page_title="Night Watch", page_icon="🌙", layout="wide")
try:
    for k in ("GEMINI_API_KEY", "GEMINI_MODEL"):
        if k in st.secrets: os.environ[k] = st.secrets[k]
except FileNotFoundError:
    pass

st.markdown("""<style>
html, body, .stApp, button, input {font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", "Segoe UI", sans-serif;}
.block-container {max-width: 1120px; padding-top: 3.5rem; padding-bottom: 5rem;}
.brand {font-size: 14px; font-weight: 600; color: #6E6E73;}
.hero {font-size: 42px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.15; margin: 10px 0;}
.sub {font-size: 17px; color: #6E6E73; max-width: 620px;}
.section {font-size: 26px; font-weight: 650; letter-spacing: -0.01em; margin: 40px 0 8px;}
.verdict {font-size: 18px; margin-bottom: 8px;}
.card {border: 1px solid #E8E8ED; border-radius: 14px; padding: 20px 22px; margin: 12px 0; box-shadow: 0 1px 3px rgba(0,0,0,.04);}
.badge {display: inline-block; font-size: 12px; font-weight: 600; border-radius: 99px; padding: 2px 10px; margin-right: 10px;}
.HIGH {background: #FFE9E7; color: #B3261E;}
.MEDIUM {background: #FFF1D9; color: #8A5300;}
.meta {font-size: 13px; color: #6E6E73;}
.title {font-size: 17px; font-weight: 600; margin: 8px 0 4px;}
.why {font-size: 14px; color: #6E6E73;}
.action {font-size: 14px; margin-top: 10px; padding-top: 10px; border-top: 1px solid #E8E8ED;}
</style>""", unsafe_allow_html=True)

def section(title):
    st.markdown(f'<div class="section">{title}</div>', unsafe_allow_html=True)

st.markdown('<div class="brand">🌙 Night Watch</div><div class="hero">A clearer view of your property.</div>'
            '<div class="sub">A drone security analyst that logs what it sees and takes a second look before it wakes you.</div>',
            unsafe_allow_html=True)

section("Choose a source")
source = st.radio("Source", ["Sample data", "Upload media"], horizontal=True, label_visibility="collapsed")
records, saved = [], None
if source == "Sample data":
    data = pd.read_csv("frames.csv").fillna("")
    with st.expander("View or edit the sample frames and telemetry"):
        data = st.data_editor(data, num_rows="dynamic", width="stretch").fillna("")
    records = [r for r in data.to_dict("records") if r["time"] and r["description"]]
else:
    file = st.file_uploader("Short clip or image", type=["mp4", "mov", "jpg", "jpeg", "png"])
    c1, c2, c3 = st.columns(3)
    zone = c1.text_input("Zone (simulated)", "courtyard")
    clock = c2.text_input("Start time (simulated)", "00:01")
    gap = c3.slider("Minutes between frames (simulated)", 1, 5, 1)
    if file and st.button("Analyse", type="primary"):
        try:
            with st.spinner("Sampling frames and asking the AI. This can take a minute."):
                images = video.extract_frames(file.getvalue(), file.name)
                st.session_state.upload = (file.name, images, video.ask_gemini(images))
            st.success("Analysis complete.")
        except ValueError as e:
            st.error(f"We couldn't analyse that file. Wait a moment and press Analyse again.\n\n{e}")
    saved = st.session_state.get("upload")
    if not file or not saved or saved[0] != file.name:
        st.info("Upload a short clip or image, then press Analyse.")
        st.stop()
    try:
        start = datetime.fromisoformat(f"2026-12-29T{clock.strip()}")
    except ValueError:
        st.error("Write the start time like 00:01.")
        st.stop()
    records = video.to_rows(saved[2], zone, start, gap)

@st.cache_resource(show_spinner="Analysing frames", max_entries=5)
def run(records):
    db, alerts, logs = agent.analyse(records)
    return db, alerts, logs, agent.summary(db, alerts)

try:
    db, alerts, logs, summ = run(records)
except ValueError:
    st.error("Check the time column. Use the form 2026-12-29T00:01.")
    st.stop()

section("What needs attention")
st.markdown(f'<div class="verdict">{html.escape(summ)}</div>', unsafe_allow_html=True)
if st.button("One-sentence AI summary"):
    with st.spinner("Writing the summary"):
        st.info(agent.ask("Write one sentence summarising the video. Cover every HIGH alert first, then other important alerts. Do not call anything serious unless it has an alert.", db, alerts))
if not alerts:
    st.success("Nothing needs your attention.")
for a in sorted(alerts, key=lambda a: (a["level"] != "HIGH", a["time"])):
    t = {k: html.escape(str(v)) for k, v in a.items()}
    st.markdown(f'<div class="card"><span class="badge {t["level"]}">{t["level"].title()}</span>'
                f'<span class="meta">{t["time"].replace("T", " at ")}</span><div class="title">{t["message"]}</div>'
                f'<div class="why">{t["why"]}</div><div class="action"><b>Recommended:</b> {t["action"]}</div></div>',
                unsafe_allow_html=True)

section("What the drone observed")
if saved:
    st.caption("Boxes and labels come from the AI and can be wrong or incomplete. Counts are per frame; "
               "people and vehicles are not tracked between frames.")
    cols = st.columns(4 if saved[1][0].height > saved[1][0].width else 2)
    for i, (im, r) in enumerate(zip(saved[1], records)):
        counts = ", ".join(f"{n}: {sum(o['label'] == n for o in r['boxes'])}" for n in r["objects"]) or "nothing detected"
        with cols[i % len(cols)]:
            st.image(video.draw(im, r["boxes"]), width="stretch")
            st.caption(f"**{r['time'][11:]}** · {counts}  \n{r['description']}")
else:
    st.dataframe(pd.DataFrame(records, columns=["time", "zone", "description"]), width="stretch", hide_index=True)

section("Explore")
t1, t2, t3 = st.tabs(["Event log", "Search frames", "Ask Night Watch"])
with t1:
    if not logs: st.info("No events were logged.")
    for line in logs: st.markdown(f"- {line}")
with t2:
    times = sorted(r["time"] for r in records) or [""]
    c1, c2, c3 = st.columns(3)
    obj = c1.selectbox("Object", ["all"] + list(agent.OBJECTS))
    begin = c2.text_input("From", times[0])
    end = c3.text_input("To", times[-1])
    hits = agent.search(db, None if obj == "all" else obj, begin, end)
    if hits:
        st.dataframe(pd.DataFrame(hits, columns=["time", "zone", "object", "description"]), width="stretch", hide_index=True)
    else:
        st.info("No frames match. Try another object or a wider time range.")
with t3:
    q = st.text_input("Question", placeholder="What objects were in the video?")
    if q:
        with st.spinner("Checking the log"):
            st.write(agent.ask(q, db, alerts))
