"""Deployment gate: compare a new model with the deployed one on ground-truth mAP"""
import csv
import json
import os
from datetime import datetime

from core.config import GATE_DIR, GATE_DEVICE, GATE_DELTA

DEPLOYED_JSON = "deployed.json"
GATE_LOG_CSV = "gate_log.csv"
GATE_LOG_COLUMNS = [
    "time", "old_weights", "new_weights",
    "map_old", "map_new", "diff", "delta", "n_images", "decision",
]

def gate_decision(map_new, map_old, delta):
    """Pass only if the new model beats the old one by more than delta"""
    return map_new > map_old + delta


def delta_from_spread(values):
    """Return max - min of 'values' as the gate margin (delta)

    Intended input: round 0 test mAP of the same setup across seeds
    Needs at least two values, because one value has no spread
    """
    values = [float(v) for v in values]
    if len(values) < 2:
        raise ValueError("need at least two values to measure the spread")
    return max(values) - min(values)


def evaluate(weights, data_yaml, split="test", device=None, project=None):
    """Evaluate weights on one split with a fixed protocol (batch=1, fp32)

    Returns a dict: mask mAP50-95 ("map"), mask mAP50 ("map50"),
    and the number of images actually evaluated ("n_images")
    """
    # Lazy import: keeps this module importable without torch/GPU
    from ultralytics import YOLO

    seen = {}

    def _grab_seen(validator):
        # Images Ultralytics really evaluated (corrupt ones are excluded)
        seen["n"] = int(validator.seen)

    # Optional: keep the validation output under a given project folder
    extra = {"project": str(project), "name": split, "exist_ok": True} if project else {}

    model = YOLO(str(weights))
    model.add_callback("on_val_end", _grab_seen)
    metrics = model.val(
        data=str(data_yaml),
        split=split,
        batch=1,
        quantize=32,
        device=GATE_DEVICE if device is None else device,
        plots=False,
        verbose=False,
        **extra,
    )
    return {
        "map": float(metrics.seg.map),
        "map50": float(metrics.seg.map50),
        "n_images": seen.get("n"),
    }

def read_deployed(gate_dir=GATE_DIR):
    """Return the deployed weights path, or None if deployed.json does not exist"""
    path = os.path.join(gate_dir, DEPLOYED_JSON)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("weights")

def write_deployed(weights, gate_dir=GATE_DIR):
    """Record 'weights' as the currently deployed model"""
    os.makedirs(gate_dir, exist_ok=True)
    data = {"weights": weights, "updated": datetime.now().isoformat(timespec="seconds")}
    with open(os.path.join(gate_dir, DEPLOYED_JSON), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def append_gate_log(row, gate_dir=GATE_DIR):
    """Append one gate result (dict with GATE_LOG_COLUMNS keys) to gate_log.csv"""
    os.makedirs(gate_dir, exist_ok=True)
    path = os.path.join(gate_dir, GATE_LOG_CSV)
    is_new = not os.path.isfile(path)
    with open(path, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=GATE_LOG_COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)

def run_gate(new_weights, data_yaml, split="test", delta=None, gate_dir=GATE_DIR):
    """Compare new weights with the deployed ones, log the result, promote on pass

    delta=None uses GATE_DELTA from config
    Raises FileNotFoundError if no baseline has been assigned with write_deployed
    """
    old_weights = read_deployed(gate_dir)
    if old_weights is None:
        raise FileNotFoundError("deployed.json not found: assign a baseline with write_deployed first")
    delta = GATE_DELTA if delta is None else delta

    old = evaluate(old_weights, data_yaml, split)
    new = evaluate(new_weights, data_yaml, split)
    passed = gate_decision(new["map"], old["map"], delta)

    append_gate_log({
        "time": datetime.now().isoformat(timespec="seconds"),
        "old_weights": old_weights,
        "new_weights": str(new_weights),
        "map_old": old["map"],
        "map_new": new["map"],
        "diff": new["map"] - old["map"],
        "delta": delta,
        "n_images": new["n_images"],
        "decision": "pass" if passed else "fail",
    }, gate_dir)

    # Promote only when the gate passes
    if passed:
        write_deployed(str(new_weights), gate_dir)
    return {"passed": passed, "map_old": old["map"], "map_new": new["map"], "delta": delta}
