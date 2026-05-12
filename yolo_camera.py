from ultralytics import YOLO
from deepface import DeepFace
import cv2
import os
import sys
import time
import argparse
import numpy as np
from collections import deque
import hashlib
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import parse_deepface_rep, load_embeddings

# ── Load config ──────────────────────────────────────────────────────────────
def _load_config() -> dict:
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml")
    if not os.path.isfile(cfg_path):
        return {}
    try:
        import yaml  # PyYAML
        with open(cfg_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}

_CFG = _load_config()
_cam_cfg = _CFG.get("camera", {})
_rec_cfg = _CFG.get("recognition", {})
_emb_cfg = _CFG.get("embedding", {})
_paths_cfg = _CFG.get("paths", {})
_notif_cfg = _CFG.get("notifications", {})
_sec_cfg = _CFG.get("security", {})

WEBHOOK_URL: str = _notif_cfg.get("webhook_url", "") or ""
BLACKLIST: set = set(_sec_cfg.get("blacklist", []) or [])

print("🚀 Запуск YOLO...")
model = YOLO("yolov8n.pt")

def open_camera():
    backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, 0]
    for backend in backends:
        for idx in range(0, 4):
            try:
                cap = cv2.VideoCapture(idx, backend) if backend != 0 else cv2.VideoCapture(idx)
                time.sleep(0.2)
                if cap.isOpened():
                    print(f"✅ Камера відкрита: index={idx}, backend={backend}")
                    return cap
                cap.release()
            except cv2.error as exc:
                print(f"Camera open failed (idx={idx}, backend={backend}): {exc}")
                continue
    return None

cap = open_camera()
if cap is None or not cap.isOpened():
    print("❌ Камера не відкрилась. Спробуйте закрити інші програми або перевірити індекс пристрою.")
    exit()

# quick parse for camera tuning args (width/height/fps/codec/warm_frames) — set capture props early
cam_parser = argparse.ArgumentParser(add_help=False)
cam_parser.add_argument('--width', type=int)
cam_parser.add_argument('--height', type=int)
cam_parser.add_argument('--fps', type=int)
cam_parser.add_argument('--codec', type=str)
cam_parser.add_argument('--index', type=int)
cam_parser.add_argument('--warm_frames', type=int)
cam_args, _cam_rest = cam_parser.parse_known_args()

_CODEC_MAP = {
    'MJPG': cv2.VideoWriter_fourcc(*'MJPG'),
    'YUYV': cv2.VideoWriter_fourcc(*'YUYV'),
    'H264': cv2.VideoWriter_fourcc(*'H264'),
    'MP4V': cv2.VideoWriter_fourcc(*'MP4V'),
}

try:
    codec_str = (getattr(cam_args, 'codec', None) or _cam_cfg.get('codec', 'AUTO') or 'AUTO').upper()
    if codec_str != 'AUTO' and codec_str in _CODEC_MAP:
        cap.set(cv2.CAP_PROP_FOURCC, _CODEC_MAP[codec_str])
    if getattr(cam_args, 'width', None):
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(cam_args.width))
    if getattr(cam_args, 'height', None):
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(cam_args.height))
    if getattr(cam_args, 'fps', None):
        cap.set(cv2.CAP_PROP_FPS, int(cam_args.fps))
except Exception:
    pass

# configuration (CLI args override config.yaml which overrides built-in defaults)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FACES_DIR = os.path.join(BASE_DIR, _paths_cfg.get("faces_dir", "faces"))
LOG_FILE = os.path.join(BASE_DIR, _paths_cfg.get("log_file", "log.txt"))
EMB_FILE = os.path.join(BASE_DIR, _paths_cfg.get("embeddings_file", "embeddings.npz"))
YOLO_MODEL = _paths_cfg.get("yolo_model", "yolov8n.pt")

# Shared frame file for web streaming
STREAM_DIR = os.path.join(BASE_DIR, 'static', 'stream')
STREAM_FILE = os.path.join(STREAM_DIR, 'latest.jpg')
os.makedirs(STREAM_DIR, exist_ok=True)

DEFAULT_STABILIZE_FRAMES = _rec_cfg.get("stabilize_frames", 6)
DEFAULT_SIMILARITY_THRESHOLD = _rec_cfg.get("similarity_threshold", 0.45)
TRACK_TIMEOUT = _rec_cfg.get("track_timeout", 1.2)
TRACK_MAX_DIST_SQ = _rec_cfg.get("track_max_dist_sq", 5000)

