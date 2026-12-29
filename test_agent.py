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

import video
from datetime import datetime
def shot(*objs, details=""):
    return {"description": "A frame", "details": details,
            "objects": [{"label": l, "colour": "black", "box_2d": b} for l, b in objs]}
def messages(results):
    return [a["message"] for a in agent.analyse(video.to_rows(results, "road", datetime(2026, 12, 29, 0, 1), 1))[1]]
CAR, BY_CAR, FAR = ("car", [600, 0, 750, 200]), ("person", [650, 210, 700, 240]), ("person", [100, 700, 150, 730])

def test_person_next_to_car(): assert any("next to a vehicle" in m for m in messages([shot(CAR, BY_CAR)]))
def test_person_far_from_car(): assert not any("next to a vehicle" in m for m in messages([shot(CAR, FAR)]))
def test_video_loitering(): assert any("loitering" in m for m in messages([shot(FAR)] * 4))
def test_video_guard_dismissed(): assert messages([shot(FAR, details="Security guard in uniform")]) == []
def test_bad_box_ignored(): assert video.clean([{"label": "car", "box_2d": [1, 2]}]) == []
def test_every_alert_has_action(): assert all(a["action"] for a in alerts)
def test_crowd_is_not_loitering():
    got = messages([shot(*[("person", [100, x, 150, x + 30]) for x in (100, 300, 500, 700)])] * 4)
    assert got == ["Several people at road, 00:01"]
