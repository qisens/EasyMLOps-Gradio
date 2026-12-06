"""Summarize Experiments A and B from the result CSVs (test-based delta).
The gate numbers reported in the paper use the validation split: see summarize_val_gate.py"""
import csv

from core.config import (HITL_DELTA_SWEEP_FACTORS, HITL_GATE_RESULTS_CSV,
                         HITL_RESULTS_CSV, HITL_ROUNDS, HITL_SEEDS)
from core.gate import delta_from_spread
from core.hitl_stats import mean_std, paired_diffs, simulate_chain, simulate_control

METHODS = ("random", "fx")


def load_a(path):
    """Map (seed, method, round) -> test mAP from the Experiment A CSV"""
    table = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            table[(int(r["seed"]), r["method"], int(r["round"]))] = float(r["test_map"])
    return table


def load_b(path):
    """Read the Experiment B result CSV as a list of dict rows"""
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def maps_of(table, seed, method):
    """Return (round 0 mAP, [round 1..R mAP]) of one seed and method"""
    return table[(seed, "init", 0)], [table[(seed, method, k)] for k in range(1, HITL_ROUNDS + 1)]


def table_a(table):
    seeds = list(HITL_SEEDS)
    print(f"Table A: test mask mAP50-95, mean +- sample std over seeds {seeds}")
    m0, s0 = mean_std([table[(s, "init", 0)] for s in seeds])
    print(f"round 0 (shared): {m0:.4f} +- {s0:.4f}")
    for k in range(1, HITL_ROUNDS + 1):
        parts = []
        for m in METHODS:
            mean, std = mean_std([table[(s, m, k)] for s in seeds])
            parts.append(f"{m} {mean:.4f} +- {std:.4f}")
        diffs = paired_diffs([table[(s, "fx", k)] for s in seeds],
                             [table[(s, "random", k)] for s in seeds])
        print(f"round {k}: " + " | ".join(parts) +
              " | fx-random per seed: " + " ".join(f"{d:+.4f}" for d in diffs) +
              f" (mean {mean_std(diffs)[0]:+.4f})")


def table_b(rows):
    print(f"Table B: {len(rows)} gate decisions")
    for kind in ("chain", "control"):
        sel = [r for r in rows if r["kind"] == kind]
        n_pass = sum(r["decision"] == "pass" for r in sel)
        matched = all(r["csv_match"] == "True" for r in sel)
        print(f"{kind}: pass {n_pass} / {len(sel)}, values match Experiment A CSV: {matched}")
    blocked = [r for r in rows if r["kind"] == "chain" and r["decision"] == "fail"]
    n_up = sum(float(r["diff"]) > 0 for r in blocked)
    print(f"chain blocked {len(blocked)}: improved but below delta {n_up}, "
          f"declined {len(blocked) - n_up}")


def check_replay(table, rows, delta):
    """The GPU-free replay must reproduce the gate decisions that were actually recorded"""
    ok = True
    for s in HITL_SEEDS:
        for m in METHODS:
            init, maps = maps_of(table, s, m)
            for kind, replay in (("chain", simulate_chain), ("control", simulate_control)):
                mine = sorted((r for r in rows
                               if (int(r["seed"]), r["method"], r["kind"]) == (s, m, kind)),
                              key=lambda r: int(r["round"]))
                got = [r["decision"] == "pass" for r in mine]
                ok = ok and got == replay(init, maps, delta)
    print(f"replay reproduces recorded decisions: {ok}")


def sweep(table, delta):
    entries = [(f"x{f:g} delta", f * delta) for f in HITL_DELTA_SWEEP_FACTORS]
    print("Delta sensitivity (replay from the Experiment A CSV)")
    for label, d in entries:
        chain_pass = control_pass = total = 0
        for s in HITL_SEEDS:
            for m in METHODS:
                init, maps = maps_of(table, s, m)
                chain_pass += sum(simulate_chain(init, maps, d))
                control_pass += sum(simulate_control(init, maps, d))
                total += len(maps)
        print(f"{label:>18} = {d:.4f}: chain pass {chain_pass}/{total}, "
              f"control pass {control_pass}/{total}")


def main():
    table = load_a(HITL_RESULTS_CSV)
    rows = load_b(HITL_GATE_RESULTS_CSV)
    delta = delta_from_spread([table[(s, "init", 0)] for s in HITL_SEEDS])
    print(f"delta = {delta:.6f} (round 0 test spread over seeds {list(HITL_SEEDS)})\n")
    table_a(table)
    print()
    table_b(rows)
    check_replay(table, rows, delta)
    print()
    sweep(table, delta)


if __name__ == "__main__":
    main()