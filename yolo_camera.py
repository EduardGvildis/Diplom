import os

# Обмежуємо внутрішню багатопотоковість OpenCV/TensorFlow ДО завантаження моделей —
# інакше кожна бібліотека сама розхоплює всі ядра CPU і конкурує з головним циклом
# та фоновими задачами ArcFace, через що FPS "пульсує" навіть у статичній сцені.
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("TF_NUM_INTRAOP_THREADS", "2")
os.environ.setdefault("TF_NUM_INTEROP_THREADS", "1")

from ultralytics import YOLO
from deepface import DeepFace
import cv2
cv2.setNumThreads(2)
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

# Parse camera args first so --index (USB index or RTSP/HTTP URL) is available before open_camera
cam_parser = argparse.ArgumentParser(add_help=False)
cam_parser.add_argument('--width', type=int)
cam_parser.add_argument('--height', type=int)
cam_parser.add_argument('--fps', type=int)
cam_parser.add_argument('--codec', type=str)
cam_parser.add_argument('--index', type=str)  # str: supports numeric index OR rtsp:// / http:// URL
cam_parser.add_argument('--warm_frames', type=int)
cam_parser.add_argument('--stream-id', type=int, default=0)
cam_args, _cam_rest = cam_parser.parse_known_args()
_STREAM_ID = getattr(cam_args, 'stream_id', 0)

def open_camera(source=None):
    # RTSP / HTTP URL — network camera (IMOU, Dahua, etc.)
    if isinstance(source, str) and not source.isdigit():
        print(f"Opening network camera: {source}")
        cap = cv2.VideoCapture(source)
        time.sleep(1.5)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            print(f"✅ Network camera opened: {source}")
            return cap
        cap.release()
        print(f"❌ Could not open network camera: {source}")
        return None
    # USB / built-in camera by index
    idx = int(source) if source is not None and str(source).isdigit() else None
    backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, 0]
    for backend in backends:
        indices = [idx] if idx is not None else range(0, 4)
        for i in indices:
            try:
                cap = cv2.VideoCapture(i, backend) if backend != 0 else cv2.VideoCapture(i)
                time.sleep(0.2)
                if cap.isOpened():
                    print(f"✅ Камера відкрита: index={i}, backend={backend}")
                    return cap
                cap.release()
            except cv2.error as exc:
                print(f"Camera open failed (idx={i}, backend={backend}): {exc}")
                continue
    return None

cap = open_camera(getattr(cam_args, 'index', None))
if cap is None or not cap.isOpened():
    print("❌ Камера не відкрилась. Спробуйте закрити інші програми або перевірити індекс пристрою.")
    exit()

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

# Shared frame file for web streaming (per camera stream)
STREAM_DIR  = os.path.join(BASE_DIR, 'static', 'stream')
STREAM_FILE = os.path.join(STREAM_DIR, f'cam{_STREAM_ID}.jpg')
os.makedirs(STREAM_DIR, exist_ok=True)

DEFAULT_STABILIZE_FRAMES = _rec_cfg.get("stabilize_frames", 6)
DEFAULT_SIMILARITY_THRESHOLD = _rec_cfg.get("similarity_threshold", 0.45)
TRACK_TIMEOUT = _rec_cfg.get("track_timeout", 1.2)
TRACK_MAX_DIST_SQ = _rec_cfg.get("track_max_dist_sq", 5000)
RECOG_INTERVAL = _rec_cfg.get("recog_interval", 20)  # рідше → менше навантаження на CPU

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
if not HEADLESS:
    cv2.namedWindow("YOLO + Face Recognition", cv2.WINDOW_AUTOSIZE)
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

# ── Асинхронне розпізнавання облич на повному кадрі ─────────────────────────
# ── Кеш результатів по людинах: ключ = позиція центру в сітці ────────────────
# Зберігає (name, sim, face_x1, face_y1, face_x2, face_y2, last_frame)
_person_cache: dict = {}
_person_lock  = threading.Lock()
_person_exec  = ThreadPoolExecutor(max_workers=2)
CACHE_LIFE_S  = 0.8   # секунд між повторними запусками ArcFace для тієї ж позиції
                      # (зменшено: ArcFace тепер рахується вдвічі швидше за рахунок mtcnn + меншого кропу,
                      #  тож можна оновлювати частіше — підтвердження імені (потрібно 3 з 5 збігів) настає швидше)
GRID_SIZE     = 90

