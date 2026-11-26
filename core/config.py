# core/config.py
import os
import sys

# =============================
# Project root (repo root)
# =============================
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.environ.get("PROJECT_ROOT", os.path.join(_REPO_ROOT, "test_yolo_project"))

# =============================
# Workspace / Examples (repo-relative)
# =============================
WORKSPACE_ROOT = os.path.join(PROJECT_ROOT, "workspace")
EXAMPLES_ROOT = os.path.join(PROJECT_ROOT, "examples")

# FileExplorer root (optional)
# - default: repo root
# - can override by env var (useful on server)
EXPLORER_ROOT = os.environ.get("EXPLORER_ROOT", PROJECT_ROOT)


#tab2
UPLOAD_NEWDATASET_ROOT = os.path.join(PROJECT_ROOT, "tab2_datasets")

# tab3
UPLOAD_TRAINING_INFO_DIR = os.path.join(PROJECT_ROOT, "tab3_training_info")
#YOLO CLI executable.
# - set env YOLO_CLI to the full path of 'yolo in your venv/conda env
# - or activate that env before launching (then 'yolo' is found on PATH)
YOLO_CLI = os.environ.get("YOLO_CLI", os.path.join(os.path.dirname(sys.executable), "yolo"))
RUNS_DIR = os.path.join(PROJECT_ROOT, "runs")
METRIC_COLUMNS = [
    "metrics/mAP50-95(B)", "metrics/mAP50(B)",
    "metrics/precision(B)", "metrics/recall(B)",
    "metrics/mAP50-95(M)", "metrics/mAP50(M)",
    "metrics/precision(M)", "metrics/recall(M)",
]
LOSS_COLUMNS = [
    "train/box_loss", "train/seg_loss", "train/cls_loss", "train/dfl_loss",
    "val/box_loss", "val/seg_loss", "val/cls_loss", "val/dfl_loss",
]

# tab6
INF_RESULTS_ROOT = os.environ.get(
    "INF_RESULTS_ROOT",
    os.path.join(PROJECT_ROOT, "tab6_inf_results"),
)
LABELING_DEST_ROOT = os.path.join(PROJECT_ROOT, "tab6_datasets_for_labeling")

# =============================
#  Curation thresholds (F(x) selection)
# - single source of truth: change here only
# =============================
THETA_CONF = 0.50   # day-level mean confidence threshold (UI default)
THETA_LOW  = 0.30    # F(x)=1 if max conf of an image < THETA_LOW
THETA_MIN  = 0.25    # F(x)=1 if no detection has conf >= THETA_MIN

# failure_list.csv output dir (contains company file names -> keep out of git)
FAILURE_LIST_DIR = os.environ.get(
    "FAILURE_LIST_DIR",
    os.path.join(PROJECT_ROOT, "tab6_failure_lists"),
)

# label_repot.csv output dir (contains company file names -> keep out of git)
LABEL_REPORT_DIR = os.environ.get(
    "LABEL_REPORT_DIR",
    os.path.join(PROJECT_ROOT, "tab2_label_reports"),
)

# label check: coordinate tolerance outside [0, 1]
# Matches the bound used by the installed Ultralytics label verification (0.01).
LABEL_COORD_TOL = float(os.environ.get("LABEL_COORD_TOL", 0.01))


# gate (tab5): deployment gate between a new model and the deployed model
# from seed-to-seed spread of the initial model and evaluation-procedure variation.
# Gate margin: range of the round 0 test mask mAP50-95 over seeds 0-2 (experiment B)
GATE_DELTA  = float(os.environ.get("GATE_DELTA", 0.017261))
# Superseded draft margin, kept only as one row of the delta sensitivity table
GATE_DELTA_DRAFT = 0.015

GATE_DIR    = os.environ.get("GATE_DIR", os.path.join(PROJECT_ROOT, "tab5_gate"))
GATE_DEVICE = os.environ.get("GATE_DEVICE", "0")

# ---- Training command defaults (core/yolo_train.py) ----
DEFAULT_TRAIN_MODEL = os.environ.get("DEFAULT_TRAIN_MODEL", "yolov8n-seg.pt")
TRAIN_SAVE_PERIOD = int(os.environ.get("TRAIN_SAVE_PERIOD", "10"))
TRAIN_RUN_NAME = os.environ.get("TRAIN_RUN_NAME", "demo_exp")


# ---- HITL simulation experiment (core/hitl_sim.py, experiments/) ----
HITL_SIM_DIR = os.environ.get("HITL_SIM_DIR", os.path.join(RUNS_DIR, "hitl_sim"))

# ---- Public experiment dataset (Carparts-seg), location given by environment ----
CARPARTS_ROOT = os.environ.get("CARPARTS_ROOT", "")

# ---- HITL simulation experiment settings ----
HITL_N_INIT = int(os.environ.get("HITL_N_INIT", "300"))   # labeled images at round 0
HITL_N_ADD = int(os.environ.get("HITL_N_ADD", "200"))     # images added per round
HITL_ROUNDS = int(os.environ.get("HITL_ROUNDS", "3"))     # rounds after round 0
HITL_SEEDS = tuple(int(s) for s in os.environ.get("HITL_SEEDS", "0,1,2").split(","))

# ---- Prediction settings for the HITL simulation (inference tab defaults) ----
HITL_PRED_IMGSZ = int(os.environ.get("HITL_PRED_IMGSZ", "640"))
HITL_PRED_IOU = float(os.environ.get("HITL_PRED_IOU", "0.5"))
HITL_PRED_CONF = float(os.environ.get("HITL_PRED_CONF", str(THETA_MIN)))
HITL_PRED_BATCH = int(os.environ.get("HITL_PRED_BATCH", "16"))

# ---- Training settings for the HITL simulation ----
HITL_TRAIN_MODEL = os.environ.get("HITL_TRAIN_MODEL", "yolo11n-seg.pt")
HITL_EPOCHS = int(os.environ.get("HITL_EPOCHS", "100"))  # fixed budget, chosen by the round 0 pilot (50 vs 100)
HITL_TRAIN_IMGSZ = int(os.environ.get("HITL_TRAIN_IMGSZ", "640"))
HITL_TRAIN_BATCH = int(os.environ.get("HITL_TRAIN_BATCH", "16"))
HITL_TRAIN_LR0 = float(os.environ.get("HITL_TRAIN_LR0", "0.001"))
HITL_DEVICE = os.environ.get("HITL_DEVICE", "0")
HITL_RESULTS_CSV = os.environ.get("HITL_RESULTS_CSV", os.path.join(HITL_SIM_DIR, "hitl_results.csv"))

# Experiment B (gate): per-chain state folders and the result CSV
HITL_GATE_CHAIN_DIRNAME = "gate_chain"      # candidate = round k, deployed = round k-1
HITL_GATE_CONTROL_DIRNAME = "gate_control"  # swapped pair: candidate = round k-1, deployed = round k
HITL_GATE_RESULTS_CSV = os.environ.get(
    "HITL_GATE_RESULTS_CSV", os.path.join(HITL_SIM_DIR, "gate_results.csv"))

# Delta sensitivity sweep, as multiples of the round 0 spread (experiment B)
HITL_DELTA_SWEEP_FACTORS = (0.0, 0.5, 1.0, 1.5, 2.0)