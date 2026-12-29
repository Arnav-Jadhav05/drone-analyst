import csv, agent

db, alerts, logs = agent.analyse(list(csv.DictReader(open("frames.csv"))))
msgs = " | ".join(a["message"] for a in alerts)

def test_truck_logged(): assert len(agent.search(db, "truck")) == 5
def test_loiter_at_midnight(): assert "Person loitering at main gate, 00:04" in msgs
def test_guard_dismissed(): assert "back fence" not in msgs
def test_delivery_no_alert(): assert "14:30" not in msgs
def test_third_visit(): assert "third time" in msgs
def test_smoke(): assert "Smoke or fire" in msgs
def test_negation(): assert agent.detect("No one on the driveway") == []

def run(*rows):
    return agent.analyse([dict(time=f"2026-12-29T{t}", zone="gate", description=d, closer_look=c) for t, d, c in rows])
def text(*rows): return " | ".join(a["message"] for a in run(*rows)[1])

def test_no_uniform_is_not_known(): assert "Unidentified person" in text(("00:01", "Person at gate", "Man with no uniform"))
def test_not_in_uniform(): assert "Unidentified person" in text(("00:01", "Person not in uniform at gate", ""))
def test_intruder_after_guard(): assert "Unidentified" in text(("00:01", "Guard in uniform at gate", ""), ("00:03", "Hooded man at gate", ""))
def test_guard_stays_known(): assert text(("00:01", "Guard at gate", ""), ("00:04", "Same person still there", "")) == ""
def test_watchman(): assert text(("00:01", "Watchman at gate", "")) == ""
def test_figure_and_van(): assert agent.detect("Hooded figure beside a van") == ["person", "car"]
def test_nobody(): assert agent.detect("Nobody at the gate, no intruder") == []
def test_leaving_is_not_a_visit(): assert "third" not in text(("09:00", "Red car arrives", ""), ("11:00", "Red car arrives", ""), ("13:00", "Red car leaving", ""))
def test_empty(): assert agent.analyse([])[1] == []