def _pos_key(cx: int, cy: int) -> tuple:
    return (cx // GRID_SIZE, cy // GRID_SIZE)

def _run_arcface(person_crop: np.ndarray, cx: int, cy: int,
                 px1: int, py1: int, crop_scale: float) -> None:
    """
    Фонова задача: mtcnn шукає обличчя ВСЕРЕДИНІ bbox людини → ArcFace → кеш.
    person_crop — вже зменшений кроп; px1/py1 — позиція bbox у оригінальному кадрі.
    """
    try:
        reps = DeepFace.represent(
            img_path=person_crop,
            enforce_detection=True,
            model_name=DEEPFACE_MODEL,
            detector_backend=DEEPFACE_BACKEND,
            align=True,
        )
        if not reps:
            return
        # беремо перший (найбільший) результат
        rep  = reps[0] if isinstance(reps, list) else reps
        arr  = np.array(rep["embedding"]) if isinstance(rep, dict) else parse_deepface_rep(reps)
        if arr is None:
            return
        name, sim = match_embedding(arr)

        # перераховуємо координати обличчя в оригінальний кадр
        area = rep.get("facial_area", {}) if isinstance(rep, dict) else {}
        fx1 = px1 + int(area.get("x", 0) / crop_scale)
        fy1 = py1 + int(area.get("y", 0) / crop_scale)
        fw  = int(area.get("w", 0) / crop_scale)
        fh  = int(area.get("h", 0) / crop_scale)
        fx2, fy2 = fx1 + fw, fy1 + fh
    except Exception:
        name, sim = "Unknown", 0.0
        fx1 = fy1 = fx2 = fy2 = 0

    now = time.time()
    key = _pos_key(cx, cy)
    with _person_lock:
        prev = _person_cache.get(key)
        # Структура: (name, sim, fx1, fy1, fx2, fy2, timestamp, history_deque)
        if prev is None:
            hist = deque(maxlen=5)
        else:
            hist = prev[7]

        hist.append((name, sim))

        # Стабільне ім'я: беремо те що зустрічається найчастіше в останніх 5
        name_votes: dict = {}
        for n, s in hist:
            if n not in name_votes:
                name_votes[n] = []
            name_votes[n].append(s)

        # Ім'я підтверджене якщо з'являється >= 3 разів з 5
        confirmed_name, confirmed_sim = "Unknown", 0.0
        for n, scores in name_votes.items():
            if n != "Unknown" and len(scores) >= 3:
                avg = sum(scores) / len(scores)
                if avg > confirmed_sim:
                    confirmed_sim = avg
                    confirmed_name = n

        _person_cache[key] = (confirmed_name, confirmed_sim,
                              fx1, fy1, fx2, fy2, now, hist)

def _get_cached(cx: int, cy: int) -> tuple:
    key = _pos_key(cx, cy)
    with _person_lock:
        v = _person_cache.get(key)
        if v is None:
            return "Unknown", 0.0, 0, 0, 0, 0
        return v[0], v[1], v[2], v[3], v[4], v[5]  # name,sim,fx1,fy1,fx2,fy2

def _purge_old_cache() -> None:
    now = time.time()
    with _person_lock:
        stale = [k for k, v in _person_cache.items() if now - v[6] > 10.0]
        for k in stale:
            del _person_cache[k]

# Набір запущених задач (щоб не запускати дублі для тієї ж позиції)
_pending_keys: set = set()
_pending_lock  = threading.Lock()


def match_embedding(emb):
    if embeddings is None or emb is None:
        return "Unknown", 0.0
    emb_norm = np.linalg.norm(emb)
    if emb_norm == 0:
        return "Unknown", 0.0
    sims = embeddings.dot(emb) / (emb_norms * emb_norm + 1e-10)
    # per-person max: кожна людина має рівний шанс незалежно від кількості фото
    person_best: dict = {}
    for idx, label in enumerate(labels):
        sim = float(sims[idx])
        if label not in person_best or sim > person_best[label]:
            person_best[label] = sim
    if not person_best:
        return "Unknown", 0.0
    best_name = max(person_best, key=lambda k: person_best[k])
    best_sim = person_best[best_name]
    if best_sim < SIMILARITY_THRESHOLD:
        return "Unknown", best_sim
    return best_name, best_sim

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

YOLO_SCALE   = 0.3    # зменшено для кращого FPS на RTSP
MAX_CROP_PX  = 256   # максимальна сторона кропу перед mtcnn (зменшено для швидкодії)

# ── RTSP буфер: окремий потік щоб завжди мати останній кадр ──────────────────
_index_src = getattr(cam_args, 'index', None)
_IS_RTSP = isinstance(_index_src, str) and not str(_index_src).isdigit()

_rtsp_frame = None
_rtsp_ret   = False
_rtsp_lock  = threading.Lock()

def _rtsp_grabber():
    global _rtsp_frame, _rtsp_ret
    while True:
        ret, frame = cap.read()
        with _rtsp_lock:
            _rtsp_ret   = ret
            _rtsp_frame = frame
        if not ret:
            time.sleep(0.05)

if _IS_RTSP:
    threading.Thread(target=_rtsp_grabber, daemon=True).start()
    time.sleep(0.5)  # дати час потоку отримати перший кадр

while True:
    if _IS_RTSP:
        with _rtsp_lock:
            ret   = _rtsp_ret
            frame = _rtsp_frame.copy() if _rtsp_frame is not None else None
        if not ret or frame is None:
            time.sleep(0.01)
            continue
    else:
        ret, frame = cap.read()
        if not ret:
            break

    fh, fw = frame.shape[:2]
    if frame_count % 60 == 0:
        _purge_old_cache()

    # ── YOLO на 40% кадру ─────────────────────────────────────────────────────
    yolo_frame = cv2.resize(frame, (int(fw * YOLO_SCALE), int(fh * YOLO_SCALE)))
    results = model(yolo_frame, conf=0.4, verbose=False)
    boxes   = results[0].boxes

    boxes_centers = []
    names_conf    = []

    for box in boxes:
        if int(box.cls[0]) != 0:
            continue
        # масштабуємо координати назад
        x1c = max(0, int(box.xyxy[0][0] / YOLO_SCALE))
        y1c = max(0, int(box.xyxy[0][1] / YOLO_SCALE))
        x2c = min(fw, int(box.xyxy[0][2] / YOLO_SCALE))
        y2c = min(fh, int(box.xyxy[0][3] / YOLO_SCALE))

        cx  = (x1c + x2c) // 2
        cy  = (y1c + y2c) // 2
        key = _pos_key(cx, cy)

        # запускаємо ArcFace у фоні якщо потрібне оновлення
        with _pending_lock:
            if key not in _pending_keys:
                cached    = _person_cache.get(key)
                need_upd  = (cached is None or time.time() - cached[6] >= CACHE_LIFE_S)
                if need_upd:
                    _pending_keys.add(key)
                    # беремо ВЕСЬ bbox людини та зменшуємо до MAX_CROP_PX
                    person_crop = frame[y1c:y2c, x1c:x2c]
                    bh, bw      = person_crop.shape[:2]
                    cscale      = min(1.0, MAX_CROP_PX / max(bw, bh, 1))
                    if cscale < 1.0:
                        person_crop = cv2.resize(
                            person_crop,
                            (max(1, int(bw * cscale)), max(1, int(bh * cscale)))
                        )
                    person_crop = person_crop.copy()

                    def _submit(crop, cx_=cx, cy_=cy,
                                px1_=x1c, py1_=y1c, cs_=cscale, k=key):
                        def _done(fut):
                            with _pending_lock:
                                _pending_keys.discard(k)
                        fut = _person_exec.submit(
                            _run_arcface, crop, cx_, cy_, px1_, py1_, cs_)
                        fut.add_done_callback(_done)
                    _submit(person_crop)

        name, sim, fx1, fy1, fx2, fy2 = _get_cached(cx, cy)
        conf_percent = int(sim * 100)
        boxes_centers.append((cx, cy, x1c, y1c, x2c, y2c))
        names_conf.append((name, conf_percent))

        # малюємо box навколо обличчя якщо є, інакше навколо верхньої частини bbox
        if fx2 > fx1 and fy2 > fy1:
            bx1, by1, bx2, by2 = fx1, fy1, fx2, fy2
        else:
            head_h = max(60, int((y2c - y1c) * 0.45))
            bx1, by1, bx2, by2 = x1c, y1c, x2c, min(fh, y1c + head_h)

        color = (0, 220, 0) if name != 'Unknown' else (0, 140, 255)
        label = name
        cv2.rectangle(frame, (bx1, by1), (bx2, by2), color, 2)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.65, 2)
        cv2.rectangle(frame, (bx1, by1 - th - 8), (bx1 + tw + 4, by1), color, -1)
        cv2.putText(frame, label, (bx1 + 2, by1 - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2)

    tracker.update(boxes_centers, names_conf)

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