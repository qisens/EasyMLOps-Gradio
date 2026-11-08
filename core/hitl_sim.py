"""Pure helpers for the HITL simulation experiment.

No gradio import and no training here. Everything works on folders and
text, so it can be tested without a GPU.

결과폴더 경로 생성, 이미지 목록 지문 만들기, 폴더 상태 판정, done.json 저장 함수
"""
import hashlib
import json
import os

from datetime import datetime
from core.config import HITL_SIM_DIR

DONE_NAME = "done.json"


def round_dir(seed, method, k, base=None):
    """Return the result folder of one (seed, method, round).

    Layout: <base>/<seed>/<method>/round_<k>
    """
    return os.path.join(base or HITL_SIM_DIR, str(seed), str(method), f"round_{int(k)}")


def list_fingerprint(paths):
    """Return a SHA-256 hex digest of an image list, ignoring order."""
    joined = "\n".join(sorted(str(p) for p in paths))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def run_status(run_dir, fingerprint=None):
    """Classify a result folder.

    Returns:
        "new":     the folder does not exist.
        "partial": the folder exists but done.json is missing or unreadable
                   (the run was interrupted).
        "stale":   done.json exists but its fingerprint differs from the
                   given one (the image list changed after the run).
        "done":    done.json exists (and the fingerprint matches, if given).
    """
    if not os.path.isdir(run_dir):
        return "new"
    done_path = os.path.join(run_dir, DONE_NAME)
    if not os.path.isfile(done_path):
        return "partial"
    try:
        with open(done_path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return "partial"
    if not isinstance(data, dict):
        return "partial"
    if fingerprint is not None and data.get("fingerprint") != fingerprint:
        return "stale"
    return "done"


def write_done(run_dir, fingerprint, **extra):
    """Write done.json after a training run finished with return code 0."""
    info = {
        "fingerprint": fingerprint,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }
    info.update(extra)
    os.makedirs(run_dir, exist_ok=True)
    tmp = os.path.join(run_dir, DONE_NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    os.replace(tmp, os.path.join(run_dir, DONE_NAME))