"""Регион страницы -> нумерованные буквы (нарезка автоматическая).

python tools/ocr/region_letters.py фото.jpg x0 x1 y0 y1 out.png [zoom]

Печатает строки JSON с номерами и боксами: по номеру буква сразу выгружается
командой export_glyphs.py (box берётся из вывода).
"""
import json, os, sys
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline import Page
from letters import letters_in_word


def main():
    photo = sys.argv[1]
    x0, x1, y0, y1 = [int(v) for v in sys.argv[2:6]]
    out = sys.argv[6]
    zoom = float(sys.argv[7]) if len(sys.argv) > 7 else 8
    pg = Page(photo)
    letters = letters_in_word(pg.mask, x0, x1, y0, y1, anchor_pad=0)
    items = []
    for i, l in enumerate(letters):
        c = pg.rect[l['y0']:l['y1'], l['x0']:l['x1']]
        if c.size == 0:
            continue
        items.append((i, l, c))
        print(json.dumps({'i': i, 'box': [l['x0'], l['x1'], l['y0'], l['y1']],
                          'w': l['x1'] - l['x0'], 'h': l['y1'] - l['y0']}))
    # оверлей: регион крупно + номера над буквами
    crop = pg.rect[max(0, y0 - 6):y1 + 6, x0:x1]
    big = cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    for i, l, c in items:
        a = (l['x0'] - x0) * zoom
        b = (l['x1'] - x0) * zoom
        cv2.line(big, (int(a), 0), (int(a), big.shape[0]), (0, 0, 255), 1)
        cv2.line(big, (int(b), 0), (int(b), big.shape[0]), (0, 0, 128), 1)
        cv2.putText(big, str(i), (int(a) + 2, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 255), 2)
    cv2.imwrite(out, big)

if __name__ == "__main__":
    main()
