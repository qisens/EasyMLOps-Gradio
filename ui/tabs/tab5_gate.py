# ui/tabs/tab5_gate.py
"""Deployment gate panel: thin wiring over core.gate."""
import os
import gradio as gr

from core.config import GATE_DELTA, GATE_DIR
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


def _file_picker(title, start_dir, exts):
    """Folder-by-folder file picker. Returns the textbox that holds the chosen path."""
    gr.Markdown(f"#### {title}")
    cur0, dirs0, files0 = browse(start_dir, exts)
    cur = gr.Textbox(label="현재 경로", value=cur0)
    with gr.Row():
        btn_up = gr.Button("상위 폴더")
        btn_refresh = gr.Button("새로고침")
    dirs = gr.Dropdown(label="폴더", choices=dirs0, interactive=True)
    files = gr.Dropdown(label="파일", choices=files0, interactive=True)
    chosen = gr.Textbox(label="선택된 파일 경로", interactive=False)

    def _to_updates(result):
        path, d, f = result
        return path, gr.update(choices=d, value=None), gr.update(choices=f, value=None)

    outs = [cur, dirs, files]
    btn_refresh.click(lambda p: _to_updates(browse(p, exts)), [cur], outs)
    btn_up.click(lambda p: _to_updates(go_up(p, exts)), [cur], outs)
    dirs.change(lambda p, n: _to_updates(enter_folder(p, n, exts)), [cur, dirs], outs)
    files.change(pick_file, [cur, files], [chosen])
    return chosen


def build_gate_tab(default_model_dir, default_yaml_dir):
    """Build the deployment gate panel inside the current Gradio context."""
    gr.Markdown(
        "### 배포 게이트\n"
        "새 모델이 현재 배포 모델보다 기준(δ) 이상 좋아졌을 때만 배포 모델로 교체합니다."
    )
    with gr.Row():
        with gr.Column(scale=1):
            gr.Markdown("### 1단계: 배포 모델 지정")
            deployed_box = gr.Textbox(label="현재 배포 모델", value=deployed_text(), interactive=False)
            base_w = _file_picker("배포 모델 선택 (.pt)", default_model_dir, MODEL_EXTS)
            btn_assign = gr.Button("이 모델을 배포 모델로 지정")
            assign_msg = gr.Textbox(label="지정 결과", interactive=False)
        with gr.Column(scale=1):
            gr.Markdown("### 2단계: 새 모델 판정")
            new_w = _file_picker("새 모델 선택 (.pt)", default_model_dir, MODEL_EXTS)
            data_yaml = _file_picker("평가 데이터 yaml 선택", default_yaml_dir, YAML_EXTS)
            with gr.Row():
                split = gr.Radio(["test", "val"], value="test", label="평가 분할")
                delta = gr.Number(label="기준 δ", value=GATE_DELTA)
            btn_run = gr.Button("게이트 판정", variant="primary")
            result = gr.Textbox(label="판정 결과", lines=5, interactive=False)

    btn_assign.click(assign_baseline, [base_w], [assign_msg, deployed_box])
    btn_run.click(run_gate_panel, [new_w, data_yaml, split, delta], [result, deployed_box])