DEFAULT_REQUESTED_FPS = _cam_cfg.get("fps", 30)
DEFAULT_REQUESTED_WIDTH = _cam_cfg.get("width", 640)
DEFAULT_REQUESTED_HEIGHT = _cam_cfg.get("height", 360)
LOW_FPS_THRESHOLD = _cam_cfg.get("low_fps_threshold", 6.0)

DEEPFACE_MODEL = _emb_cfg.get("model_name", "ArcFace")
DEEPFACE_BACKEND = _emb_cfg.get("detector_backend", "opencv")
CACHE_MAX_ENTRIES = _emb_cfg.get("cache_max_entries", 200)
ASYNC_WORKERS = _emb_cfg.get("async_workers", 2)

# CLI args for recognition behavior (parsed after camera tuning)
parser = argparse.ArgumentParser(add_help=False)
parser.add_argument('--stabilize', type=int, default=DEFAULT_STABILIZE_FRAMES)
parser.add_argument('--threshold', type=float, default=DEFAULT_SIMILARITY_THRESHOLD)
parser.add_argument('--headless', action='store_true')
parser.add_argument('--warm-frames', type=int, default=_cam_cfg.get("warm_frames", 10))
args, _ = parser.parse_known_args()
STABILIZE_FRAMES = max(1, args.stabilize)
SIMILARITY_THRESHOLD = float(args.threshold)
cam_warm = getattr(cam_args, 'warm_frames', None)
arg_warm = getattr(args, 'warm_frames', None)
if cam_warm is not None:
    WARM_FRAMES = int(cam_warm)
elif arg_warm is not None:
    WARM_FRAMES = int(arg_warm)
else:
    WARM_FRAMES = _cam_cfg.get("warm_frames", 10)
HEADLESS = bool(getattr(args, 'headless', False))
try:
    # apply requested or default width/height to improve FPS
    if getattr(cam_args, 'width', None):
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(cam_args.width))
    else:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, DEFAULT_REQUESTED_WIDTH)

    if getattr(cam_args, 'height', None):
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(cam_args.height))
    else:
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, DEFAULT_REQUESTED_HEIGHT)

    # try to set desired FPS; not all cameras respect this. use provided fps or default
    if getattr(cam_args, 'fps', None):
        cap.set(cv2.CAP_PROP_FPS, int(cam_args.fps))
    else:
        cap.set(cv2.CAP_PROP_FPS, DEFAULT_REQUESTED_FPS)

    if getattr(cam_args, 'warm_frames', None):
        # pass-through, will be used later
        pass
except Exception:
    pass

# report actual capture properties
try:
    actual_w = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    actual_h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    actual_fps = cap.get(cv2.CAP_PROP_FPS)
    print(f"Camera properties set: {int(actual_w)}x{int(actual_h)} @ {actual_fps} FPS (requested {getattr(cam_args, 'fps', DEFAULT_REQUESTED_FPS)})")
except Exception:
    pass

# brief warm-up to estimate actual FPS; if it's extremely low, attempt to lower resolution and request lower fps
try:
    sample = 8
    t0 = time.time()
    got = 0
    for i in range(sample):
        ret, _ = cap.read()
        if ret:
            got += 1
        else:
            time.sleep(0.05)
    t1 = time.time()
    elapsed = max(1e-6, t1 - t0)
    est_fps = got / elapsed
    print(f"Estimated capture FPS: {est_fps:.2f}")
    if est_fps < LOW_FPS_THRESHOLD:
        print("Low FPS detected — attempting to reduce resolution to improve performance...")
        try:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
            cap.set(cv2.CAP_PROP_FPS, 15)
            # small pause to let camera adjust
            time.sleep(0.3)
            # re-sample
            t0 = time.time()
            got = 0
            for i in range(6):
                ret, _ = cap.read()
                if ret:
                    got += 1
            t1 = time.time()
            est2 = got / max(1e-6, t1 - t0)
            print(f"After downscale: estimated FPS {est2:.2f}")
        except Exception:
            pass
except Exception:
    pass

# load embeddings if available
embeddings, labels = load_embeddings(EMB_FILE)
emb_norms = None
if embeddings is not None:
    emb_norms = np.linalg.norm(embeddings, axis=1)
    print(f"Loaded {len(labels)} embeddings from {EMB_FILE}")
