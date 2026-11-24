"""Pure summary functions for the HITL simulation results (no file or GPU access)"""
import statistics

from core.gate import gate_decision


def mean_std(values):
    """Return (mean, sample standard deviation); the std is 0.0 for a single value"""
    values = [float(v) for v in values]
    if not values:
        raise ValueError("no values")
    std = statistics.stdev(values) if len(values) > 1 else 0.0
    return statistics.mean(values), std


def paired_diffs(a, b):
    """Element-wise a - b for two lists in the same seed order"""
    if len(a) != len(b):
        raise ValueError("lists must have the same length")
    return [x - y for x, y in zip(a, b)]


def simulate_chain(map_init, map_rounds, delta):
    """Replay the chain without a GPU: candidate = round k, deployed = best promoted so far

    map_init: mAP of the round 0 model, map_rounds: mAP of round 1..R in order
    Returns one bool per round (True = pass)
    """
    deployed = map_init
    decisions = []
    for m in map_rounds:
        ok = bool(gate_decision(m, deployed, delta))
        decisions.append(ok)
        if ok:
            deployed = m
    return decisions


def simulate_control(map_init, map_rounds, delta):
    """Replay the swapped pairs: candidate = round k-1, deployed = round k

    Every pair is independent, nothing is promoted
    """
    maps = [map_init] + list(map_rounds)
    return [bool(gate_decision(maps[k - 1], maps[k], delta)) for k in range(1, len(maps))]