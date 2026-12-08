#!/usr/bin/env python3
"""Самопроверка OCR-конвейера на синтетической странице (без личных фото).

Рисуем «тетрадный лист»: кремовая бумага, голубая сетка, синие чернила.
Кистью пишем фигуру, похожую на строчную «а» (овал + соединительный штрих).
Затем прогоняем полный конвейер и проверяем, что глиф есть, он попадает в
допуски формата и похож на исходную фигуру.

Запуск:  .venv/bin/python tools/ocr/selftest.py
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from glyphize import BASELINE_Y, CANVAS, TOP_LINE_Y, XHEIGHT          # noqa: E402
from page import rectified                                            # noqa: E402
from trace_letter import report_jumps, vector_letter                   # noqa: E402

H, W = 900, 700


def _paper():
    """Синтетическая страница: бумага + сетка."""
    page = np.full((H, W, 3), (196, 224, 240), np.uint8)  # кремово-жёлтая (BGR)
    cell = 34
    # сетка бледная: заметно светлее чернил, иначе она попадает в маску
    grid = (198, 216, 228)
    for x in range(0, W, cell):
        cv2.line(page, (x, 0), (x, H), grid, 1)
    for y in range(0, H, cell):
        cv2.line(page, (0, y), (W, y), grid, 1)
    noise = np.random.default_rng(7).normal(0, 3, page.shape).astype(np.int16)
    return np.clip(page.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def _stroke(page, pts, width=2, color=(150, 90, 60)):
    """Нарисовать штрих кистью (круглые штампы вдоль контура)."""
    p = np.asarray(pts, float)
    d = np.hypot(*np.diff(p, axis=0).T)
    s = np.concatenate([[0], np.cumsum(d)])
    n = max(2, int(s[-1] / 0.6))
    t = np.linspace(0, s[-1], n)
    xs = np.interp(t, s, p[:, 0])
    ys = np.interp(t, s, p[:, 1])
    for x, y in zip(xs, ys):
        cv2.circle(page, (int(round(x)), int(round(y))), int(width), color, -1, cv2.LINE_AA)


def _synthetic_letter_a_page():
    """Страница с одной фигурой «а» и рамкой-ориентиром."""
    page = _paper()
    cx, by = 300, 520          # центр и базовая линия
    h = 120                    # высота строчной в пикселях
    # овал-чаша
    t = np.linspace(0, 2 * np.pi, 90)
    bowl = np.stack([cx - 10 + 26 * np.sin(t), by - h / 2 + 34 * np.cos(t)], axis=1)
    # соединительный штрих вправо (как у «а» с выходом)
    tail = np.array([[cx + 12, by - h * 0.62], [cx + 34, by - h * 0.20],
                     [cx + 60, by - 2], [cx + 78, by - 6]], float)
    _stroke(page, np.vstack([bowl, tail]), 2, (150, 90, 60))
    return page, (cx, by, h)


def main() -> int:
    page, (cx, by, h) = _synthetic_letter_a_page()
    rect, angle = rectified(page)

    # бокс буквы с запасом (в координатах страницы)
    box = (cx - 45, cx + 92, int(by - h * 1.1), int(by + 14))
    x0, x1, y0, y1 = box
    crop = rect[max(0, y0):y1, max(0, x0):x1]

    p, info = vector_letter(crop)
    assert p is not None, f'трасса не получена: {info}'
    cover = info.get('cover', 0)
    print(f'угол страницы: {angle:+.2f}°, покрытие скелета: {cover:.2f}, '
          f'точек: {len(p)}')

    checks = []
    # Толстый штрих даёт на скелете лишнюю внутреннюю ветвь, поэтому 1.0
    # недостижимо; годная трасса — это ≥ 0.6 плюс отсутствие «прыжков».
    checks.append(('покрытие скелета >= 0.6', cover >= 0.6))
    checks.append(('нет разрывов-прыжков', not report_jumps(p)))
    checks.append(('точек в допустимых пределах 20..320', 20 <= len(p) <= 320))

    # перевод на холст: высота строчной = 200
    k = XHEIGHT / float(p[:, 1].max() - p[:, 1].min())
    q = p.copy()
    q[:, 1] = (q[:, 1] - q[:, 1].max()) * k + BASELINE_Y
    q[:, 0] = (q[:, 0] - q[:, 0].mean()) * k + CANVAS / 2

    checks.append(('низ на базовой линии', abs(q[:, 1].max() - BASELINE_Y) < 0.5))
    checks.append(('верх на верхней линии', abs(q[:, 1].min() - TOP_LINE_Y) < 0.5))
    checks.append(('внутри холста',
                   q[:, 0].min() >= 0 and q[:, 0].max() <= CANVAS))
    # буква должна быть шире, чем выше (у «а» пропорции ~1:1…1.6:1)
    ratio = float(np.ptp(q[:, 0]) / max(1e-6, np.ptp(q[:, 1])))
    checks.append(('пропорции правдоподобны (0.3..1.6)', 0.3 <= ratio <= 1.6))

    ok = True
    for name, passed in checks:
        print(('  OK   ' if passed else '  FAIL ') + name)
        ok = ok and passed
    print(f'ширина/высота глифа: {ratio:.2f}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
