"""Поиск кандидатов в «а» по всем страницам: одна петля + размер строчной.

python tools/ocr/find_a.py "фото1,фото2" out_dir

Кладёт out_dir/a_sheet.png (нумерованные кандидаты с координатами) и
out_dir/a_candidates.json; по ним export_glyphs.py делает готовые глифы.
"""
import json, os, sys
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from page import rectified
from trace_letter import vector_letter, detail_map
from ink import ink_detail
from lines import text_bands, word_boxes
from letters import letters_in_word


def holes(mask):
    """Число замкнутых петель (дыр) в маске буквы."""
    inv = (mask == 0).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inv, 4)
    cnt = 0
    H, W = mask.shape
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if x == 0 or y == 0 or x + w >= W or y + h >= H:
            continue
        if a >= 6:
            cnt += 1
    return cnt

def main():
    photos = sys.argv[1].split(',')
    outdir = sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    cands = []
    for photo in photos:
        rect, ang = rectified(cv2.imread(photo))
        d = ink_detail(rect); m = (d > 10).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        bands = text_bands(m)
        hs = [b[1] - b[0] for b in bands if 10 <= b[1] - b[0] <= 40]
        if not hs:
            continue
        xh = float(np.median(hs))
        for bi, band in enumerate(bands):
            for w in word_boxes(m, band):
                for l in letters_in_word(m, w['x0'], w['x1'], w['y0'], w['y1']):
                    bw, bh = l['x1'] - l['x0'], l['y1'] - l['y0']
                    if not (0.8 * xh <= bh <= 1.3 * xh):
                        continue
                    if not (0.55 <= bw / max(bh, 1) <= 1.15):
                        continue
                    c = rect[l['y0'] - 3:l['y1'] + 3, l['x0'] - 3:l['x1'] + 3]
                    if c.size == 0 or min(c.shape[:2]) < 8:
                        continue
                    dm = detail_map(c)
                    mm = (dm > max(8.0, float(np.percentile(dm, 60)) + 6)).astype(np.uint8)
                    mm = cv2.morphologyEx(mm, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
                    hn = holes(mm)
                    if hn != 1:
                        continue
                    p, info = vector_letter(c)
                    if p is None or info.get('cover', 0) < 0.9:
                        continue
                    path_h = float(p[:, 1].max() - p[:, 1].min())
                    if not (0.7 * bh <= path_h <= 1.15 * bh):
                        continue
                    cands.append(dict(photo=os.path.basename(photo), line=bi,
                                      box=[l['x0'], l['x1'], l['y0'], l['y1']],
                                      w=bw, h=bh, xh=round(xh, 1), holes=hn,
                                      cover=info.get('cover'), pts=len(p)))
    print('candidates', len(cands), flush=True)
    json.dump(cands, open(os.path.join(outdir, 'a_candidates.json'), 'w'),
              ensure_ascii=False, indent=1)
    cache = {}
    cell, cols = 190, 9
    sel = cands[:72]
    rows = (len(sel) + cols - 1) // cols
    img = np.full((rows * (cell + 30), cols * cell, 3), 252, np.uint8)
    for i, it in enumerate(sel):
        ph = it['photo']
        if ph not in cache:
            cache[ph] = rectified(cv2.imread(os.path.join('local/photos', ph)))[0]
        r = cache[ph]
        x0, x1, y0, y1 = it['box']
        c = r[y0 - 4:y1 + 4, x0 - 5:x1 + 5]
        p, _ = vector_letter(c)
        z = 10
        big = cv2.resize(c, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
        if p is not None:
            q = (p * z).astype(np.int32)
            cv2.polylines(big, [q], False, (0, 0, 235), 1, cv2.LINE_AA)
            cv2.circle(big, tuple(q[0]), 3, (0, 170, 0), -1)
            cv2.circle(big, tuple(q[-1]), 3, (220, 0, 0), -1)
        k = min((cell - 8) / big.shape[1], (cell - 8) / big.shape[0])
        th = cv2.resize(big, (max(1, int(big.shape[1] * k)), max(1, int(big.shape[0] * k))),
                        interpolation=cv2.INTER_AREA)
        rr, cc = divmod(i, cols)
        yy, xx = rr * (cell + 30), cc * cell
        oy, ox = yy + (cell - th.shape[0]) // 2, xx + (cell - th.shape[1]) // 2
        img[oy:oy + th.shape[0], ox:ox + th.shape[1]] = th
        cv2.putText(img, f"{i} {ph[6:8]}", (xx + 2, yy + cell + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (20, 20, 20), 1)
        cv2.putText(img, f"{x0},{x1},{y0},{y1}", (xx + 2, yy + cell + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.32, (80, 80, 80), 1)
    cv2.imwrite(os.path.join(outdir, 'a_sheet.png'), img)
    print('->', os.path.join(outdir, 'a_sheet.png'))

if __name__ == "__main__":
    main()
