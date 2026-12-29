import os
import pandas as pd
import streamlit as st
import agent

st.set_page_config(page_title="Night Watch", layout="wide")
try:
    for k in ("GEMINI_API_KEY", "GEMINI_MODEL"):
        if k in st.secrets: os.environ[k] = st.secrets[k]
except FileNotFoundError:
    pass

st.title("Night Watch drone analyst")
st.caption("It takes a second look before it wakes you. Edit any frame below and the results update.")
data = pd.read_csv("frames.csv").fillna("")
with st.expander("Video frames and telemetry (editable)"):
    data = st.data_editor(data, num_rows="dynamic", width="stretch").fillna("")

@st.cache_resource(show_spinner="Analysing frames", max_entries=5)
def run(records):
    db, alerts, logs = agent.analyse(records)
    return db, alerts, logs, agent.summary(db, alerts)

records = [r for r in data.to_dict("records") if r["time"] and r["description"]]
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
        box(f"**{a['level']}: {a['message']}**\n\n{a['why']}")
with t2:
    for line in logs: st.write(line)
with t3:
    obj = st.selectbox("Object", ["all"] + list(agent.OBJECTS))
    start = st.text_input("From", "2026-12-28T00:00")
    end = st.text_input("To", "2026-12-29T23:59")
    hits = agent.search(db, None if obj == "all" else obj, start, end)
    st.dataframe(pd.DataFrame(hits, columns=["time", "zone", "object", "description"]), width="stretch")
with t4:
    q = st.text_input("Question", placeholder="What objects were in the video?")
    if q: st.write(agent.ask(q, db, alerts))
