"""Recompute the Experiment B gate from the Experiment A CSV (no GPU)

delta and every decision use the mAP of one split (default val).
The test mAP is only reported for the final deployed models.
Use --split test to reproduce the original test-based numbers.
"""
import argparse
import csv
import os

from core.config import (HITL_DELTA_SWEEP_FACTORS, HITL_RESULTS_CSV, HITL_ROUNDS,
                         HITL_SEEDS, HITL_SIM_DIR)
from core.gate import delta_from_spread
from core.hitl_stats import replay_chain, replay_control

METHODS = ("random", "fx")
FIELDS = ["seed", "method", "round", "kind", "map_old", "map_new", "diff", "delta", "decision"]


def load_map(path, split):
    """Map (seed, method, round) -> mask mAP50-95 of one split from the Experiment A CSV"""
    table = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            table[(int(r["seed"]), r["method"], int(r["round"]))] = float(r[f"{split}_map"])
    return table


def maps_of(table, seed, method):
    """Return (round 0 mAP, [round 1..R mAP]) of one chain"""
    init = table[(seed, "init", 0)]
    rounds = [table[(seed, method, k)] for k in range(1, HITL_ROUNDS + 1)]
    return init, rounds


def count_passes(table, delta):
    """Return (chain passes, control passes) over all seeds and methods"""
    chain = control = 0
    for seed in HITL_SEEDS:
        for method in METHODS:
            init, rounds = maps_of(table, seed, method)
            rows, _ = replay_chain(init, rounds, delta)
            chain += sum(r["passed"] for r in rows)
            control += sum(r["passed"] for r in replay_control(init, rounds, delta))
    return chain, control


def main():
    p = argparse.ArgumentParser(description="Recompute the gate from the Experiment A CSV")
    p.add_argument("--split", choices=("val", "test"), default="val")
    args = p.parse_args()

    table = load_map(HITL_RESULTS_CSV, args.split)
    test = load_map(HITL_RESULTS_CSV, "test")
    delta = delta_from_spread([table[(s, "init", 0)] for s in HITL_SEEDS])
    print(f"split = {args.split}, delta = {delta:.6f}")

    out_rows = []
    for seed in HITL_SEEDS:
        for method in METHODS:
            init, rounds = maps_of(table, seed, method)
            chain, last = replay_chain(init, rounds, delta)
            control = replay_control(init, rounds, delta)
            for kind, rows in (("chain", chain), ("control", control)):
                for k, r in enumerate(rows, start=1):
                    out_rows.append({"seed": seed, "method": method, "round": k, "kind": kind,
                                     "map_old": r["map_old"], "map_new": r["map_new"],
                                     "diff": r["diff"], "delta": delta,
                                     "decision": "pass" if r["passed"] else "fail"})
            deployed_test = test[(seed, "init", 0)] if last == 0 else test[(seed, method, last)]
            line = " ".join(f"{r['diff']:+.4f}{'P' if r['passed'] else 'B'}" for r in chain)
            print(f"seed {seed} {method:6s}: {line} | deployed round {last}, "
                  f"test mAP {deployed_test:.4f}")

    chain_rows = [r for r in out_rows if r["kind"] == "chain"]
    control_rows = [r for r in out_rows if r["kind"] == "control"]
    passed = sum(r["decision"] == "pass" for r in chain_rows)
    print(f"chain: passed {passed} of {len(chain_rows)}")
    print("blocked diffs: " + " ".join(
        f"{r['diff']:+.4f}" for r in chain_rows if r["decision"] == "fail"))
    swapped = sum(r["decision"] == "pass" for r in control_rows)
    print(f"control: passed {swapped} of {len(control_rows)}, "
          f"max diff {max(r['diff'] for r in control_rows):+.4f}")
    print("delta sweep (factor: chain / control passes)")
    for factor in HITL_DELTA_SWEEP_FACTORS:
        c, s = count_passes(table, factor * delta)
        print(f"  {factor:g}: {c} / {s}")

    out_path = os.path.join(HITL_SIM_DIR, f"gate_results_{args.split}.csv")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(out_rows)
    print("saved: " + os.path.basename(out_path))


if __name__ == "__main__":
    main()