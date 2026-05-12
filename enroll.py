import cv2
import os
import argparse
import time
import numpy as np
from deepface import DeepFace
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import parse_deepface_rep, load_embeddings, save_embeddings, validate_name

# Simple enrollment script: capture faces, compute averaged embedding, append to embeddings.npz

EMB_FILE = "embeddings.npz"
CASCADE_PATH = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'

parser = argparse.ArgumentParser(description='Enroll a new person: capture faces and add embedding')
parser.add_argument('--name', required=True, help='Name of the person to enroll')
parser.add_argument('--count', type=int, default=8, help='Number of face captures to collect (default 8)')
parser.add_argument('--delay', type=float, default=0.5, help='Seconds between automatic captures when using auto mode')
parser.add_argument('--auto', action='store_true', help='Auto-capture when face detected (no key press)')
parser.add_argument('--camera', type=int, default=0, help='Camera index (default 0)')
parser.add_argument('--no-test', action='store_true', help='Do not run self_test after enrollment')
args = parser.parse_args()

try:
    name = validate_name(args.name)
except ValueError as e:
    print(f'Invalid name: {e}')
    exit(1)
count_target = max(1, args.count)

face_cascade = cv2.CascadeClassifier(CASCADE_PATH)
cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
if not cap.isOpened():
    print('❌ Cannot open camera')
    exit(1)

print(f"Starting enrollment for: {name}")
print('Instructions:')
print(" - Press SPACE to capture (or use --auto to capture automatically when face detected)")
print(" - Press q to quit")

collected = []
last_capture = 0.0

while len(collected) < count_target:
    ret, frame = cap.read()
    if not ret:
        print('Failed to read frame from camera')
        break

    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(50, 50))

    face_img = None
    if len(faces) > 0:
        fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])
        # expand a little margin
        pad = int(0.15 * max(fw, fh))
        x1 = max(0, fx - pad)
        y1 = max(0, fy - pad)
        x2 = min(w, fx + fw + pad)
        y2 = min(h, fy + fh + pad)
        face_img = frame[y1:y2, x1:x2]
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)

    cv2.putText(frame, f"Captured: {len(collected)}/{count_target}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)
    cv2.imshow('Enroll - press SPACE to capture, q to quit', frame)

    key = cv2.waitKey(1) & 0xFF
    if args.auto and face_img is not None and (time.time() - last_capture) >= args.delay:
        collected.append(face_img.copy())
        last_capture = time.time()
        print(f'Auto-captured {len(collected)}/{count_target}')
    elif not args.auto and key == 32:  # SPACE
        if face_img is not None:
            collected.append(face_img.copy())
            print(f'Captured {len(collected)}/{count_target}')
        else:
            print('No face detected, not captured')
    elif key == ord('q'):
        print('Aborted by user')
        break

cap.release()
cv2.destroyAllWindows()

if len(collected) == 0:
    print('No faces collected. Exiting.')
    exit(1)

# compute embeddings for each collected face
embs = []
for i, img in enumerate(collected):
    try:
        rep = DeepFace.represent(img_path=img, enforce_detection=False, model_name='ArcFace', detector_backend='opencv')
        vec = parse_deepface_rep(rep)
        if vec is None:
            print(f'[{i}] No embedding produced, skipping')
            continue
        embs.append(vec)
        print(f'[{i}] Embedding ok')
    except Exception as e:
        print(f'[{i}] Failed to compute embedding: {e}')

if len(embs) == 0:
    print('No valid embeddings obtained. Exiting.')
    exit(1)

# average embeddings and normalize
embs = np.stack(embs, axis=0)
avg = np.mean(embs, axis=0)
norm = np.linalg.norm(avg)
if norm > 0:
    avg = avg / norm
avg = avg.astype(np.float32)

# load existing embeddings (if present) and append
existing_embs, existing_names_arr = load_embeddings(EMB_FILE)
if existing_embs is not None and existing_names_arr is not None:
    existing_names = list(existing_names_arr)
    if existing_embs.ndim == 1:
        existing_embs = existing_embs[np.newaxis, :]
    new_embs = np.vstack([existing_embs.astype(np.float32), avg[np.newaxis, :]])
    new_names = existing_names + [name]
else:
    new_embs = avg[np.newaxis, :]
    new_names = [name]

# save (atomic write via utils.embeddings)
if not save_embeddings(EMB_FILE, new_embs, new_names):
    print('Failed to save embeddings.')
    exit(1)
print(f'Saved embeddings to {EMB_FILE}. Total persons: {len(new_names)}')

print('Enrollment completed.')

# Auto-run self-test if available: allows single-person verification immediately after enroll
self_test_path = os.path.join(os.path.dirname(__file__), 'self_test.py')
if not getattr(args, 'no_test', False) and os.path.isfile(self_test_path):
    try:
        print('Запускаю автоматичну перевірку (self_test.py)...')
        subprocess.run([sys.executable, self_test_path])
    except Exception as e:
        print(f'Не вдалося запустити self_test.py: {e}')
