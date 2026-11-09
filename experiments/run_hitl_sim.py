"""Run the HITL simulation (Experiment A): random vs F(x) selection.

Run from the repository root:
    PYTHONPATH=. python experiments/run_hitl_sim.py --dry-run
"""
import argparse
import os
import sys

from core.config import (
    CARPARTS_ROOT,
    HITL_DEVICE,
    HITL_EPOCHS,
    HITL_N_INIT,
    HITL_ROUNDS,
    HITL_SEEDS,
    HITL_SIM_DIR,
    HITL_TRAIN_BATCH,
    HITL_TRAIN_IMGSZ,
    HITL_TRAIN_LR0,
    HITL_TRAIN_MODEL,
)
from core.hitl_sim import (
    list_fingerprint,
    list_images,
    read_list_file,
    round_paths,
    run_status,
    split_initial_pool,
)
from core.yolo_train import build_train_cmd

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

    if not args.dry_run:
        sys.exit("training is not implemented yet: use --dry-run")


if __name__ == "__main__":
    main()