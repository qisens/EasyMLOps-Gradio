"""Pure helpers for the HITL simulation experiment.

No gradio import and no training here. Everything works on folders and
text, so it can be tested without a GPU.

결과폴더 경로 생성, 이미지 목록 지문 만들기, 폴더 상태 판정, done.json 저장 함수
"""
import hashlib
import json
import os
import random
import csv
from datetime import datetime

import yaml

from core.config import HITL_SIM_DIR, THETA_LOW, THETA_MIN
from core.curation import image_failure_flag
from core.inf_conf import write_seg_txt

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


IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp")


def list_images(root, split):
    """Return absolute image paths of one split, sorted by name."""
    folder = os.path.join(os.path.abspath(root), "images", split)
    names = [n for n in os.listdir(folder) if n.lower().endswith(IMG_EXTS)]
    return [os.path.join(folder, n) for n in sorted(names)]


def split_initial_pool(train_images, seed, n_init):
    """Pick n_init images with a seeded sample; the rest is the hidden pool.

    The same seed and the same input always give the same result.
    """
    items = sorted(train_images)
    if not 0 < n_init < len(items):
        raise ValueError("n_init must be between 1 and len(train_images) - 1")
    picked = set(random.Random(seed).sample(items, n_init))
    init = [p for p in items if p in picked]
    pool = [p for p in items if p not in picked]
    return init, pool


def write_list_file(paths, out_path):
    """Write one image path per line (the list-file format Ultralytics reads)."""
    if not paths:
        raise ValueError("paths is empty")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(paths) + "\n")


def load_carparts_names():
    """Read the class names from the yaml shipped with the installed Ultralytics."""
    import ultralytics

    path = os.path.join(os.path.dirname(ultralytics.__file__), "cfg", "datasets", "carparts-seg.yaml")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["names"]


def write_data_yaml(out_path, root, train_list, names):
    """Write a data.yaml whose train split is a list file.

    val and test use the official folders under root.
    """
    cfg = {
        "path": os.path.abspath(root),
        "train": os.path.abspath(train_list),
        "val": "images/val",
        "test": "images/test",
        "names": names,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False, allow_unicode=True)


def select_random(pool, n, seed, k):
    """Pick n images from the pool at random.

    The same (seed, k) and the same pool always give the same result.
    """
    items = sorted(pool)
    if not 0 < n <= len(items):
        raise ValueError("n must be between 1 and len(pool)")
    rng = random.Random(f"select-{seed}-{k}")
    return sorted(rng.sample(items, n))


def select_fx(pool, pred_dir, n, theta_low=THETA_LOW, theta_min=THETA_MIN):
    """Pick n images by F(x), lowest max confidence first.

    Images with F(x) = 1 come first. A missing or empty txt means no
    detection and goes to the very front. If fewer than n images have
    F(x) = 1, the rest is filled with F(x) = 0 images, again lowest max
    confidence first.

    Args:
        pool: Image paths that can still be selected.
        pred_dir: Folder with one prediction txt per image (<stem>.txt).
        n: Number of images to select.
        theta_low, theta_min: Thresholds passed to image_failure_flag.

    Returns:
        (selected, info). selected is a sorted list of image paths.
        info has pool_size, n_flagged (F(x) = 1 in the whole pool),
        n_from_flagged, n_filled and n_no_det (no detection in the pool).
    """
    items = sorted(pool)
    if not 0 < n <= len(items):
        raise ValueError("n must be between 1 and len(pool)")
    rows = []
    for path in items:
        stem = os.path.splitext(os.path.basename(path))[0]
        flag, max_conf, n_det, _ = image_failure_flag(
            os.path.join(pred_dir, stem + ".txt"), theta_low, theta_min
        )
        conf_key = -1.0 if max_conf is None else max_conf
        rows.append((1 - flag, conf_key, path, n_det))
    rows.sort()
    n_flagged = sum(1 for r in rows if r[0] == 0)
    info = {
        "pool_size": len(items),
        "n_flagged": n_flagged,
        "n_from_flagged": min(n, n_flagged),
        "n_filled": max(0, n - n_flagged),
        "n_no_det": sum(1 for r in rows if r[3] == 0),
    }
    return sorted(r[2] for r in rows[:n]), info



