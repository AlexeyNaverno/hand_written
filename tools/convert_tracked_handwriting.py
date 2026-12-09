#!/usr/bin/env python3
"""Convert russian_handwritings_tracked samples to hand_written glyph JSON.

The source files are CSV rows of x,y pairs captured in a 640x480 Pyglet
window (origin at bottom-left). The hand_written app uses a 600x600 canvas
(origin at top-left), topLineY=200 and baselineY=400. The source guide lines
at y=250 and y=200 are mapped to those two metrics respectively.

No third-party Python packages are required.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path
from typing import Iterable

CANVAS_W = 600
CANVAS_H = 600
TOP_LINE_Y = 200
BASELINE_Y = 400
MAX_PATH_POINTS = 250
MIN_RAW_POINTS = 6
ANCHOR_OFFSET = CANVAS_W * 0.04

# Source scanner.py draws the lowercase writing band at these Y coordinates.
SOURCE_BASELINE_Y = 200
SOURCE_TOPLINE_Y = 250
SOURCE_X_MIN = 80
SOURCE_X_MAX = 560
MAX_GLYPH_WIDTH = CANVAS_W * 0.8

CYRILLIC = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")
SUPPORTED_CHARS = CYRILLIC | {c.upper() for c in CYRILLIC} | set("0123456789")

PUNCT_NAMES = {
    ".": "точка", ",": "запятая", ":": "двоеточие", ";": "точка_с_запятой",
    "!": "восклицательный", "?": "вопросительный", "-": "тире", "—": "длинное_тире",
    "(": "левая_скобка", ")": "правая_скобка", "«": "левая_ёлочка", "»": "правая_ёлочка",
    '"': "кавычки", "'": "апостроф", "=": "равно", "+": "плюс", "×": "умножить",
    "*": "звёздочка", "/": "дробь", "<": "меньше", ">": "больше", "%": "процент", "№": "номер",
}


def round1(value: float) -> float:
    # Match JS Math.round(v * 10) / 10, including negative coordinates.
    return math.floor(value * 10 + 0.5) / 10


def smooth_points(points: list[dict[str, float]]) -> list[dict[str, float]]:
    """Same one-pass prev/current/next average used by the app on captured ink."""
    if len(points) < 3:
        return [dict(p) for p in points]
    out = []
    for i, point in enumerate(points):
        if i == 0 or i == len(points) - 1:
            out.append(dict(point))
        else:
            out.append({
                "x": (points[i - 1]["x"] + point["x"] + points[i + 1]["x"]) / 3,
                "y": (points[i - 1]["y"] + point["y"] + points[i + 1]["y"]) / 3,
            })
    return out


def resample(points: list[dict[str, float]], maximum: int) -> list[dict[str, float]]:
    if len(points) <= maximum:
        return points
    return [points[math.floor(i * (len(points) - 1) / (maximum - 1) + 0.5)] for i in range(maximum)]


def file_stem(char: str, variant: int) -> str:
    """Mirror src/core/charset.ts fileStem for the dataset's Cyrillic/digits."""
    if char.isdigit():
        return f"digit_{char}_{variant}"
    if char in PUNCT_NAMES:
        return f"{PUNCT_NAMES[char]}_{variant}"
    if char in {c.upper() for c in CYRILLIC}:
        return f"загл_{char.lower()}_{variant}"
    return f"{char}_{variant}"


