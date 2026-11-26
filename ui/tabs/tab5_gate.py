# ui/tabs/tab5_gate.py
"""Deployment gate panel: thin wiring over core.gate."""
import os

from core.config import GATE_DIR
from core.gate import read_deployed, write_deployed, run_gate
from core.file_browser import list_dir, join_path, parent_dir, filter_files, MODEL_EXTS

YAML_EXTS = (".yaml", ".yml")


def deployed_text(gate_dir=GATE_DIR):
    """Return the deployed weights path, or a notice if none is assigned."""
    path = read_deployed(gate_dir)
    return path if path else "(지정된 배포 모델이 없습니다)"


def assign_baseline(weights, gate_dir=GATE_DIR):
    """Assign the weights as the deployed model. Returns (message, deployed text)."""
    if not weights or not os.path.isfile(weights):
        return "배포 모델로 지정할 .pt 파일을 먼저 선택하세요.", deployed_text(gate_dir)
    write_deployed(weights, gate_dir)
    return "배포 모델로 지정했습니다.", deployed_text(gate_dir)


def run_gate_panel(new_weights, data_yaml, split, delta, gate_dir=GATE_DIR):
    """Run the gate on the chosen files. Returns (message, deployed text)."""
    if not new_weights or not data_yaml:
        return "새 모델(.pt)과 데이터 yaml을 먼저 선택하세요.", deployed_text(gate_dir)
    if read_deployed(gate_dir) is None:
        return "먼저 배포 모델을 지정하세요.", deployed_text(gate_dir)
    # An empty delta box falls back to the config default inside run_gate
    delta = None if delta in (None, "") else float(delta)
    try:
        res = run_gate(new_weights, data_yaml, split, delta=delta, gate_dir=gate_dir)
    except Exception as e:  # show the reason on screen instead of crashing the UI
        return f"판정 중 오류가 발생했습니다: {e}", deployed_text(gate_dir)
    verdict = ("통과: 새 모델이 배포 모델로 교체되었습니다" if res["passed"]
               else "차단: 기존 배포 모델을 유지합니다")
    diff = res["map_new"] - res["map_old"]
    msg = (f"{verdict}\n"
           f"기존 모델 mask mAP50-95: {res['map_old']:.4f}\n"
           f"새 모델 mask mAP50-95: {res['map_new']:.4f}\n"
           f"차이: {diff:+.4f} (기준 δ = {res['delta']:.4f})")
    return msg, deployed_text(gate_dir)


def browse(path, exts):
    """List one folder. Returns (path, folder names, file names filtered by exts)."""
    cur, dirs, files = list_dir(path)
    return cur, dirs, filter_files(files, exts)


def enter_folder(path, name, exts):
    """Go into the chosen sub folder; an empty name only refreshes the list."""
    return browse(join_path(path, name) if name else path, exts)


def go_up(path, exts):
    """Go to the parent folder."""
    return browse(parent_dir(path), exts)


def pick_file(path, name):
    """Return the full path of the chosen file, or empty text."""
    return os.path.join(path, name) if path and name else ""