from __future__ import annotations

import os
import re
import argparse
import sys
from typing import List, Tuple
import numpy as np
from deepface import DeepFace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import parse_deepface_rep, save_embeddings


def _load_embedding_config() -> Tuple[str, str]:
    """Reads model_name/detector_backend from config.yaml so enrollment
    matches the backend used for live recognition in yolo_camera.py."""
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml")
    try:
        import yaml
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        emb_cfg = cfg.get("embedding", {})
        return emb_cfg.get("model_name", "ArcFace"), emb_cfg.get("detector_backend", "opencv")
    except Exception:
        return "ArcFace", "opencv"


MODEL_NAME, DETECTOR_BACKEND = _load_embedding_config()


def gather_images_from_dataset(dataset_dir: str) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    for root, _dirs, files in os.walk(dataset_dir):
        rel = os.path.relpath(root, dataset_dir)
        for fn in files:
            if not fn.lower().endswith((".jpg", ".jpeg", ".png")):
                continue
            path = os.path.join(root, fn)
            if rel in ('.', './'):
                base = os.path.splitext(fn)[0]
                name = re.sub(r"_?\d+$", "", base).strip()
            else:
                name = os.path.basename(rel)
            items.append((path, name))
    return items


def build_embeddings(source_dirs: List[str], out_file: str) -> bool:
    embs: List[np.ndarray] = []
    labels: List[str] = []
    for src in source_dirs:
        if not os.path.exists(src):
            continue
        if os.path.isdir(src):
            items = gather_images_from_dataset(src)
        else:
            items = []
        for path, name in items:
            try:
                print(f"Processing {path} -> {name}")
                rep = DeepFace.represent(img_path=path, enforce_detection=False, model_name=MODEL_NAME, detector_backend=DETECTOR_BACKEND)
                vec = parse_deepface_rep(rep)
                if vec is None:
                    print(f"  -> no embedding for {path} (type={type(rep)})")
                    continue
                embs.append(vec)
                labels.append(name)
            except Exception as e:
                print(f"  Error processing {path}: {e}")

    if len(embs) == 0:
        print("No embeddings were created. Add images and try again.")
        return False

    embs = np.vstack(embs)
    if not save_embeddings(out_file, embs, labels):
        print("Failed to save embeddings file.")
        return False
    print(f"Saved {len(labels)} embeddings to {out_file}")
    return True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument('--sources', nargs='+', default=['faces', 'dataset'])
    p.add_argument('--out', default='embeddings.npz')
    args = p.parse_args()
    srcs = [s for s in args.sources if os.path.exists(s)]
    if not srcs:
        print('No source folders found (tried:', args.sources, ')')
        return
    build_embeddings(srcs, args.out)


if __name__ == '__main__':
    main()
