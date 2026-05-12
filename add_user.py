import os
import sys
import time
import argparse
import cv2
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import validate_name
from utils.cloud_storage import upload_photo, is_configured as cloud_ok


def parse_args():
    p = argparse.ArgumentParser(description='Capture photos for a new user and optionally rebuild embeddings')
    p.add_argument('--name', required=True, help='Person name (used as filename prefix)')
    p.add_argument('--count', type=int, default=5, help='Number of photos to capture (default: 5)')
    p.add_argument('--out', default='faces', help='Output folder for photos (default: faces)')
    p.add_argument('--rebuild', action='store_true', help='Run build_embeddings.py after capture')
    return p.parse_args()


def ensure_dir(path):
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)


def main():
    args = parse_args()

    try:
        raw_name = validate_name(args.name)
    except ValueError as e:
        print(f'Invalid name: {e}')
        return

    ensure_dir(args.out)

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print('Cannot open camera')
        return

    name = raw_name.replace(' ', '_')
    saved = 0
    idx = 1
    print(f"Press SPACE to capture one photo (need {args.count}). Press 'q' to quit.")

    while saved < args.count:
        ret, frame = cap.read()
        if not ret:
            print('Failed to read from camera')
            break

        disp = frame.copy()
        cv2.putText(disp, f"{name} - {saved}/{args.count}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0,255,0), 2)
        cv2.imshow('Capture - press SPACE', disp)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        if key == 32:  # SPACE
            fn = f"{name}_{idx}.jpg"
            path = os.path.join(args.out, fn)
            cv2.imwrite(path, frame)
            print(f"Saved {path}")
            if cloud_ok():
                url = upload_photo(path, raw_name)
                if url:
                    print(f"  → Cloudinary: {url}")
            saved += 1
            idx += 1
            time.sleep(0.3)

    cap.release()
    cv2.destroyAllWindows()

    if saved > 0 and args.rebuild:
        print('Rebuilding embeddings...')
        try:
            subprocess.run(["python", "build_embeddings.py", "--sources", args.out, "--out", "embeddings.npz"], check=True)
            print('Rebuilt embeddings.npz')
        except Exception as e:
            print('Failed to rebuild embeddings:', e)


if __name__ == '__main__':
    main()
