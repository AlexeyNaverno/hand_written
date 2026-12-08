"""Разведка по всем фото: наклон, строки, масштаб письма, толщина штриха."""
import glob, json, sys
import cv2, numpy as np
sys.path.insert(0, 'tools/ocr')
from page import estimate_angle, rotate, ink_detail
from lines import text_bands


def main():
    rows = []
    for p in sorted(glob.glob('local/photos/*.jpg')):
        im = cv2.imread(p)
        a = estimate_angle(im)
        r = rotate(im, a)
        d = ink_detail(r)
        m = (d > 10).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        bands = text_bands(m)
        hs = [b[1] - b[0] for b in bands if 9 <= b[1] - b[0] <= 30]
        ink = m.sum()
        # толщина штриха: 2*площадь/длина скелета (грубо)
        from skimage.morphology import skeletonize
        sk = skeletonize(m > 0)
        w = 2.0 * ink / max(1, sk.sum())
        rows.append(dict(photo=p.split('/')[-1][:8], angle=round(a, 2),
                         bands=len(bands), xheight=round(float(np.median(hs)), 1) if hs else 0,
                         stroke=round(float(w), 2), ink_px=int(ink)))
    rows.sort(key=lambda r: -r['xheight'])
    print(json.dumps(rows, ensure_ascii=False, indent=0))


if __name__ == '__main__':
    main()
