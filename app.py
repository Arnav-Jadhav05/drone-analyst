import os
import pandas as pd
import streamlit as st
import agent
import video
from datetime import datetime

st.set_page_config(page_title="Night Watch", layout="wide")
try:
    for k in ("GEMINI_API_KEY", "GEMINI_MODEL"):
        if k in st.secrets: os.environ[k] = st.secrets[k]
except FileNotFoundError:
    pass

st.title("Night Watch drone analyst")
st.caption("It takes a second look before it wakes you. Edit any frame below and the results update.")
source = st.radio("Source", ["Sample data", "Upload video or image"], horizontal=True)
records = []
if source == "Sample data":
    data = pd.read_csv("frames.csv").fillna("")
    with st.expander("Video frames and telemetry (editable)"):
        data = st.data_editor(data, num_rows="dynamic", width="stretch").fillna("")
    records = [r for r in data.to_dict("records") if r["time"] and r["description"]]
else:
    file = st.file_uploader("Short clip or image", type=["mp4", "mov", "jpg", "jpeg", "png"])
    c1, c2, c3 = st.columns(3)
    zone = c1.text_input("Zone (simulated telemetry)", "courtyard")
    clock = c2.text_input("Start time (simulated)", "00:01")
    gap = c3.slider("Minutes between sampled frames (simulated)", 1, 5, 1)
    if file and st.button("Analyse"):
        try:
            with st.spinner("Sampling frames and asking the AI"):
                images = video.extract_frames(file.getvalue(), file.name)
                st.session_state.upload = (file.name, images, video.ask_gemini(images))
        except ValueError as e:
            st.error(str(e))
    saved = st.session_state.get("upload")
    if not file or not saved or saved[0] != file.name:
        st.info("Upload a file and press Analyse.")
        st.stop()
    try:
        start = datetime.fromisoformat(f"2026-12-29T{clock.strip()}")
    except ValueError:
        st.error("Write the start time like 00:01.")
        st.stop()
    records = video.to_rows(saved[2], zone, start, gap)
    st.caption("Boxes and labels come from the AI and can be wrong or incomplete. Counts are per frame; "
               "people and vehicles are not tracked between frames.")
    cols = st.columns(4 if saved[1][0].height > saved[1][0].width else 2)
    for i, (im, r) in enumerate(zip(saved[1], records)):
        counts = ", ".join(f"{n}: {sum(o['label'] == n for o in r['boxes'])}" for n in r["objects"]) or "nothing detected"
        cols[i % len(cols)].image(video.draw(im, r["boxes"]), caption=f"{r['time'][11:]} | {counts} | {r['description']}")

@st.cache_resource(show_spinner="Analysing frames", max_entries=5)
def run(records):
    db, alerts, logs = agent.analyse(records)
    return db, alerts, logs, agent.summary(db, alerts)

try:
    db, alerts, logs, summ = run(records)
except ValueError:
    st.error("Check the time column. Use the form 2026-12-29T00:01.")
    st.stop()

st.subheader(summ)
if st.button("One-sentence AI summary"):
        st.info(agent.ask("Write one sentence summarising the video. Cover every HIGH alert first, then other important alerts. Do not call anything serious unless it has an alert.", db, alerts))
t1, t2, t3, t4 = st.tabs(["Alerts", "Log", "Search frames", "Ask"])
with t1:
    for a in alerts:
        box = st.error if a["level"] == "HIGH" else st.warning
        box(f"**{a['level']}: {a['message']}**\n\n{a['why']}\n\n**Recommended:** {a['action']}")
with t2:
    for line in logs: st.write(line)
with t3:
    obj = st.selectbox("Object", ["all"] + list(agent.OBJECTS))
    times = sorted(r["time"] for r in records) or [""]
    start = st.text_input("From", times[0])
    end = st.text_input("To", times[-1])
    hits = agent.search(db, None if obj == "all" else obj, start, end)
    st.dataframe(pd.DataFrame(hits, columns=["time", "zone", "object", "description"]), width="stretch")
with t4:
    q = st.text_input("Question", placeholder="What objects were in the video?")
    if q: st.write(agent.ask(q, db, alerts))
