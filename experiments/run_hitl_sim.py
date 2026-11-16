"""Run the HITL simulation (Experiment A): random vs F(x) selection.

Run from the repository root:
    PYTHONPATH=. python experiments/run_hitl_sim.py --dry-run
"""
import gc
import argparse
import json
import os
import sys
import subprocess
import time

from core.config import (
    CARPARTS_ROOT,
    HITL_DEVICE,
    HITL_EPOCHS,
    HITL_N_ADD,
    HITL_N_INIT,
    HITL_ROUNDS,
    HITL_SEEDS,
    HITL_SIM_DIR,
    HITL_TRAIN_BATCH,
    HITL_TRAIN_IMGSZ,
    HITL_TRAIN_LR0,
    HITL_TRAIN_MODEL,
    HITL_RESULTS_CSV,
    HITL_PRED_BATCH,
    HITL_PRED_CONF,
    HITL_PRED_IMGSZ,
    HITL_PRED_IOU,
)
from core.hitl_sim import (
    list_fingerprint,
    list_images,
    read_list_file,
    round_paths,
    run_status,
    split_initial_pool,
    select_random,
    load_carparts_names,
    write_data_yaml,
    write_list_file,
    read_done,
    write_done,
    append_result_row,
    has_result_row,
    predict_pool,
    select_fx,
)
from core.yolo_train import build_train_cmd

from core.gate import evaluate

# "init" is round 0, shared by both methods of one seed
METHODS = ("random", "fx")


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seeds", type=int, nargs="+", default=list(HITL_SEEDS))
    p.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS))
    p.add_argument("--max-round", type=int, default=HITL_ROUNDS)
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan only: no GPU, no files written")
    p.add_argument("--show-cmd", action="store_true",
                   help="with --dry-run, also print the training command of rounds that would run")
    p.add_argument("--prepare-only", action="store_true",
                   help="write the round_0 list file and data yaml, then stop (no training)")
    return p.parse_args()


def make_cmd(seed, method, k):
    """Build the training command of one round (nothing is run)."""
    rp = round_paths(seed, method, k)
    return build_train_cmd(
        task="segment",
        data=rp["yaml_path"],
        model=HITL_TRAIN_MODEL,
        imgsz=HITL_TRAIN_IMGSZ,
        epochs=HITL_EPOCHS,
        batch=HITL_TRAIN_BATCH,
        lr0=HITL_TRAIN_LR0,
        device=HITL_DEVICE,
        seed=seed,
        name=rp["name"],
        project=rp["project"],
    )


def mask_arg(arg):
    """Hide absolute paths: result-folder paths become relative, others a file name."""
    key, sep, val = arg.partition("=")
    if not sep or not os.path.isabs(val):
        return arg
    if val.startswith(HITL_SIM_DIR):
        val = os.path.relpath(val, HITL_SIM_DIR)
    else:
        val = os.path.basename(val)
    return f"{key}={val}"


def prepare_init(seed, init):
    """Write the round_0 list file and data yaml; never overwrite a different list."""
    rp = round_paths(seed, "init", 0)
    if os.path.isfile(rp["list_path"]):
        if read_list_file(rp["list_path"]) != init:
            sys.exit("round_0 list differs from the current split: stop")
        return rp, "kept"
    os.makedirs(os.path.dirname(rp["list_path"]), exist_ok=True)
    write_list_file(init, rp["list_path"])
    write_data_yaml(rp["yaml_path"], CARPARTS_ROOT, rp["list_path"], load_carparts_names())
    return rp, "written"


def predict_remaining(weights, remaining, out_dir):
    """Predict the unlabeled images with a trained model and free the GPU afterwards."""
    from ultralytics import YOLO  # lazy: keeps this script importable without a GPU

    model = YOLO(str(weights))
    n_written, n_skipped = predict_pool(
        model, remaining, out_dir, HITL_PRED_IMGSZ, HITL_PRED_CONF,
        HITL_PRED_IOU, HITL_DEVICE, batch=HITL_PRED_BATCH,
    )
    print(f"  predicted {n_written} images ({n_skipped} reused)")
    del model
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except ImportError:
        pass


def prepare_round(seed, method, k, pool):
    """Make the train list and data yaml of round k (k >= 1) from the previous round.

    An existing list file is kept as is (resume): the selection is never redone.
    """
    rp = round_paths(seed, method, k)
    info_path = os.path.splitext(rp["list_path"])[0] + ".info.json"
    if os.path.isfile(rp["list_path"]):
        info = {}
        if os.path.isfile(info_path):
            with open(info_path, encoding="utf-8") as f:
                info = json.load(f)
        return rp, info
    prev_method, prev_k = ("init", 0) if k == 1 else (method, k - 1)
    labeled = read_list_file(round_paths(seed, prev_method, prev_k)["list_path"])
    taken = set(labeled)
    remaining = [p for p in pool if p not in taken]
    if method == "random":
        chosen, info = select_random(remaining, HITL_N_ADD, seed, k), {}
    elif method == "fx":
        prev_run = round_paths(seed, prev_method, prev_k)["run_dir"]
        weights = os.path.join(prev_run, "weights", "best.pt")
        if not os.path.isfile(weights):
            sys.exit(f"fx round_{k}: model of round_{prev_k} is missing, train it first")
        predict_remaining(weights, remaining, rp["pred_dir"])
        chosen, info = select_fx(remaining, rp["pred_dir"], HITL_N_ADD)
    else:
        sys.exit(f"unknown method: {method}")
    os.makedirs(os.path.dirname(rp["list_path"]), exist_ok=True)
    write_data_yaml(rp["yaml_path"], CARPARTS_ROOT, rp["list_path"], load_carparts_names())
    with open(info_path, "w", encoding="utf-8") as f:
        json.dump(info, f)
    write_list_file(sorted(labeled + chosen), rp["list_path"])  # last: marks the round as selected
    return rp, info


