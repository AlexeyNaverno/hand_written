"""Контракт формата глифа приложения — один к одному с src/core/glyph.ts.

Модуль намеренно не содержит обработки: здесь только константы холста,
правила точек входа/выхода и сборка JSON. Геометрия и трассировка — в
pipeline.py / trace_letter.py.
"""
from __future__ import annotations

import re

import numpy as np

CANVAS = 600
TOP_LINE_Y = int(CANVAS / 3)        # 200 — верх центральной клетки
BASELINE_Y = int(CANVAS * 2 / 3)    # 400 — базовая линия
XHEIGHT = BASELINE_Y - TOP_LINE_Y   # 200 px — высота строчной на холсте
ANCHOR_OFFSET = CANVAS * 0.04       # 24 — вынос точек для латиницы


def is_cyrillic(ch: str) -> bool:
    return bool(re.match(r'[а-яё]', ch.lower()))


def _pt(p) -> dict:
    return {"x": round(float(p[0]), 1), "y": round(float(p[1]), 1)}


def anchors_cyrillic(path: np.ndarray) -> dict:
    """Кириллица: вход — начало штриха, выход — конец; handle на 10% и 90%.

    Как в autoDetectAnchors(): соединение продолжает сам штрих, поэтому
    касательные берутся по самому пути.
    """
    n = len(path)
    return {
        "entry": {"main": _pt(path[0]), "handle": _pt(path[min(int(n * 0.1), n - 1)])},
        "exit": {"main": _pt(path[-1]), "handle": _pt(path[max(int(n * 0.9), 0)])},
    }


def anchors_latin(path: np.ndarray) -> dict:
    """Латиница/цифры/знаки: точки вынесены за крайние точки штриха."""
    d = ANCHOR_OFFSET / XHEIGHT
    left = path[np.argmin(path[:, 0])]
    right = path[np.argmax(path[:, 0])]
    return {
        "entry": {"main": _pt((left[0] - d, left[1])),
                  "handle": _pt((left[0] - 2 * d, left[1]))},
        "exit": {"main": _pt((right[0] + d, right[1])),
                 "handle": _pt((right[0] + 2 * d, right[1]))},
    }


def glyph_json(char: str, pts: np.ndarray) -> dict:
    """Путь на холсте 600x600 -> готовый JSON глифа приложения."""
    path = [_pt(p) for p in pts]
    arr = np.asarray([[p["x"], p["y"]] for p in path], float)
    return {
        "char": char,
        "metrics": {"topLineY": TOP_LINE_Y, "baselineY": BASELINE_Y,
                    "canvasWidth": CANVAS, "canvasHeight": CANVAS},
        "path": path,
        "anchors": anchors_cyrillic(arr) if is_cyrillic(char) else anchors_latin(arr),
    }
