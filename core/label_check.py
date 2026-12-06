"""Label format checks for YOLO segmentation datasets.

Ultralytics silently drops images whose label files fail validation.
This module flags such files before training. No Gradio dependency.
"""

import csv
import math
import os
import yaml
from collections import Counter
from pathlib import Path

from core.config import LABEL_REPORT_DIR, LABEL_COORD_TOL

STATUSES = ("clean", "empty", "degenerate", "hard_bad")
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
# Statuses skipped when "exclude bad images" is on.
# degenerate is kept: Ultralytics loads those files without error (verified on an operational dataset).
EXCLUDE_STATUSES = ("hard_bad",)


def check_label_file(path, nc, tol=None):
    """Classify one YOLO polygon label file.

    Returns one of STATUSES. Priority: hard_bad > degenerate > clean.
      empty      : no non-blank rows.
      hard_bad   : any row with a non-numeric or non-finite token,
                   a non-integer or out-of-range class id,
                   an odd number of coordinates, or a coordinate
                   outside [-tol, 1 + tol].
      degenerate : no hard_bad row, but some row has fewer than
                   3 points (6 coordinate values).
    """
    tol = LABEL_COORD_TOL if tol is None else tol
    if not isinstance(nc, int) or nc <= 0:
        raise ValueError("nc must be a positive int")
    try:
        text = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "hard_bad"
    rows = [line.split() for line in text.splitlines() if line.strip()]
    if not rows:
        return "empty"

    hard = False
    degenerate = False
    for row in rows:
        try:
            cls = float(row[0])
            vals = [float(x) for x in row[1:]]
        except ValueError:
            hard = True
            continue
        if not all(math.isfinite(v) for v in [cls] + vals):
            hard = True
        elif (cls != int(cls) or cls < 0 or cls >= nc
              or len(vals) % 2 == 1
              or (vals and (min(vals) < -tol or max(vals) > 1 + tol))):
            hard = True
        elif len(vals) < 6:
            degenerate = True

    if hard:
        return "hard_bad"
    if degenerate:
        return "degenerate"
    return "clean"

def audit_dataset(root, nc, report_dir=None, splits=("train", "val")):
    """Check every label file under <root>/labels/<split>/ and save a CSV.

    Images without a label file are counted separately as
    'missing_label' (they are not one of the four file statuses).
    The image folder <root>/images/<split>/ is optional.
    Returns a summary dict: one count per status, 'missing_label',
    'total_labels', and 'report_path'.
    """
    report_dir = report_dir or LABEL_REPORT_DIR
    root = Path(root)
    rows = []
    for split in splits:
        label_dir = root / "labels" / split
        image_dir = root / "images" / split
        label_stems = set()
        if label_dir.is_dir():
            for path in sorted(label_dir.glob("*.txt")):
                label_stems.add(path.stem)
                rows.append((path.stem, split, check_label_file(path, nc)))
        if image_dir.is_dir():
            for path in sorted(image_dir.iterdir()):
                if (path.suffix.lower() in IMAGE_EXTS
                        and path.stem not in label_stems):
                    rows.append((path.stem, split, "missing_label"))

    os.makedirs(report_dir, exist_ok=True)
    report_path = os.path.join(report_dir, "label_report.csv")
    with open(report_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["stem", "split", "status"])
        writer.writerows(rows)

    counts = Counter(status for _, _, status in rows)
    summary = {s: counts[s] for s in STATUSES}
    summary["missing_label"] = counts["missing_label"]
    summary["total_labels"] = sum(summary[s] for s in STATUSES)
    summary["report_path"] = report_path
    return summary

def infer_nc(root):
    """Infer the class count from files directly under `root`.

    Tries the 'names' entry of any *.yaml file first, then classes.txt
    (one class name per line). Returns None when it cannot be determined.
    """
    root = Path(root)
    for yaml_path in sorted(root.glob("*.yaml")):
        try:
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        names = data.get("names") if isinstance(data, dict) else None
        if isinstance(names, (list, dict)) and names:
            return len(names)
    txt = root / "classes.txt"
    if txt.is_file():
        lines = txt.read_text(encoding="utf-8").splitlines()
        count = len([line for line in lines if line.strip()])
        return count or None
    return None

def find_excluded_stems(root, nc, statuses=EXCLUDE_STATUSES, tol=None,
                        splits=("train", "val")):
    """Return {(split, stem)} for label files that should be excluded.

    Looks at <root>/labels/<split>/*.txt for each name in `splits` only
    (other folders under labels/, such as caches or confidence copies,
    are ignored) and keeps the files whose status is in `statuses`.
    The same (split, stem) pair identifies the matching image under
    <root>/images/<split>/. Returns an empty set when <root>/labels
    does not exist.
    """
    label_root = Path(root) / "labels"
    found = set()
    for split in splits:
        split_dir = label_root / split
        if not split_dir.is_dir():
            continue
        for path in sorted(split_dir.glob("*.txt")):
            if check_label_file(path, nc, tol) in statuses:
                found.add((split, path.stem))
    return found