def train_round(seed, method, k, fingerprint, n_labeled):
    """Train one round with the platform's command; skip rounds that are done."""
    rp = round_paths(seed, method, k)
    status = run_status(rp["run_dir"], fingerprint)
    if status == "done":
        done = read_done(rp["run_dir"])
        if done.get("epochs") != HITL_EPOCHS:
            sys.exit(f"{method} round_{k}: finished with other epochs, stop")
        print(f"  {method} round_{k}: already done, skipped")
        return done
    if status != "new":
        sys.exit(f"{method} round_{k} is {status}: check the folder by hand, nothing was deleted")
    log_path = os.path.splitext(rp["list_path"])[0] + ".log"
    start = time.time()
    with open(log_path, "w", encoding="utf-8") as log:
        code = subprocess.run(
            make_cmd(seed, method, k), stdout=log, stderr=subprocess.STDOUT
        ).returncode
    if code != 0:
        sys.exit(f"{method} round_{k}: training failed (exit {code}), see the .log file")
    write_done(
        rp["run_dir"], fingerprint, seed=seed, method=method, round=k,
        n_labeled=n_labeled, epochs=HITL_EPOCHS,
        train_seconds=round(time.time() - start, 1),
    )
    return read_done(rp["run_dir"])


def record_round(seed, method, k, done, info=None):
    """Evaluate the finished round on val and test, then append one CSV row."""
    if has_result_row(HITL_RESULTS_CSV, seed, method, k):
        print(f"  {method} round_{k}: result row exists, skipped")
        return
    rp = round_paths(seed, method, k)
    weights = os.path.join(rp["run_dir"], "weights", "best.pt")
    row = {
        "seed": seed, "method": method, "round": k,
        "n_labeled": done["n_labeled"], "train_seconds": done["train_seconds"],
    }
    for split in ("val", "test"):
        res = evaluate(weights, rp["yaml_path"], split,
                       project=os.path.join(rp["run_dir"], "eval"))
        row[f"{split}_map"] = res["map"]
        row[f"{split}_map50"] = res["map50"]
        row[f"{split}_n"] = res["n_images"]
    for key in ("n_flagged", "n_filled", "n_no_det"):
        if info and key in info:
            row[key] = info[key]
    os.makedirs(os.path.dirname(HITL_RESULTS_CSV), exist_ok=True)
    append_result_row(HITL_RESULTS_CSV, row)
    print(f"  {method} round_{k}: val mAP {row['val_map']:.4f}, test mAP {row['test_map']:.4f}")


def plan_round(seed, method, k, init):
    """Return (status, list_known) for one round without touching the GPU."""
    rp = round_paths(seed, method, k)
    if method == "init":
        fp = list_fingerprint(init)
    elif os.path.isfile(rp["list_path"]):
        fp = list_fingerprint(read_list_file(rp["list_path"]))
    else:
        fp = None  # list is made later, from the previous round's model
    return run_status(rp["run_dir"], fp), fp is not None


def main():
    args = parse_args()
    if not CARPARTS_ROOT:
        sys.exit("CARPARTS_ROOT is not set")
    train_images = list_images(CARPARTS_ROOT, "train")
    print(f"train images: {len(train_images)}")

    for seed in args.seeds:
        init, pool = split_initial_pool(train_images, seed, HITL_N_INIT)
        print(f"seed {seed}: init {len(init)}, pool {len(pool)}")
        rounds = [("init", 0)]
        for method in args.methods:
            rounds += [(method, k) for k in range(1, args.max_round + 1)]
        for method, k in rounds:
            status, known = plan_round(seed, method, k, init)
            note = "" if known else "  (list not made yet)"
            print(f"  {method:6s} round_{k}  {status}{note}")
            if args.show_cmd and status == "new":
                print("    " + " ".join(mask_arg(a) for a in make_cmd(seed, method, k)))

        if args.dry_run:
            continue
        rp, how = prepare_init(seed, init)
        if args.prepare_only:
            print(f"  round_0 inputs {how}: {len(read_list_file(rp['list_path']))} images")
            for method in args.methods:
                if method == "fx":
                    print("  fx rounds need trained models: skipped")
                    continue
                for k in range(1, args.max_round + 1):
                    rp, _ = prepare_round(seed, method, k, pool)
                    print(f"  {method} round_{k} list: {len(read_list_file(rp['list_path']))} images")
            continue
        done = train_round(seed, "init", 0, list_fingerprint(init), len(init))
        record_round(seed, "init", 0, done)
        for method in args.methods:
            for k in range(1, args.max_round + 1):
                rp, info = prepare_round(seed, method, k, pool)
                lst = read_list_file(rp["list_path"])
                done = train_round(seed, method, k, list_fingerprint(lst), len(lst))
                record_round(seed, method, k, done, info)


if __name__ == "__main__":
    main()