def predict_pool(model, images, out_dir, imgsz, conf, iou, device, batch=16):
    """Predict images with one loaded model and write one txt per image.

    The txt format is the one the inference tab writes, so image_failure_flag
    can read it. Images that already have a txt are skipped, so an interrupted
    run can continue. Each txt is written under a temporary name and then
    renamed, so a stopped run never leaves a half-written file.

    Args:
        model: A loaded Ultralytics model (anything with a predict() method).
        images: Image paths to predict. File stems must be unique.
        out_dir: Folder for the txt files (<image stem>.txt).
        imgsz, conf, iou, device: Passed to model.predict().
        batch: Number of images per predict() call.

    Returns:
        (n_written, n_skipped)
    """
    stems = [os.path.splitext(os.path.basename(p))[0] for p in images]
    if len(set(stems)) != len(stems):
        raise ValueError("image file stems must be unique")
    os.makedirs(out_dir, exist_ok=True)

    def txt_of(stem):
        return os.path.join(out_dir, stem + ".txt")

    todo = [(p, s) for p, s in zip(images, stems) if not os.path.isfile(txt_of(s))]
    n_written = 0
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        results = model.predict(
            source=[p for p, _ in chunk], imgsz=imgsz, conf=conf, iou=iou,
            device=device, verbose=False,
        )
        if len(results) != len(chunk):
            raise RuntimeError("predict() returned a different number of results")
        for (_, stem), res in zip(chunk, results):
            tmp = txt_of(stem) + ".tmp"
            write_seg_txt(res, tmp)
            os.replace(tmp, txt_of(stem))
            n_written += 1

    missing = [s for s in stems if not os.path.isfile(txt_of(s))]
    if missing:
        raise RuntimeError(f"{len(missing)} images have no prediction txt")
    return n_written, len(images) - len(todo)


RESULT_FIELDS = [
    "seed", "method", "round", "n_labeled", "n_flagged", "n_filled", "n_no_det",
    "train_seconds", "val_map", "val_map50", "val_n", "test_map", "test_map50", "test_n",
]


def round_paths(seed, method, k, base=None):
    """Return every path one (seed, method, round) needs.

    The list file, yaml and predictions live next to the result folder,
    never inside it. Ultralytics creates the result folder itself and
    renames it when it already exists.
    """
    base = base or HITL_SIM_DIR
    method_dir = os.path.join(base, str(seed), str(method))
    inputs = os.path.join(method_dir, "inputs")
    return {
        "project": method_dir,
        "name": f"round_{int(k)}",
        "run_dir": round_dir(seed, method, k, base),
        "list_path": os.path.join(inputs, f"round_{int(k)}.txt"),
        "yaml_path": os.path.join(inputs, f"round_{int(k)}.yaml"),
        "pred_dir": os.path.join(method_dir, "pred", f"round_{int(k)}", "labels"),
    }


def read_list_file(path):
    """Read an image list file written by write_list_file."""
    with open(path, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def has_result_row(csv_path, seed, method, k):
    """Return True if the results csv already has a row for (seed, method, round)."""
    if not os.path.isfile(csv_path):
        return False
    key = (str(seed), str(method), str(int(k)))
    with open(csv_path, newline="", encoding="utf-8") as f:
        return any((r["seed"], r["method"], r["round"]) == key for r in csv.DictReader(f))


def append_result_row(csv_path, row):
    """Append one row to the results csv. The header is written once.

    None becomes an empty cell. Unknown columns are rejected.
    """
    extra = set(row) - set(RESULT_FIELDS)
    if extra:
        raise ValueError(f"unknown columns: {sorted(extra)}")
    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
    is_new = not os.path.isfile(csv_path)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RESULT_FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerow({k: ("" if row.get(k) is None else row[k]) for k in RESULT_FIELDS})


def read_done(run_dir):
    """Return the content of done.json as a dict, or None if missing or unreadable."""
    try:
        with open(os.path.join(run_dir, DONE_NAME), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None