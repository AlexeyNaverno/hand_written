#!/usr/bin/env python3
"""Проверка одного прямоугольника: кроп крупно + наложенная трасса.

python tools/ocr/crop_tool.py фото.jpg x0 x1 y0 y1 out.png [zoom]

Печатает диагностику (покрытие скелета, точки) — по ней видно, попала ли в
кроп только нужная буква.
"""
import json
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from page import rectified                      # noqa: E402
from trace_letter import vector_letter          # noqa: E402


def main():
    if len(sys.argv) < 7:
        sys.exit(__doc__)
    photo = sys.argv[1]
    x0, x1, y0, y1 = (int(v) for v in sys.argv[2:6])
    out = sys.argv[6]
    zoom = float(sys.argv[7]) if len(sys.argv) > 7 else 8

    rect, ang = rectified(cv2.imread(photo))
    crop = rect[y0:y1, x0:x1]
    p, info = vector_letter(crop)
    print(json.dumps({'angle': round(ang, 2), 'box': [x0, x1, y0, y1], **info},
                     ensure_ascii=False))
    big = cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    if p is not None:
        q = (p * zoom).astype('int32')
        cv2.polylines(big, [q], False, (0, 0, 235), 1, cv2.LINE_AA)
        cv2.circle(big, tuple(q[0]), 3, (0, 170, 0), -1)
        cv2.circle(big, tuple(q[-1]), 3, (220, 0, 0), -1)
    cv2.imwrite(out, big)


if __name__ == '__main__':
    main()
