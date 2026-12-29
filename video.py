"""Turn an uploaded video or image into frames the agent can analyse."""
import base64, io, json, os, tempfile, time, urllib.request
from datetime import datetime, timedelta
import cv2
import numpy as np
from PIL import Image, ImageDraw

LABELS = {"person", "car", "truck", "animal", "fire"}
COLOURS = {"person": (0, 220, 0), "car": (0, 140, 255), "truck": (255, 140, 0),
           "animal": (200, 0, 200), "fire": (255, 0, 0)}
PROMPT = """You are analysing {n} frames, in time order, from a property security drone.
Reply with JSON only: a list with one item per frame, in order:
{{"description": "one short sentence of what is visible",
  "details": "clothing and actions of the people; mention a uniform or guard only if clearly visible, never mention its absence",
  "objects": [{{"label": "person|car|truck|animal|fire", "colour": "main colour", "box_2d": [ymin, xmin, ymax, xmax]}}]}}
Box values run from 0 to 1000. List only what you can actually see, at most 20 objects per frame, largest first."""

def extract_frames(data, name, count=8):
    if name.lower().endswith((".jpg", ".jpeg", ".png")):
        images = [Image.open(io.BytesIO(data)).convert("RGB")]
    else:
        with tempfile.NamedTemporaryFile(suffix=os.path.splitext(name)[1]) as tmp:
            tmp.write(data); tmp.flush()
            cap = cv2.VideoCapture(tmp.name)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            images = []
            for i in sorted({int(x) for x in np.linspace(0, max(total - 2, 0), count)}):
                cap.set(cv2.CAP_PROP_POS_FRAMES, i)
                ok, frame = cap.read()
                if ok: images.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
            cap.release()
    if not images: raise ValueError("Could not read that file. Try an MP4, JPG or PNG.")
    for im in images: im.thumbnail((1280, 1280))
    return images

def ask_gemini(images):
    key = os.getenv("GEMINI_API_KEY")
    if not key: raise ValueError("No Gemini API key is set.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    parts = [{"text": PROMPT.format(n=len(images))}]
    for im in images:
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}})
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        json.dumps({"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}}).encode(),
        {"Content-Type": "application/json", "x-goog-api-key": key})
    for wait in (3, 8, None):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                reply = "".join(p.get("text", "") for p in json.load(r)["candidates"][0]["content"]["parts"])
            result = json.loads(reply.strip().strip("`").removeprefix("json"))
            assert isinstance(result, list)
            return result
        except Exception as e:
            error = e.read().decode()[:300] if hasattr(e, "read") else repr(e)
            if wait is None: raise ValueError(f"AI analysis failed: {error}")
            time.sleep(wait)

def clean(objects):
    good = []
    for o in objects or []:
        box = o.get("box_2d", [])
        if o.get("label") in LABELS and len(box) == 4 and box[2] > box[0] and box[3] > box[1]:
            good.append(o)
    return good

def near_vehicle(objects):
    """True if a person's box touches or nearly touches a vehicle's box."""
    for v in (o for o in objects if o["label"] in ("car", "truck")):
        y0, x0, y1, x1 = v["box_2d"]
        m = max(0.5 * min(y1 - y0, x1 - x0), 20)
        for p in (o for o in objects if o["label"] == "person"):
            a, b, c, d = p["box_2d"]
            if a <= y1 + m and c >= y0 - m and b <= x1 + m and d >= x0 - m: return True
    return False

def to_rows(results, zone, start, gap):
    rows = []
    for i, r in enumerate(results):
        objects = clean(r.get("objects"))
        rows.append({"time": (start + timedelta(minutes=i * gap)).isoformat(timespec="minutes"), "zone": zone,
                     "description": r.get("description") or "Nothing described",
                     "closer_look": r.get("details") or "",
                     "objects": sorted({o["label"] for o in objects}),
                     "colours": {o["label"]: str(o.get("colour", "")).lower() for o in objects if o["label"] in ("car", "truck")},
                     "near_vehicle": near_vehicle(objects), "boxes": objects})
    return rows

def draw(image, objects):
    out = image.copy(); d = ImageDraw.Draw(out)
    for o in objects:
        y0, x0, y1, x1 = o["box_2d"]
        box = [x0 * out.width / 1000, y0 * out.height / 1000, x1 * out.width / 1000, y1 * out.height / 1000]
        d.rectangle(box, outline=COLOURS[o["label"]], width=3)
        d.text((box[0] + 3, max(box[1] - 12, 0)), o["label"], fill=COLOURS[o["label"]])
    return out
