"""Автоподбор тесного бокса буквы.

Слитное письмо: буквы соединены, и в кроп легко попадают куски соседних букв.
Лишние куски дают «хвосты» в траектории. Решение — перебрать поля вокруг
заданного бокса и взять вариант, где трасса коротка (нет хвостов), но скелет
покрыт полностью (буква не обрезана).
"""
from __future__ import annotations

import numpy as np

from trace_letter import vector_letter


def _len(p):
    return float(np.sum(np.hypot(*np.diff(p, axis=0).T))) if len(p) > 1 else 0.0


def best_tight_box(page, box, extra_pad=0, max_shrink=5, min_cover=0.9):
    """Вернуть (glyph, info, box) с самой чистой трассой в окрестности box."""
    x0, x1, y0, y1 = box
    best = None
    for s in range(0, max_shrink + 1):
        for s2 in range(0, max_shrink + 1):
            b = (x0 + s2, x1 - s, y0 + s2 // 2, y1 - s2 // 2)
            if b[1] - b[0] < 8 or b[3] - b[2] < 8:
                continue
            g, info = page.glyph('а', b, pad=extra_pad)
            if g is None or info.get('cover', 0) < min_cover:
                continue
            pts = np.array([[p['x'], p['y']] for p in g['path']])
            h = float(np.ptp(pts[:, 1])) or 1.0
            wd = float(np.ptp(pts[:, 0]))
            # «чистота»: штрих не длиннее ~5 высот и не шире ~2.2 высот
            score = info['cover'] - 0.25 * max(0.0, (_len(pts) / h) - 4.2) \
                - 0.25 * max(0.0, (wd / h) - 2.0)
            if best is None or score > best[0]:
                best = (score, g, info, b)
    if best is None:
        return None, {'ok': False, 'reason': 'нет годной трассы'}, box
    return best[1], {**best[2], 'tight_box': list(best[3]), 'score': round(best[0], 3)}, best[3]
