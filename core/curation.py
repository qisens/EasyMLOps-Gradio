"""
Image-level failure case selection F(x)

Judge each inference result txt (one per image) for the selected dates
and pick only the images where the model wasn't confident (F(X)=1)

F(X)=1 if either condition holds:
    -max conf < theta_low
    -no detection with conf >= theta_min (includes empty  or missing txt)

Pure functions only. No gradio import
"""
import os
from typing import Dict, List, Optional, Set
from unicodedata import name

import pandas as pd

from core.config import THETA_LOW, THETA_MIN
from core.file_browser import IMAGE_EXTS
from core.inf_conf import read_conf_from_polygon_txt

def image_failure_flag(
        txt_path: str,
        theta_low: float = THETA_LOW,
        theta_min: float = THETA_MIN,
) -> tuple[int, Optional[float], int, str]:
    """
    Judge F(x) for one image from its inference result txt

    Returns:
        flag:       1 if the image is a failure case, else 0
        max_conf:   highest conf in the txt (None if no detection)
        n_det:      number of detections in the txt
        reason:     triggered conditions joined by "|" (empty if flag == 0)
    """
    # Missing or unreadable txt is treated the same as an empty txt
    confs: List[float] = []
    if txt_path and os.path.isfile(txt_path):
        confs = read_conf_from_polygon_txt(txt_path)

    n_det = len(confs)
    max_conf = max(confs) if confs else None

    reasons = []
    # Condition 1: the best detection is still below theta_low
    if max_conf is not None and max_conf < theta_low:
        reasons.append("low_max_conf")
    # Condition 2: no detection reaches theta_min (also true for empty txt)
    if max_conf is None or max_conf < theta_min:
        reasons.append("no_det_above_min")

    return (1 if reasons else 0), max_conf, n_det, "|".join(reasons)


Failure_COLUMNS = ["filename", "date", "max_conf", "n_det", "reason"]

def _stem_map(folder: str, exts: tuple) -> Dict[str, str]:
    """Return {file stem: full path} for files in folder with an allowed extension"""
    result: Dict[str, str] = {}
    if not os.path.isdir(folder):
        return result
    for name in os.listdir(folder):
        stem, ext = os.path.splitext(name)
        if ext.lower() in exts:
            result[stem] = os.path.join(folder, name)
    return result

def list_failure_images(
        inf_root: str,
        dates: List[str],
        theta_low: float = THETA_LOW,
        theta_min: float = THETA_MIN,
        out_csv: Optional[str] = None,
) -> pd.DataFrame:
    """
    List F(x)=1 images for the selected dates

    Layout: inf_root/<date>/org_img/<stem>.<img ext>
            inf_root/<date>/txt/<stem>.txt
        An image and a txt are paired by file stem
        Result is sorted by max_conf ascending (images with no detection first)
        If out_csv is served, the result is also saved there (utf-8-sig)
    """
    rows=[]
    for date in dates:
        base = os.path.join(inf_root, date)
        img = _stem_map(os.path.join(base, "org_img"), IMAGE_EXTS)
        txts = _stem_map(os.path.join(base, "txt"), (".txt",))

        for stem, img_path in sorted(img.items()):
            # An image without a txt is judged as "no detection"
            flag, max_conf, n_det, reason = image_failure_flag(
                txts.get(stem, ""), theta_low, theta_min
            )
            if flag:
                rows.append({
                    "filename": os.path.basename(img_path),
                    "date": date,
                    "max_conf": max_conf,
                    "n_det": n_det,
                    "reason": reason,
                })

    df = pd.DataFrame(rows, columns=Failure_COLUMNS)
    df = df.sort_values(
        "max_conf", ascending=True, na_position="first", kind="stable"
    ).reset_index(drop=True)

    if out_csv:
        os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
        df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    return df

def failure_stems_by_date(df: pd.DataFrame) -> Dict[str, Set[str]]:
    """
    Convert the failure list into {date: {file stem, ...}}
    Used to filter which image and txt files to copy per date
    """
    result: Dict[str, Set[str]] = {}
    for date, filename in zip(df["date"], df["filename"]):
        result.setdefault(date, set()).add(os.path.splitext(filename)[0])
    return result