else:
    print(f"Embeddings file '{EMB_FILE}' not found or empty. Run build_embeddings.py to create it.")

# Also prepare simple template list from `faces/` for quick tests (fallback)
face_templates = []
if os.path.isdir(FACES_DIR):
    for fn in os.listdir(FACES_DIR):
        if fn.lower().endswith((".jpg", ".jpeg", ".png")):
            face_templates.append(os.path.join(FACES_DIR, fn))

# load OpenCV Haar cascade for face detection (used inside person bbox)
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

# simple LRU cache for embeddings to avoid repeated DeepFace calls
EMB_CACHE = OrderedDict()

def _img_hash(img):
    try:
        small = cv2.resize(img, (160, 160))
        _, buf = cv2.imencode('.jpg', small, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
        h = hashlib.sha1(buf.tobytes()).hexdigest()
        return h
    except Exception:
        return None

# Async worker setup: submit embedding computations to background thread(s)
EXECUTOR = ThreadPoolExecutor(max_workers=ASYNC_WORKERS)
# track pending submissions to avoid duplicates: key -> Future
PENDING = {}
PENDING_LOCK = threading.Lock()

def _compute_and_cache(img, key):
    try:
        rep = DeepFace.represent(img_path=img, enforce_detection=False, model_name=DEEPFACE_MODEL, detector_backend=DEEPFACE_BACKEND)
        arr = parse_deepface_rep(rep)
        if arr is None:
            return None
        with PENDING_LOCK:
            if key in PENDING:
                del PENDING[key]
        EMB_CACHE[key] = arr
        if len(EMB_CACHE) > CACHE_MAX_ENTRIES:
            EMB_CACHE.popitem(last=False)
        return arr
    except Exception as exc:
        print(f"_compute_and_cache error: {exc}")
        with PENDING_LOCK:
            if key in PENDING:
                del PENDING[key]
        return None

def verify_against_templates(face_img):
    # fallback verification using DeepFace.verify against images in `faces/`
    best_name = "Unknown"
    best_score = 0.0
    if not face_templates:
        return best_name, 0

    for tpl in face_templates:
        try:
            res = DeepFace.verify(img1_path=face_img, img2_path=tpl, enforce_detection=False)
            dist = res.get('distance', None)
            if dist is None:
                continue
            conf = max(0.0, 1.0 - dist)
            if conf > best_score:
                best_score = conf
                best_name = os.path.splitext(os.path.basename(tpl))[0]
        except Exception:
            continue

    return best_name, int(best_score * 100)

def get_embedding(face_img):
    key = _img_hash(face_img) if face_img is not None else None
    if key is not None and key in EMB_CACHE:
        emb = EMB_CACHE.pop(key)
        EMB_CACHE[key] = emb
        return emb
    try:
        rep = DeepFace.represent(img_path=face_img, enforce_detection=False, model_name=DEEPFACE_MODEL, detector_backend=DEEPFACE_BACKEND)
        arr = parse_deepface_rep(rep)
        if arr is None:
            return None
        if key is not None:
            EMB_CACHE[key] = arr
            if len(EMB_CACHE) > CACHE_MAX_ENTRIES:
                EMB_CACHE.popitem(last=False)
        return arr
    except Exception as exc:
        print(f"get_embedding error: {exc}")
        return None

def get_embedding_async(face_img):
    """Non-blocking: return cached embedding if present; otherwise enqueue computation and return None."""
    if face_img is None:
        return None
    key = _img_hash(face_img)
    if key is None:
        return None
    # return from cache if ready
    if key in EMB_CACHE:
        emb = EMB_CACHE.pop(key)
        EMB_CACHE[key] = emb
        return emb
    # otherwise submit background job if not already pending
    with PENDING_LOCK:
        if key not in PENDING:
            try:
                fut = EXECUTOR.submit(_compute_and_cache, face_img.copy(), key)
                PENDING[key] = fut
            except Exception:
                pass
    return None

def match_embedding(emb):
    if embeddings is None or emb is None:
        return "Unknown", 0.0
    # cosine similarity
    emb_norm = np.linalg.norm(emb)
    if emb_norm == 0:
        return "Unknown", 0.0
    sims = embeddings.dot(emb) / (emb_norms * emb_norm + 1e-10)
    best_idx = int(np.argmax(sims))
    best_sim = float(sims[best_idx])
    best_name = str(labels[best_idx])
    if best_sim < SIMILARITY_THRESHOLD:
        return "Unknown", float(best_sim)
    return best_name, float(best_sim)

class SimpleTracker:
    def __init__(self):
        self.next_id = 1
        self.tracks = {}  # id -> dict

    def update(self, boxes_centers, names_conf):
        # boxes_centers: list of (cx,cy, x1,y1,x2,y2)
        results = []

        for bc, nc in zip(boxes_centers, names_conf):
            cx, cy, x1, y1, x2, y2 = bc
            name, conf = nc
            # find nearest track
            best_tid = None
            best_dist = 1e9
            for tid, t in self.tracks.items():
                tx, ty = t['center']
                d = (tx - cx) ** 2 + (ty - cy) ** 2
                if d < best_dist and d < TRACK_MAX_DIST_SQ:
                    best_dist = d
                    best_tid = tid

            if best_tid is None:
                tid = self.next_id
                self.next_id += 1
                self.tracks[tid] = {
                    'center': (cx, cy),
                    'history': deque(maxlen=STABILIZE_FRAMES),  # stores names
                    'conf_history': deque(maxlen=STABILIZE_FRAMES),  # stores confidences
                    'last_seen': time.time(),
                    'enter_time': time.time(),
                    'current_name': name
                }
                # log Entered when first seen as recognized
                if name != "Unknown":
                    log_event(name, "Entered")
                self.tracks[tid]['history'].append(name)
                self.tracks[tid]['conf_history'].append(conf)
                results.append((tid, name, conf, x1, y1, x2, y2))
            else:
                tid = best_tid
                t = self.tracks[tid]
                t['center'] = (cx, cy)
                t['last_seen'] = time.time()
                t['history'].append(name)
                t['conf_history'].append(conf)

                # stabilized name: most common in history
                hist = list(t['history'])
                stab_name = max(set(hist), key=hist.count) if hist else name

                # compute stabilized confidence: average confs for entries matching stab_name
                confs = [c for n, c in zip(t['history'], t['conf_history']) if n == stab_name]
                stab_conf = int(sum(confs) / len(confs)) if confs else conf

                prev = t.get('current_name')
                if prev != stab_name:
                    # if transitioned from Unknown -> recognized, log Entered
                    if (prev == 'Unknown' or prev is None) and stab_name != 'Unknown':
                        log_event(stab_name, 'Entered')
                    t['current_name'] = stab_name

                results.append((tid, stab_name, stab_conf, x1, y1, x2, y2))

        # detect lost tracks
        now = time.time()
        lost = []
        for tid, t in list(self.tracks.items()):
            if now - t['last_seen'] > TRACK_TIMEOUT:
                # log Left using most common name in history
                name = max(set(t['history']), key=t['history'].count) if t['history'] else 'Unknown'
                if name != 'Unknown':
                    duration = int(now - t['enter_time'])
                    log_event(name, f"Left (duration {duration}s)")
                lost.append(tid)

        for tid in lost:
            del self.tracks[tid]

        return results

def _send_webhook(payload: dict) -> None:
    if not WEBHOOK_URL:
        return
    try:
        import json as _json
        import urllib.request
        data = _json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            WEBHOOK_URL, data=data,
            headers={'Content-Type': 'application/json'}, method='POST')
        urllib.request.urlopen(req, timeout=5)
    except Exception as exc:
        print(f"Webhook error: {exc}")


