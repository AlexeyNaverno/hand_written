"""Улучшенная нарезка слитного письма на буквы.

Профиль «высоты чернил» по столбцам сглаживается, затем берутся локальные
минимумы с достаточной заметностью (prominence). Разрез ставится только в
столбцах, где чернила низко у базовой линии — там проходит соединение букв,
а не тонкая часть самой буквы (верх «л», «м», петля «в»).
"""
import numpy as np


def smooth1d(a, k=5):
    if k <= 1 or len(a) < k:
        return a.astype(np.float32)
    ker = np.hanning(k + 2)[1:-1]
    ker = ker / ker.sum()
    pad = k // 2
    ap = np.pad(a.astype(np.float32), pad, mode='edge')
    return np.convolve(ap, ker, mode='valid')


def ink_extent(mask, y0, y1, x0, x1):
    sub = mask[y0:y1, x0:x1]
    cnt = sub.sum(axis=0).astype(np.float32)
    bot = np.full(sub.shape[1], np.nan)
    top = np.full(sub.shape[1], np.nan)
    for x in range(sub.shape[1]):
        ys = np.where(sub[:, x])[0]
        if len(ys):
            bot[x] = ys[-1]
            top[x] = ys[0]
    return cnt, top, bot


def local_minima(a, min_prom=1.5, min_dist=4):
    out = []
    n = len(a)
    for i in range(1, n - 1):
        if not (a[i] <= a[i - 1] and a[i] <= a[i + 1]):
            continue
        # заметность: насколько минимум ниже ближайших максимумов слева/справа
        l = i
        while l > 0 and a[l - 1] >= a[l]:
            l -= 1
        r = i
        while r < n - 1 and a[r + 1] >= a[r]:
            r += 1
        prom = min(a[l] - a[i], a[r] - a[i])
        if prom >= min_prom:
            if out and i - out[-1] < min_dist:
                if a[i] < a[out[-1]]:
                    out[-1] = i
            else:
                out.append(i)
    return out


def letters_in_word(mask, x0, x1, y0, y1, xheight=None, min_w=5, max_w=34,
                    neck_rel=0.75, anchor_pad=1):
    """Вернуть список прямоугольников букв внутри слова."""
    cnt, top, bot = ink_extent(mask, y0, y1, x0, x1)
    if cnt.max() <= 0:
        return []
    sm = smooth1d(cnt, 5)
    busy = sm[sm > 0]
    med = float(np.median(busy)) if len(busy) else 0.0
    # базовая линия слова: медиана низа чернил по «занятым» столбцам
    base = float(np.nanmedian(bot))
    # кандидаты в шейки: низко у базовой линии и не выше порога
    thr = max(1.5, neck_rel * med)
    ok = (sm > 0) & (sm <= thr) & (np.abs(bot - base) <= max(2.0, 0.35 * (xheight or 12)))
    idx = local_minima(np.where(ok, sm, 1e9), min_prom=0.0, min_dist=4)
    cuts = [i for i in idx if ok[i]]

    edges = [0] + cuts + [len(cnt)]
    segs = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a < min_w:
            continue
        # рекурсивно дробим слишком широкие сегменты по «полушеям»
        if b - a > max_w:
            sub_sm = sm[a:b]
            inner = local_minima(sub_sm, min_prom=0.5, min_dist=min_w)
            inner = [a + i for i in inner if min_w <= i <= (b - a) - min_w]
            if inner:
                edges2 = [a] + inner + [b]
                for c, d in zip(edges2[:-1], edges2[1:]):
                    if d - c >= min_w:
                        segs.append((c, d))
                continue
        segs.append((a, b))

    out = []
    for a, b in segs:
        xs = np.where(cnt[a:b] > 0)[0]
        if len(xs) == 0:
            continue
        ax = x0 + a
        bx = x0 + b
        sub = mask[y0:y1, ax:bx]
        rows = np.where(sub.any(axis=1))[0]
        if len(rows) == 0:
            continue
        out.append(dict(x0=int(ax - anchor_pad), x1=int(bx + anchor_pad),
                        y0=int(y0 + rows[0] - anchor_pad),
                        y1=int(y0 + rows[-1] + 1 + anchor_pad),
                        baseline=base + y0))
    return out
