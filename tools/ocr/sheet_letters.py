"""Вся страница -> контактный лист готовых глифов с номерами.

python tools/ocr/sheet_letters.py photo.jpg out_dir [--y0 Y0 --y1 Y1] [--zoom 9]

Кладёт out_dir/sheet.png (кроп буквы + отрисованный глиф под номером) и
out_dir/letters.json со списком {i, box, cover, points}. По номеру буква
выгружается в JSON командой export_glyphs.py.
"""
import argparse, json, os, sys
import cv2, numpy as np
sys.path.insert(0, 'tools/ocr')
from pipeline import Page
from letters import letters_in_word
from trace_letter import vector_letter
from preview import draw_glyph


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('photo'); ap.add_argument('out')
    ap.add_argument('--y0', type=int, default=0); ap.add_argument('--y1', type=int, default=10 ** 5)
    ap.add_argument('--min-w', type=int, default=6); ap.add_argument('--max-w', type=int, default=60)
    ap.add_argument('--cols', type=int, default=10)
    ap.add_argument('--min-cover', type=float, default=0.9)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    pg = Page(a.photo)
    items = []
    for bi, (by0, by1) in enumerate(pg.bands):
        if by1 < a.y0 or by0 > a.y1:
            continue
        for w in letters_in_word(pg.mask, 40, 680, by0, by1, anchor_pad=0):
            bw = w['x1'] - w['x0']
            if not (a.min_w <= bw <= a.max_w):
                continue
            c = pg.rect[w['y0']:w['y1'], w['x0']:w['x1']]
            if c.size == 0 or min(c.shape[:2]) < 8:
                continue
            p, info = vector_letter(c)
            if p is None:
                continue
            items.append(dict(line=bi, box=[w['x0'], w['x1'], w['y0'], w['y1']],
                              w=bw, h=w['y1'] - w['y0'],
                              cover=info.get('cover'), points=len(p)))
            items[-1]['_pts'] = p
            items[-1]['_crop'] = c

    good = [it for it in items if (it['cover'] or 0) >= a.min_cover]
    json.dump([{k: v for k, v in it.items() if not k.startswith('_')} for it in items],
              open(os.path.join(a.out, 'letters.json'), 'w'), ensure_ascii=False, indent=1)

    cell = 200
    rows = (len(good) + a.cols - 1) // a.cols
    sheet = np.full((rows * (cell + 34), a.cols * cell, 3), 252, np.uint8)
    for i, it in enumerate(good):
        r, c = divmod(i, a.cols)
        y, x = r * (cell + 34), c * cell
        crop = it['_crop']; p = it['_pts']
        z = 12
        big = cv2.resize(crop, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
        q = (p * z).astype(np.int32)
        cv2.polylines(big, [q], False, (0, 0, 235), 1, cv2.LINE_AA)
        k = min((cell - 8) / big.shape[1], (cell - 8) / big.shape[0])
        th = cv2.resize(big, (max(1, int(big.shape[1] * k)), max(1, int(big.shape[0] * k))),
                        interpolation=cv2.INTER_AREA)
        oy, ox = y + (cell - th.shape[0]) // 2, x + (cell - th.shape[1]) // 2
        sheet[oy:oy + th.shape[0], ox:ox + th.shape[1]] = th
        cv2.putText(sheet, f"{i} L{it['line']}", (x + 2, y + cell + 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (20, 20, 20), 1)
        cv2.putText(sheet, ",".join(map(str, it['box'])), (x + 2, y + cell + 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.34, (90, 90, 90), 1)
    cv2.imwrite(os.path.join(a.out, 'sheet.png'), sheet)
    print(json.dumps({'letters': len(items), 'good': len(good),
                      'sheet': os.path.join(a.out, 'sheet.png')}))


if __name__ == '__main__':
    main()
