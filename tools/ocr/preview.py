"""Рендер глифа для глаза: слева фото-кроп, справа холст 600x600 с линиями."""
import cv2
import numpy as np

CANVAS = 600
SIZE = 360


def draw_glyph(g, size=SIZE):
    img = np.full((size, size, 3), 255, np.uint8)
    s = size / CANVAS
    # 3x3 сетка
    for i in range(1, 3):
        cv2.line(img, (0, int(i * size / 3)), (size, int(i * size / 3)), (205, 232, 240), 1)
        cv2.line(img, (int(i * size / 3), 0), (int(i * size / 3), size), (205, 232, 240), 1)
    # уровни
    for y in (g['metrics']['topLineY'], g['metrics']['baselineY']):
        cv2.line(img, (0, int(y * s)), (size, int(y * s)), (120, 160, 190), 1, cv2.LINE_AA)
    pts = np.array([[p['x'] * s, p['y'] * s] for p in g['path']], np.int32)
    cv2.polylines(img, [pts], False, (90, 40, 20), 2, cv2.LINE_AA)
    a = g['anchors']
    for kind, col in (('entry', (40, 140, 40)), ('exit', (30, 30, 210))):
        m = (int(a[kind]['main']['x'] * s), int(a[kind]['main']['y'] * s))
        h = (int(a[kind]['handle']['x'] * s), int(a[kind]['handle']['y'] * s))
        cv2.circle(img, m, 4, col, -1, cv2.LINE_AA)
        cv2.circle(img, h, 3, col, 1, cv2.LINE_AA)
        cv2.line(img, m, h, col, 1, cv2.LINE_AA)
    cv2.circle(img, (int(a['exit']['main']['x'] * s), int(a['exit']['main']['y'] * s)), 2, (0, 0, 0), -1)
    return img


def contact_sheet(items, cols=4, cell=SIZE):
    """items: [(title, left_bgr, glyph)] -> одна картинка для просмотра."""
    rows = (len(items) + cols - 1) // cols
    W, H = cols * cell, rows * (cell + 24)
    out = np.full((H, W, 3), 245, np.uint8)
    for i, (title, crop, g) in enumerate(items):
        r, c = divmod(i, cols)
        y0, x0 = r * (cell + 24), c * cell
        if crop is not None:
            ch, cw = crop.shape[:2]
            k = min(cell / cw, cell / ch, 1.0)
            thumb = cv2.resize(crop, (max(1, int(cw * k)), max(1, int(ch * k))),
                               interpolation=cv2.INTER_CUBIC)
            out[y0:y0 + thumb.shape[0], x0:x0 + thumb.shape[1]] = thumb
        if g is not None:
            gimg = draw_glyph(g, cell)
            out[y0:y0 + cell, x0 + cell // 2:x0 + cell // 2 + gimg.shape[1]] = \
                cv2.addWeighted(out[y0:y0 + cell, x0 + cell // 2:x0 + cell // 2 + gimg.shape[1]],
                                0.0, gimg, 1.0, 0)
        cv2.putText(out, title[:28], (x0 + 4, y0 + cell + 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (30, 30, 30), 1, cv2.LINE_AA)
    return out