def read_source_points(path: Path) -> list[tuple[float, float]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    if not rows:
        return []
    values = [value.strip() for row in rows for value in row if value.strip()]
    if len(values) % 2:
        raise ValueError(f"odd number of coordinate values ({len(values)})")
    numbers = [float(value) for value in values]
    if not all(math.isfinite(v) for v in numbers):
        raise ValueError("non-finite coordinate")
    return list(zip(numbers[0::2], numbers[1::2]))


def transform_points(raw: Iterable[tuple[float, float]]) -> list[dict[str, float]]:
    points = list(raw)
    if not points:
        return []
    scale_y = (BASELINE_Y - TOP_LINE_Y) / (SOURCE_TOPLINE_Y - SOURCE_BASELINE_Y)
    min_x = min(x for x, _ in points)
    max_x = max(x for x, _ in points)
    source_center_x = (min_x + max_x) / 2
    source_width = max_x - min_x
    # The source writers did not all draw at the same screen X. Center each
    # glyph independently, and shrink only exceptionally wide tracks to fit
    # within the central 80% of the destination canvas.
    scale_x = min(scale_y, MAX_GLYPH_WIDTH / source_width) if source_width > 0 else scale_y
    transformed = [
        {
            "x": CANVAS_W / 2 + (x - source_center_x) * scale_x,
            # Pyglet Y increases upward; canvas Y increases downward.
            "y": TOP_LINE_Y + (SOURCE_TOPLINE_Y - y) * scale_y,
        }
        for x, y in points
    ]
    smoothed = resample(smooth_points(transformed), MAX_PATH_POINTS)
    # Smoothing/resampling can move one extremum slightly. Recenter the final
    # path so every imported bbox stays aligned to the cell center at x=300.
    center_after_processing = (min(p["x"] for p in smoothed) + max(p["x"] for p in smoothed)) / 2
    dx = CANVAS_W / 2 - center_after_processing
    return [
        {"x": round1(p["x"] + dx), "y": round1(p["y"])}
        for p in smoothed
    ]


def auto_anchors(path: list[dict[str, float]], char: str) -> dict | None:
    """Port of autoDetectAnchors() from src/core/glyph.ts."""
    if len(path) < 4:
        return None
    if char.lower() in CYRILLIC:
        entry_idx = min(math.floor(len(path) * 0.1), len(path) - 1)
        exit_idx = max(math.floor(len(path) * 0.9), 0)
        return {
            "entry": {"main": dict(path[0]), "handle": dict(path[entry_idx])},
            "exit": {"main": dict(path[-1]), "handle": dict(path[exit_idx])},
        }

    left = min(path, key=lambda point: point["x"])
    right = max(path, key=lambda point: point["x"])
    d = ANCHOR_OFFSET
    return {
        "entry": {
            "main": {"x": round1(max(0, left["x"] - d)), "y": left["y"]},
            "handle": {"x": round1(max(0, left["x"] - 2 * d)), "y": left["y"]},
        },
        "exit": {
            "main": {"x": round1(min(CANVAS_W, right["x"] + d)), "y": right["y"]},
            "handle": {"x": round1(min(CANVAS_W, right["x"] + 2 * d)), "y": right["y"]},
        },
    }


def parse_source_folder(name: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"w_(\d+)_(\d+)", name)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def convert(source: Path, output: Path) -> dict:
    report = {
        "source": "Skvayzer/russian_handwritings_tracked",
        "coordinate_transform": {
            "x": "center each glyph bbox at 300; scale up to 4, cap width at 480",
            "y": "200 + (250 - y) * 4",
            "source_guide_y": {"topLine": SOURCE_TOPLINE_Y, "baseline": SOURCE_BASELINE_Y},
            "source_x_limits_with_tolerance": [SOURCE_X_MIN, SOURCE_X_MAX],
            "target_metrics": {"topLineY": TOP_LINE_Y, "baselineY": BASELINE_Y,
                               "canvasWidth": CANVAS_W, "canvasHeight": CANVAS_H},
        },
        "filtered_out_of_box_points": [],
        "session_policy": "w_N_1..w_N_3 become variants _1.._3; w_N_4 is excluded",
        "excluded_source_folders": [],
        "writers": {},
        "skipped": [],
    }

    source_folders = []
    for folder in source.iterdir():
        parsed = parse_source_folder(folder.name)
        if not folder.is_dir() or not parsed or not 0 <= parsed[0] <= 12:
            continue
        if parsed[1] == 4:
            report["excluded_source_folders"].append(folder.name)
        elif 1 <= parsed[1] <= 3:
            source_folders.append((parsed[0], parsed[1], folder))
    source_folders.sort(key=lambda item: (item[0], item[1]))

    for writer_id, variant, folder in source_folders:
        writer_dir = output / f"w_{writer_id}"
        writer_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        for sample in sorted(folder.iterdir(), key=lambda p: p.name):
            if not sample.is_file() or sample.name.endswith((".png", "_times")):
                continue
            char = sample.name
            if len(char) != 1 or char not in SUPPORTED_CHARS:
                continue
            try:
                raw = read_source_points(sample)
                points = [(x, y) for x, y in raw if SOURCE_X_MIN <= x <= SOURCE_X_MAX]
                filtered_count = len(raw) - len(points)
                if filtered_count:
                    report["filtered_out_of_box_points"].append({
                        "file": f"{folder.name}/{sample.name}",
                        "count": filtered_count,
                        "reason": f"x outside [{SOURCE_X_MIN}, {SOURCE_X_MAX}] source-pixel window",
                    })
                if len(points) < MIN_RAW_POINTS:
                    report["skipped"].append({"file": f"{folder.name}/{sample.name}",
                                              "reason": f"only {len(points)} in-box points; app minimum is {MIN_RAW_POINTS}"})
                    continue
                path = transform_points(points)
                anchors = auto_anchors(path, char)
                if anchors is None:
                    report["skipped"].append({"file": f"{folder.name}/{sample.name}",
                                              "reason": "could not calculate anchors"})
                    continue
                glyph = {
                    "char": char,
                    "metrics": {"topLineY": TOP_LINE_Y, "baselineY": BASELINE_Y,
                                "canvasWidth": CANVAS_W, "canvasHeight": CANVAS_H},
                    "path": path,
                    "anchors": anchors,
                }
                destination = writer_dir / f"{file_stem(char, variant)}.json"
                destination.write_text(json.dumps(glyph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                written += 1
            except (OSError, ValueError, csv.Error) as exc:
                report["skipped"].append({"file": f"{folder.name}/{sample.name}", "reason": str(exc)})
        report["writers"].setdefault(f"w_{writer_id}", {})[str(variant)] = {
            "source_folder": folder.name,
            "json_files": written,
        }

    output.mkdir(parents=True, exist_ok=True)
    (output / "conversion_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    readme = """Russian Tracked Handwritings -> hand_written JSON

Source dataset: Skvayzer/russian_handwritings_tracked
Authors credited by the source: Dmitriy Yacenko and Konstantin Smirnov
Publication: https://doi.org/10.17632/3h6h5d7xg2.1
Source repository: https://github.com/Skvayzer/russian_handwritings_tracked

Structure
---------
w_N/ contains one JSON per character and available session variant.
For example, w_12/digit_2_2.json is the sample for character 2 from source
folder w_12_2. The trailing suffix _1, _2, or _3 is the variant number.

This run converts source folders w_0_1 through w_12_3 when present. A source
folder w_N_4 is excluded, per the requested _1.._3 range. Missing sessions
are not filled with samples from other writers. The dataset has 33 lowercase
and 33 uppercase Russian letters plus 10 digits per included session; it has
no punctuation samples.

Coordinate mapping
------------------
Source tracking uses Pyglet coordinates (origin bottom-left). Source y=250
(upper green guide) maps to app topLineY=200; source y=200 (lower green guide)
maps to app baselineY=400. Each glyph's X bounding box is independently centered
at x=300, rather than assuming every writer drew at the screen center. Horizontal
scale is normally 4 and is reduced for exceptionally wide samples to fit the
central 80% of the canvas. Source X points outside [80,560] (the writing guides
[100,540] plus a 20 px tolerance) are filtered; this removed 9 obvious trailing
points from w_9_1/Б. Y is inverted, paths are lightly smoothed with the app's
3-point rule, and coordinates are rounded to 0.1. Anchors follow the app's
current autoDetectAnchors rules. See conversion_report.json for exact counts.

Limitation: source files do not encode pen-up events; a sample is one point
sequence, so separately written strokes may be joined by an artificial
segment. The app can import the converted JSON from «Импорт / варианты».

The source repository includes LICENSE.md; it is copied here as
SOURCE_LICENSE.md. Keep this attribution and license with the converted data.
"""
    (output / "README.txt").write_text(readme, encoding="utf-8")
    source_license = source / "LICENSE.md"
    if source_license.is_file():
        (output / "SOURCE_LICENSE.md").write_bytes(source_license.read_bytes())
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="cloned dataset root")
    parser.add_argument("--output", type=Path, required=True, help="output root (writer folders are created here)")
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    if not source.is_dir():
        parser.error(f"source directory not found: {source}")
    report = convert(source, output)
    counts = [entry["json_files"] for writer in report["writers"].values() for entry in writer.values()]
    print(f"Wrote {sum(counts)} glyph JSON files for {len(report['writers'])} writers to {output}")
    print(f"Skipped samples: {len(report['skipped'])}")


if __name__ == "__main__":
    main()
