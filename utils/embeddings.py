"""
Shared utilities for loading, saving, and computing face embeddings.

All I/O goes through load_embeddings() / save_embeddings() so that:
  - allow_pickle is never required (names stored as Unicode, not object dtype)
  - writes are atomic: written to .tmp then renamed so readers never see a partial file
  - backward-compat: old files saved with dtype=object are auto-migrated on first load
"""

from __future__ import annotations

import os
import re
import logging
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# Allowed characters: Unicode letters/digits, space, hyphen, underscore.
# Rejects path separators, dots, quotes, semicolons, etc.
_NAME_RE = re.compile(r'^[\w\s\-]{1,100}$', re.UNICODE)


def validate_name(name: str) -> str:
    """Return the sanitised name or raise ValueError if it is unsafe.

    Rules:
      - Must be 1–100 characters
      - Only Unicode word characters (letters, digits, _), spaces, hyphens
      - No path separators (/, \\, ..), no quotes, no shell metacharacters
    """
    name = name.strip()
    if not name:
        raise ValueError("Name must not be empty.")
    if not _NAME_RE.match(name):
        raise ValueError(
            "Name contains invalid characters. "
            "Use only letters, digits, spaces, hyphens, or underscores."
        )
    return name


# ---------------------------------------------------------------------------
# Embedding vector extraction
# ---------------------------------------------------------------------------

def parse_deepface_rep(rep: object) -> Optional[np.ndarray]:
    """Extract the embedding vector from a DeepFace.represent() return value.

    DeepFace may return a dict, a list of dicts, or a plain list of floats
    depending on its version.  Returns a float32 ndarray or None on failure.
    """
    vec = None
    if rep is None:
        return None
    if isinstance(rep, dict):
        vec = rep.get("embedding") or rep.get("represent") or rep.get("embeddings")
    elif isinstance(rep, list):
        if len(rep) == 0:
            return None
        if isinstance(rep[0], dict):
            vec = rep[0].get("embedding") or rep[0].get("represent") or rep[0].get("embeddings")
        else:
            vec = rep
    else:
        vec = rep

    if vec is None:
        return None
    try:
        arr = np.array(vec, dtype=np.float32)
        if arr.size == 0:
            return None
        return arr
    except (ValueError, TypeError) as exc:
        logger.warning("parse_deepface_rep: could not convert to array: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------

def load_embeddings(filepath: str) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Load embeddings and name labels from *filepath*.

    Returns (embeddings, names) where:
      - embeddings is a float32 ndarray of shape (N, D)
      - names is a str ndarray of shape (N,)
    Both are None if the file does not exist or cannot be loaded.

    Handles legacy files saved with allow_pickle / dtype=object by migrating
    them transparently.
    """
    if not os.path.isfile(filepath):
        return None, None
    try:
        # Preferred: no pickle needed (modern save format)
        data = np.load(filepath)
        embs = data["embeddings"].astype(np.float32)
        names = data["names"].astype(str)
        return embs, names
    except ValueError:
        # Legacy file: saved with dtype=object, requires pickle
        logger.info("load_embeddings: migrating legacy pickle file %s", filepath)
        try:
            data = np.load(filepath, allow_pickle=True)
            embs = data["embeddings"].astype(np.float32)
            names = np.array([str(n) for n in data["names"]], dtype="U200")
            # Immediately re-save in safe format so future loads don't need pickle
            save_embeddings(filepath, embs, names)
            return embs, names
        except Exception as exc:
            logger.error("load_embeddings: failed to load %s: %s", filepath, exc)
            return None, None
    except Exception as exc:
        logger.error("load_embeddings: failed to load %s: %s", filepath, exc)
        return None, None


def save_embeddings(filepath: str, embeddings: np.ndarray, names: list[str] | np.ndarray) -> bool:
    """Save embeddings and names to *filepath* using an atomic write.

    The file is first written to <filepath>.tmp, then renamed so that readers
    never observe a partially-written file.  Names are stored as Unicode
    strings (dtype='U200') so no pickle is ever needed on load.

    Returns True on success, False on failure.
    """
    names_arr = np.array([str(n) for n in names], dtype="U200")
    # np.savez appends ".npz" unless the name already ends in ".npz",
    # so we write to "<filepath>.tmp" which numpy saves as "<filepath>.tmp.npz",
    # then rename to the final path.
    tmp_stem = filepath + ".tmp"
    tmp_actual = tmp_stem + ".npz"
    try:
        np.savez(tmp_stem, embeddings=embeddings.astype(np.float32), names=names_arr)
        os.replace(tmp_actual, filepath)
        return True
    except OSError as exc:
        logger.error("save_embeddings: failed to save %s: %s", filepath, exc)
        for p in (tmp_stem, tmp_actual):
            try:
                os.remove(p)
            except OSError:
                pass
        return False
