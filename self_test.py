import cv2
import numpy as np
import os
import sys
import time
from deepface import DeepFace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import parse_deepface_rep, load_embeddings

EMB_FILE = 'embeddings.npz'
CASCADE_PATH = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'

embeddings, names_arr = load_embeddings(EMB_FILE)
if embeddings is None:
    print(f"Embeddings file '{EMB_FILE}' not found or empty. Run enroll.py first.")
    exit(1)

names = list(names_arr)
if embeddings.ndim == 1:
    embeddings = embeddings[np.newaxis, :]
embeddings = embeddings.astype(np.float32)
emb_norms = np.linalg.norm(embeddings, axis=1)

face_cascade = cv2.CascadeClassifier(CASCADE_PATH)
cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
if not cap.isOpened():
    print('Cannot open camera')
    exit(1)

print('Self-test: look at the camera. Press SPACE to capture, q to quit.')

while True:
    ret, frame = cap.read()
    if not ret:
        break

    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(50, 50))

    if len(faces) > 0:
        fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])
        pad = int(0.15 * max(fw, fh))
        x1 = max(0, fx - pad)
        y1 = max(0, fy - pad)
        x2 = min(w, fx + fw + pad)
        y2 = min(h, fy + fh + pad)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
        face_img = frame[y1:y2, x1:x2]
    else:
        face_img = None

    cv2.imshow('Self-test', frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord('q'):
        break
    if key == 32:  # SPACE
        if face_img is None:
            print('No face detected. Try again.')
            continue

        # compute embedding
        try:
            rep = DeepFace.represent(img_path=face_img, enforce_detection=False, model_name='ArcFace', detector_backend='opencv')
        except Exception as e:
            print(f'Failed to compute embedding: {e}')
            continue

        emb = parse_deepface_rep(rep)
        if emb is None:
            print('No embedding produced.')
            continue
        emb_norm = np.linalg.norm(emb)
        if emb_norm == 0:
            print('Zero-norm embedding.')
            continue

        sims = embeddings.dot(emb) / (emb_norms * emb_norm + 1e-10)
        best_idx = int(np.argmax(sims))
        best_sim = float(sims[best_idx])
        best_name = str(names[best_idx])

        print(f'Best match: {best_name} (similarity={best_sim:.4f})')

cap.release()
cv2.destroyAllWindows()
print('Done.')
