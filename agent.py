"""Drone security analyst: detect, remember, investigate, alert."""
import json, os, re, sqlite3, urllib.request
from datetime import datetime

OBJECTS = {"person": r"\b(person|people|man|woman|someone|guard|watchman|intruder|figure)\b",
           "truck": r"\b(truck|f150|pickup)\b", "car": r"\b(car|sedan|suv|van)\b",
           "animal": r"\b(dog|cat|cow)\b", "fire": r"\b(fire|smoke|flames)\b"}
KNOWN = r"\b(uniform|staff|resident|guard|watchman|registered|known plate)\b"
NEGATED = r"\b(no|not|without)( in| a| an| wearing)? (one|person|people|intruder|vehicles?|smoke|fire|uniform|staff|resident|guard)\b"
ACTIONS = (("Several people", "Check the live feed: a group is on site at night."),
           ("Smoke or fire", "Check the area now and call the fire service."),
           ("loitering", "Send the guard to check, and keep the drone on the person."),
           ("next to a vehicle", "Send the guard to check the vehicle now."),
           ("Unidentified person", "Check the live feed and confirm who it is."),
           ("Gate open", "Close and lock the gate."),
           ("third time", "Confirm the vehicle is expected."),
           ("Unidentified", "Check the number plate against known vehicles."))
LOITER_MIN, EPISODE_GAP, VISIT_GAP = 2, 5, 10  # minutes

def llm(prompt):
    key = os.getenv("GEMINI_API_KEY")
    if not key: return None
    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
        {"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return "".join(p.get("text", "") for p in json.load(r)["candidates"][0]["content"]["parts"]).strip()
    except Exception as e:
        detail = e.read().decode()[:300] if hasattr(e, "read") else str(e)
        return f"AI call failed: {detail}"

def detect(text):
    t = re.sub(NEGATED, "", text.lower())
    found = [n for n, p in OBJECTS.items() if re.search(p, t)]
    if not found and t.strip():
        answer = llm(f"Which of {list(OBJECTS)} are in this scene? Reply with a JSON list only: {text!r}")
        try: found = [o for o in json.loads(answer.strip("`json\n ")) if o in OBJECTS]
        except Exception: pass
    return found

def known(text):
    return bool(re.search(KNOWN, re.sub(NEGATED, "", text.lower())))

def analyse(frames):
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("CREATE TABLE idx(time TEXT, zone TEXT, object TEXT, description TEXT)")
    alerts, logs, episodes, vehicles = [], [], {}, {}
    def alert(level, f, msg, why):
        alerts.append(dict(level=level, time=f["time"], message=msg, why=why,
                           action=next(a for k, a in ACTIONS if k in msg)))
    for f in sorted(frames, key=lambda f: f["time"]):
        now = datetime.fromisoformat(f["time"])
        night = now.hour >= 22 or now.hour < 6
        zone, desc = f["zone"], f["description"]
        closer = f.get("closer_look") or ""
        where = f"at {zone}, {now:%H:%M}"
        found = f["objects"] if "objects" in f else detect(desc)  # video frames arrive labelled
        for obj in found or ["nothing"]:
            db.execute("INSERT INTO idx VALUES(?,?,?,?)", (f["time"], zone, obj, desc))
        if found: logs.append(f"{desc} ({where})")
        if "fire" in found:
            alert("HIGH", f, f"Smoke or fire {where}", "Safety rule: always urgent")
        if night and re.search(r"gate (is )?(left )?open", desc.lower()):
            alert("MEDIUM", f, f"Gate open {where}", "Open gate at night")
        if "person" in found:
            e = episodes.get(zone)
            new_face = e and e["known"] and not known(desc) and not re.search(r"\b(same|still)\b", desc.lower())
            if not e or new_face or (now - e["last"]).total_seconds() / 60 > EPISODE_GAP:
                e = episodes[zone] = dict(start=now, known=False, loitered=False, checked=False)
            e["last"] = now
            people = sum(o["label"] == "person" for o in f.get("boxes", []))
            if people >= 4: e["crowd"] = True  # a group: can't tell who stayed
            if known(desc): e["known"] = True
            if night and not e["known"] and not e["checked"]:
                e["checked"] = True  # second look before alarming
                if e.get("crowd"):
                    alert("MEDIUM", f, f"Several people {where}", "A group at night; individuals are not tracked, so loitering is not judged")
                elif known(closer):
                    e["known"] = True
                    logs.append(f"Second look {where}: {closer}. No alert.")
                else:
                    alert("MEDIUM", f, f"Unidentified person {where}",
                          f"Second look: {closer or 'still unclear'}")
            if night and not e["known"] and f.get("near_vehicle") and not e.get("at_vehicle"):
                e["at_vehicle"] = True
                alert("HIGH", f, f"Unidentified person next to a vehicle {where}", "Person and vehicle are side by side at night")
            mins = (now - e["start"]).total_seconds() / 60
            if night and not e["known"] and not e["loitered"] and not e.get("crowd") and mins >= LOITER_MIN:
                e["loitered"] = True
                alert("HIGH", f, f"Person loitering {where}", f"Present {mins:.0f} min at night, not identified")
        for kind in ("truck", "car"):
            if kind not in found: continue
            colour = re.search(r"\b(blue|red|white|black|silver|grey)\b", desc.lower())
            seen = f.get("colours", {}).get(kind)
            name = f"{seen or (colour[0] if colour else 'unknown colour')} {kind}"
            v = vehicles.get(name)
            if "objects" not in f and re.search(r"\b(leaving|leaves|exits)\b", desc.lower()):
                continue
            if not v or (now - v["last"]).total_seconds() / 60 > VISIT_GAP:
                visits = v["visits"] + 1 if v else 1
                v = vehicles[name] = dict(visits=visits)
                logs.append(f"{name.capitalize()}: visit {visits} {where}")
                if visits == 3:
                    alert("MEDIUM", f, f"{name.capitalize()} seen a third time {where}",
                          "Matched on colour and type only, so it may be a different vehicle")
                if night and not (known(desc) or known(closer)):
                    alert("MEDIUM", f, f"Unidentified {name} {where}", f"Second look: {closer or 'still unclear'}")
            v["last"] = now
    db.execute("CREATE TABLE notes(note TEXT)")
    db.executemany("INSERT INTO notes VALUES(?)", [(n,) for n in logs])
    return db, alerts, logs

def search(db, obj=None, start="", end="9999"):
    return db.execute("SELECT * FROM idx WHERE (? IS NULL OR object=?) AND time BETWEEN ? AND ?",
                      (obj, obj, start, end)).fetchall()

def summary(db, alerts):
    objs = sorted({r[2] for r in search(db)} - {"nothing"})
    return f"Seen: {', '.join(objs) or 'nothing'}. {len(alerts)} alert(s), {sum(a['level']=='HIGH' for a in alerts)} high."

def ask(question, db, alerts):
    import time
    context = f"Frames: {search(db)}\nAlerts: {alerts}"
    prompt = f"Answer only from this drone log. If it isn't there, say so.\n{context}\nAgent notes: {db.execute('SELECT note FROM notes').fetchall()}\nQuestion: {question}"
    for wait in (2, 5, 0):
        answer = llm(prompt)
        if answer and not answer.startswith("AI call failed"):
            return answer
        time.sleep(wait)
    return f"The AI model is busy or unavailable. Please try again in a minute. {summary(db, alerts)}"