def log_event(name: str, action: str) -> None:
    ts = time.strftime('%Y-%m-%d %H:%M:%S')
    is_blacklisted = name in BLACKLIST

    # Prefix blacklisted persons with ALERT in the log
    log_name = f"⚠ {name}" if is_blacklisted else name
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{ts} - {log_name} - {action}\n")

    if 'Entered' in action and WEBHOOK_URL:
        if name == 'Unknown':
            payload = {'event': 'unknown_detected', 'name': 'Unknown', 'timestamp': ts}
        elif is_blacklisted:
            payload = {'event': 'blacklisted_detected', 'name': name, 'timestamp': ts}
        else:
            payload = None
        if payload:
            threading.Thread(target=_send_webhook, args=(payload,), daemon=True).start()


tracker = SimpleTracker()

fps_time = time.time()
frame_count = 0
fps = 0.0

while True:
    ret, frame = cap.read()
    if not ret:
        break

    results = model(frame)

    boxes = results[0].boxes

    boxes_centers = []
    names_conf = []

    for box in boxes:
        cls = int(box.cls[0])

        # 0 = людина
        if cls == 0:
            x1, y1, x2, y2 = map(int, box.xyxy[0])

            # crop with bounds check (person bbox)
            h, w = frame.shape[:2]
            x1c, y1c = max(0, x1), max(0, y1)
            x2c, y2c = min(w, x2), min(h, y2)
            person_img = frame[y1c:y2c, x1c:x2c]

            # detect face(s) inside person bbox and prefer face crops for embedding
            face_for_emb = None
            best_name = "Unknown"
            best_sim = 0.0
            try:
                if person_img.size != 0:
                    gray = cv2.cvtColor(person_img, cv2.COLOR_BGR2GRAY)
                    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 30))
                    if len(faces) > 0:
                        # evaluate all detected faces (check cache/async results)
                        for fx, fy, fw, fh in faces:
                            try:
                                crop = person_img[fy:fy+fh, fx:fx+fw]
                            except Exception:
                                continue
                            # use synchronous embedding for first frames to avoid initial 'Unknown'
                            if frame_count < WARM_FRAMES:
                                emb = get_embedding(crop)
                            else:
                                emb = get_embedding_async(crop)
                            if emb is None:
                                # not ready yet
                                continue
                            if embeddings is not None:
                                m_name, sim = match_embedding(emb)
                                if sim > best_sim:
                                    best_sim = sim
                                    best_name = m_name
                                    face_for_emb = crop
                            else:
                                t_name, t_conf = verify_against_templates(crop)
                                sim = t_conf / 100.0
                                if sim > best_sim:
                                    best_sim = sim
                                    best_name = t_name
                                    face_for_emb = crop
            except (cv2.error, ValueError) as exc:
                print(f"Face detection error: {exc}")

            # If a ready face crop produced a match, use it. Otherwise try full person crop or fallback.
            if face_for_emb is not None and best_name != "Unknown":
                name = best_name
                conf_percent = int(best_sim * 100)
            else:
                # try cached/async embedding for whole person crop
                if frame_count < WARM_FRAMES:
                    emb = get_embedding(person_img)
                else:
                    emb = get_embedding_async(person_img)
                if emb is not None and embeddings is not None:
                    match_name, sim = match_embedding(emb)
                    name = match_name
                    conf_percent = int(sim * 100)
                elif embeddings is None:
                    # no precomputed embeddings -> try template verification on whole person
                    name, conf_percent = verify_against_templates(person_img)
                else:
                    # no embedding ready yet -> Unknown for now
                    name = "Unknown"
                    conf_percent = 0

            cx = (x1c + x2c) // 2
            cy = (y1c + y2c) // 2
            boxes_centers.append((cx, cy, x1c, y1c, x2c, y2c))
            names_conf.append((name, conf_percent))

    tracked = tracker.update(boxes_centers, names_conf)

    # draw
    for tid, name, conf, x1, y1, x2, y2 in tracked:
        # conf < 0 means embedding pending (processing)
        if isinstance(conf, int) and conf < 0:
            label = 'Processing...'
            status = 'Processing'
            color = (0, 255, 255)
        else:
            label = f"{name} ({conf}%)" if name != 'Unknown' else 'Unknown'
            status = 'Recognized' if name != 'Unknown' and conf >= 40 else 'Unknown'
            color = (0, 255, 0) if status == 'Recognized' else (0, 165, 255)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        cv2.putText(frame, f"Status: {status}", (x1, y2 + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 1)

    # FPS
    frame_count += 1
    now_t = time.time()
    if now_t - fps_time >= 1.0:
        fps = frame_count / (now_t - fps_time)
        fps_time = now_t
        frame_count = 0

    cv2.putText(frame, f"FPS: {int(fps)}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)

    # Write annotated frame for web streaming (atomic rename to avoid partial reads)
    try:
        _, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
        tmp = STREAM_FILE + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(buf.tobytes())
        os.replace(tmp, STREAM_FILE)
    except Exception:
        pass

    if not HEADLESS:
        cv2.imshow("YOLO + Face Recognition", frame)

        if cv2.waitKey(1) == 27:
            break

cap.release()
if not HEADLESS:
    try:
        cv2.destroyAllWindows()
    except Exception:
        pass