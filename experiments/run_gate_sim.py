"""Experiment B: run the deployment gate over the Experiment A models

Chain:   candidate = round k, deployed = best promoted model so far (starts at round 0)
Control: swapped pair, candidate = round k-1, deployed = round k
"""
import argparse
import csv
import os
import sys

from core.config import (HITL_GATE_CHAIN_DIRNAME, HITL_GATE_CONTROL_DIRNAME,
                         HITL_GATE_RESULTS_CSV, HITL_RESULTS_CSV, HITL_ROUNDS, HITL_SEEDS)
from core.gate import delta_from_spread, run_gate, write_deployed
from core.hitl_sim import round_paths

# 결과 CSV 열 정렬
METHODS = ("random", "fx")
MATCH_TOL = 1e-12   # evaluation is deterministic, so values must match the Experiment A CSV
RESULT_FIELDS = ["seed", "method", "round", "kind", "map_old", "map_new",
                 "diff", "delta", "decision", "csv_match"]


# 모델, 키, CSV 읽기
def key(seed, method, k):
    """Row key in the Experiment A CSV: round 0 is the shared init model"""
    return (seed, "init", 0) if k == 0 else (seed, method, k)


def model_of(seed, method, k):
    """Return best.pt of one round, or exit if it is missing"""
    _, m, kk = key(seed, method, k)
    path = os.path.join(round_paths(seed, m, kk)["run_dir"], "weights", "best.pt")
    if not os.path.isfile(path):
        sys.exit(f"missing model: seed {seed} {m} round_{kk}")
    return path


def load_test_map(path):
    """Map (seed, method, round) -> test mAP from the Experiment A result CSV"""
    table = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            table[(int(r["seed"]), r["method"], int(r["round"]))] = float(r["test_map"])
    return table


def gate_dir_of(seed, method, dirname):
    """State folder of one chain, next to its round folders"""
    return os.path.join(os.path.dirname(round_paths(seed, method, 1)["run_dir"]), dirname)


# 판정 한 건과 결과 행 검사
def same(a, b):
    return abs(a - b) < MATCH_TOL


def make_row(seed, method, k, kind, res, key_old, key_new, table):
    """Build one result row and check both mAP values against the Experiment A CSV"""
    match = same(res["map_old"], table[key_old]) and same(res["map_new"], table[key_new])
    return {"seed": seed, "method": method, "round": k, "kind": kind,
            "map_old": res["map_old"], "map_new": res["map_new"],
            "diff": res["map_new"] - res["map_old"], "delta": res["delta"],
            "decision": "pass" if res["passed"] else "fail", "csv_match": match}


def append_rows(rows, path=HITL_GATE_RESULTS_CSV):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    is_new = not os.path.isfile(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RESULT_FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)
        

def run_chain(seed, method, delta, table, gate_dir):
    """Candidate = round k, deployed = best promoted model so far (starts at round 0)"""
    write_deployed(model_of(seed, method, 0), gate_dir)
    deployed_k = 0
    rows = []
    for k in range(1, HITL_ROUNDS + 1):
        yaml_path = round_paths(seed, method, k)["yaml_path"]
        res = run_gate(model_of(seed, method, k), yaml_path, delta=delta, gate_dir=gate_dir)
        rows.append(make_row(seed, method, k, "chain", res,
                             key(seed, method, deployed_k), key(seed, method, k), table))
        if res["passed"]:
            deployed_k = k
    return rows


# 연쇄와 대조군, 연쇄 통과 시 배포 모델 변경
# 대조군은 배ㅍ초 모델을 round k로 재지정한 뒤 round k-1을 후보로 냄
def run_control(seed, method, delta, table, gate_dir):
    """Swapped pair: candidate = round k-1, deployed = round k"""
    rows = []
    for k in range(1, HITL_ROUNDS + 1):
        write_deployed(model_of(seed, method, k), gate_dir)
        yaml_path = round_paths(seed, method, k)["yaml_path"]
        res = run_gate(model_of(seed, method, k - 1), yaml_path, delta=delta, gate_dir=gate_dir)
        rows.append(make_row(seed, method, k, "control", res,
                             key(seed, method, k), key(seed, method, k - 1), table))
    return rows


# 점검
def parse_args():
    p = argparse.ArgumentParser(description="Experiment B: gate over Experiment A models")
    p.add_argument("--seeds", type=int, nargs="+", default=list(HITL_SEEDS))
    p.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS))
    p.add_argument("--dry-run", action="store_true", help="check files and print the plan only")
    return p.parse_args()


def preflight(jobs):
    """Check every model and yaml exists and that no gate state folder is reused"""
    for seed, method in jobs:
        for k in range(0, HITL_ROUNDS + 1):
            model_of(seed, method, k)
            if k and not os.path.isfile(round_paths(seed, method, k)["yaml_path"]):
                sys.exit(f"missing yaml: seed {seed} {method} round_{k}")
        for dirname in (HITL_GATE_CHAIN_DIRNAME, HITL_GATE_CONTROL_DIRNAME):
            if os.path.exists(gate_dir_of(seed, method, dirname)):
                sys.exit(f"gate folder already exists: seed {seed} {method} {dirname} "
                         "(not deleted automatically)")


def main():
    args = parse_args()
    table = load_test_map(HITL_RESULTS_CSV)
    delta = delta_from_spread([table[(s, "init", 0)] for s in HITL_SEEDS])
    print(f"delta = {delta:.6f} (round 0 test spread over seeds {list(HITL_SEEDS)})")

    jobs = [(s, m) for s in args.seeds for m in args.methods]
    preflight(jobs)
    n_eval = len(jobs) * HITL_ROUNDS * 2 * 2
    print(f"{len(jobs)} chains, {n_eval} evaluations (chain + control, old and new each time)")
    if args.dry_run:
        return

    for seed, method in jobs:
        chain = run_chain(seed, method, delta, table,
                          gate_dir_of(seed, method, HITL_GATE_CHAIN_DIRNAME))
        append_rows(chain)
        control = run_control(seed, method, delta, table,
                              gate_dir_of(seed, method, HITL_GATE_CONTROL_DIRNAME))
        append_rows(control)
        print(f"seed {seed} {method}: " +
              " ".join(r["decision"] for r in chain) + " | control: " +
              " ".join(r["decision"] for r in control))


if __name__ == "__main__":
    main()