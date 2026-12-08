"""Кроп буквы -> одна полилиния: маска, апскейл, скелет, диаметр, упрощение."""
from __future__ import annotations

import cv2
import numpy as np
from skimage.morphology import skeletonize

from ink import ink_score
from trace import (catmull_rom, despike, graph_diameter_path, pen_order,
                   prune_skeleton, rdp, resample, smooth)


def detail_map(bgr, k=25):
    """Карта синевы с подавленным фоном внутри кропа.

    Фон оценивается морфологическим открытием карты B-R большим ядром: штрих
    (2-4 px) полностью убирается, а бумага, её оттенок и освещение остаются.
    В отличие от размытия, эта оценка не зависит от размера кропа и не
    «съедает» саму букву.
    """
    s = ink_score(bgr)
    k = int(max(9, k | 1))
    bg = cv2.morphologyEx(s, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    return s - bg


def crop_mask(bgr, upscale=None, thr=None):
    """Маска чернил кропа, апскейленная; фон — по открытию карты синевы."""
    d = detail_map(bgr)
    if upscale is None:
        # штрих должен стать 8-12 px: для штриха ~2.5 px это x4…x5.
        # Мелкий кроп апскейлим сильнее, крупный — меньше, чтобы скелет не
        # «плыл» на толстых штрихах и не плодил ложные развилки.
        h, w = bgr.shape[:2]
        upscale = float(np.clip(120.0 / max(8, min(h, w)), 3.0, 8.0))
    if thr is None:
        # порог — по Оцу на нормализованной карте: он сам находит границу
        # «бумага / штрих» и не зависит от экспозиции конкретного снимка
        lo, hi = float(np.percentile(d, 2)), float(np.percentile(d, 99.5))
        span = max(1.0, hi - lo)
        dn = np.clip((d - lo) / span * 255, 0, 255).astype(np.uint8)
        t, _ = cv2.threshold(dn, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        thr = float(np.clip(lo + t / 255.0 * span, 6.0, 90.0))
    m = (d > thr).astype(np.uint8)
    # Обрезать «шейки» — места соединения с соседними буквами. Иначе на
    # трассу попадают куски соседних букв и получаются лишние хвосты.
    m = cut_necks(m)
    big = cv2.resize(m * 255, None, fx=upscale, fy=upscale,
                     interpolation=cv2.INTER_CUBIC)
    big = cv2.GaussianBlur(big, (0, 0), upscale * 0.35)
    big = (big > 110).astype(np.uint8)
    big = cross_clean(big, upscale)
    # Отбор компонент: главная — самая большая (сама буква). Остальные
    # оставляем только если они не липнут к верхней/нижней границе (это уже
    # хвосты соседних строк) и сопоставимы по размеру — иначе это обрывки
    # соседних букв из слитного письма.
    n, lab, st, _ = cv2.connectedComponentsWithStats(big, 8)
    if n <= 1:
        return big, m, thr
    H, W = big.shape
    areas = st[1:, cv2.CC_STAT_AREA]
    main = 1 + int(np.argmax(areas))
    my = st[main, cv2.CC_STAT_TOP]
    mh = st[main, cv2.CC_STAT_HEIGHT]
    keep = np.zeros(n, bool)
    keep[main] = True
    for i in range(1, n):
        if i == main:
            continue
        x, y, w, h, area = st[i]
        if area < 24 * upscale:
            continue
        if y <= 1 or y + h >= H - 1:
            continue
        if abs(y - my) > 0.5 * mh:
            continue
        keep[i] = True
    big = keep[lab].astype(np.uint8)
    return big, m, thr


def cut_necks(m, thr_rel=0.45, margin=0.35):
    """Срезать тонкие соединения по краям кропа.

    Смотрим на профиль «высоты чернил» по столбцам. У края кропа соединение с
    соседней буквой занимает мало пикселей по высоте; находим первый/последний
    столбец, где буква набирает полную высоту, и всё за ним обнуляем.
    """
    h, w = m.shape
    cnt = m.sum(axis=0).astype(np.float32)
    if cnt.max() < 3:
        return m
    peak = float(np.percentile(cnt, 90)) or 1.0
    lim = int(w * margin)
    left = 0
    for x in range(lim):
        if cnt[x] >= thr_rel * peak:
            left = x
            break
    right = w
    for x in range(w - 1, w - lim - 1, -1):
        if cnt[x] >= thr_rel * peak:
            right = x + 1
            break
    if right - left < 6:
        return m
    out = np.zeros_like(m)
    out[:, left:right] = m[:, left:right]
    return out


def auto_upscale(bgr):
    """Апскейл под ширину штриха: чем тоньше штрих, тем сильнее увеличиваем."""
    L = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    k = int(max(9, min(bgr.shape[:2]) * 0.45)) | 1
    paper = cv2.morphologyEx(L, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    ink = (paper - L) > 12
    if ink.sum() < 10:
        return 4.0
    # грубая оценка площади, приходящейся на единицу длины скелета
    from skimage.morphology import skeletonize as _sk
    sk = _sk(ink)
    width = float(ink.sum()) / max(1, int(sk.sum()))
    h, w = bgr.shape[:2]
    by_size = 120.0 / max(8, min(h, w))
    return float(np.clip(max(by_size, 14.0 / max(1.2, width)), 3.0, 10.0))


def cross_clean(big, upscale):
    """Убрать «двойные контуры» — следы линий сетки, пересекающих кроп.

    Тонкая линия сетки в маске превращается в длинную полосу на всю ширину или
    высоту кропа, а после апскейла — в контур такой полосы. Настоящий штрих
    занимает заметную долю площади, поэтому компоненты с очень малой
    заполненностью или вытянутые во всю сторону кропа отбрасываются — но
    только если рядом есть основная (крупная) компонента.
    """
    n, lab, st, _ = cv2.connectedComponentsWithStats(big, 8)
    if n <= 2:
        return big
    H, W = big.shape
    areas = st[1:, cv2.CC_STAT_AREA]
    main = 1 + int(np.argmax(areas))
    keep = np.zeros(n, bool)
    keep[main] = True
    for i in range(1, n):
        if i == main:
            continue
        x, y, w, h, area = st[i]
        fill = area / max(1, w * h)
        spans_w = w >= 0.85 * W
        spans_h = h >= 0.85 * H
        if (spans_w or spans_h) and fill < 0.35:
            continue          # это контур линии сетки
        keep[i] = area >= 40 * upscale
    return keep[lab].astype(np.uint8)


def bridge_segments(segs, sk, us, min_len_px=1.5, max_bridge_px=16.0):
    """Сшить куски обхода В ПОРЯДКЕ ПЕРА, соединяя их путём по скелету.

    pen_order отдаёт куски в порядке письма; на самопересечении путь рвётся,
    и следующая часть начинается рядом с текущим концом. Сшиваем именно
    соседние куски (а не «по длине»), а переход делаем по скелету — тогда
    получается повторный проход через узел, как у настоящего пера.
    """
    from collections import deque

    kept = [np.asarray(x, float) for x in segs if len(x) / us >= min_len_px]
    if not kept:
        return None
    ys, xs = np.nonzero(sk)
    nodes = set(zip(ys.tolist(), xs.tolist()))

    def bfs(a, b):
        ya, xa = int(round(a[0])), int(round(a[1]))
        yb, xb = int(round(b[0])), int(round(b[1]))
        if (ya, xa) not in nodes or (yb, xb) not in nodes:
            return None
        prev = {(ya, xa): None}
        q = deque([(ya, xa)])
        while q:
            cur = q.popleft()
            if cur == (yb, xb):
                path = []
                while cur is not None:
                    path.append(cur)
                    cur = prev[cur]
                return np.array([[x, y] for y, x in path[::-1]], float)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == dx == 0:
                        continue
                    nb = (cur[0] + dy, cur[1] + dx)
                    if nb in nodes and nb not in prev:
                        prev[nb] = cur
                        q.append(nb)
        return None

    out = kept[0].copy()
    for seg in kept[1:]:
        d_direct = float(np.hypot(*(seg[0] - out[-1])))
        if d_direct > max_bridge_px * us:
            # кусок начинается далеко: это либо уже пройденный участок, либо
            # соседняя буква — в глиф его не тянем
            continue
        bridge = bfs(out[-1], seg[0])
        if bridge is not None and len(bridge) > 1:
            out = np.vstack([out, bridge[1:]])
        out = np.vstack([out, seg])
    return out


def report_jumps(points):
    """Диагностика: длины прямых звеньев, подозрительных на «прыжок пера»."""
    p = np.asarray(points, float)
    if len(p) < 2:
        return []
    d = np.hypot(*np.diff(p, axis=0).T)
    span = float(np.hypot(np.ptp(p[:, 0]), np.ptp(p[:, 1]))) or 1.0
    return [round(float(v), 1) for v in d if v > 0.18 * span]


def split_jumps(path, max_step=2.0):
    """Разрезать путь в местах «подъёма пера» (шаг больше соседнего пикселя).

    pen_order вынужден иногда перескакивать к ближайшему непосещённому ребру;
    такие перескоки — не часть буквы, а служебные переходы.
    """
    p = np.asarray(path, float)
    if len(p) < 2:
        return [p]
    step = np.hypot(*np.diff(p, axis=0).T)
    cuts = np.where(step > max_step)[0] + 1
    return np.split(p, cuts)


def skeleton_path(bgr, upscale=None):
    """Вернуть (points_in_crop_px, mask_big, skeleton_big, thr)."""
    upscale = upscale or auto_upscale(bgr)
    big, m, thr = crop_mask(bgr, upscale)
    sk = skeletonize(big > 0).astype(np.uint8)
    sk = prune_skeleton(sk, int(3 * upscale))
    # pen_order идёт «как рука»: на самопересечении продолжает направление и
    # проходит чашу/петлю целиком без хорды через неё.
    path = pen_order(sk)
    if path is not None:
        # Куски обхода склеиваем ПО СКЕЛЕТУ: «прыжок пера» превращается в
        # повторный проход через узел перекреста, а не в прямую через чашу.
        path = bridge_segments(split_jumps(path, 2.0), sk, upscale)
    if path is None:
        path = graph_diameter_path(sk)   # запасной вариант: трасса = диаметр графа
    if path is None:
        return None, big, sk, thr
    return path / upscale, big, sk, thr


def vector_letter(bgr, upscale=None, eps=0.28, n_out=120, trim=0.6):
    """Кроп -> сглаженная полилиния в пикселях кропа + диагностика."""
    pts, big, sk, thr = skeleton_path(bgr, upscale)
    if pts is None or len(pts) < 4:
        return None, dict(ok=False, reason='пустой скелет', thr=thr)
    n_before = len(pts)
    us = upscale or auto_upscale(bgr)
    if trim:
        pts = trim_connectors(pts, big, us, rel=trim)
    pts = despike(pts)
    p = rdp(pts, eps)
    p = despike(p)
    # Число точек — по ДЛИНЕ трассы (габарит у петли «а» сильно меньше пути):
    # шаг ~1.2 px кропа, тогда сглаживание не «уползает» со штриха.
    length = float(np.sum(np.hypot(*np.diff(p, axis=0).T))) or 1.0
    n = int(np.clip(length / 1.2, 60, 230))
    p = resample(p, n)
    p = smooth(p, iters=1, window=3)
    p = catmull_rom(p, 3)
    p = smooth(p, iters=1, window=3)
    # приложение принимает <= 250 точек на путь — держим запас
    if len(p) > 230:
        p = resample(p, 230)
    cover = skeleton_coverage(p, sk, us)
    return p, dict(ok=True, raw=len(pts), raw_before_trim=n_before,
                   simplified=len(p), thr=round(thr, 1), skel_px=int(sk.sum()),
                   cover=round(cover, 3))


def skeleton_coverage(points, sk, upscale, tol=1.2):
    """Доля пикселей скелета, лежащих близко к трассе.

    Если буква разрезана или часть штриха потеряна, покрытие падает — это
    главный автоматический признак годного глифа.
    """
    ys, xs = np.nonzero(sk)
    if len(xs) == 0:
        return 0.0
    sx = xs.astype(np.float32)
    sy = ys.astype(np.float32)
    p = np.asarray(points, float) * upscale
    d2 = np.full(len(sx), np.inf, np.float32)
    for a, b in zip(p[:-1], p[1:]):
        ax, ay = float(a[0]), float(a[1])
        bx, by = float(b[0]), float(b[1])
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 < 1e-9:
            dd = (sx - ax) ** 2 + (sy - ay) ** 2
        else:
            t = np.clip(((sx - ax) * dx + (sy - ay) * dy) / L2, 0, 1)
            dd = (sx - (ax + t * dx)) ** 2 + (sy - (ay + t * dy)) ** 2
        np.minimum(d2, dd, out=d2)
    return float(np.mean(np.sqrt(d2) <= tol * upscale))


def trim_connectors(points, mask_big, upscale, rel=0.78, min_run=None, max_trim=0.35):
    """Обрезать соединительные перемычки на концах пути.

    Перемычка между буквами тоньше тела буквы. Считаем полутолщину штриха по
    маске (distance transform) в точках пути; концевые участки, где толщина
    держится ниже rel*медианы, отрезаются. max_trim ограничивает долю пути,
    чтобы не съесть короткую букву.
    """
    p = np.asarray(points, float)
    if len(p) < 6:
        return p
    dist = cv2.distanceTransform(mask_big, cv2.DIST_L2, 5)
    h, w = mask_big.shape
    xs = np.clip((p[:, 0] * upscale).astype(int), 0, w - 1)
    ys = np.clip((p[:, 1] * upscale).astype(int), 0, h - 1)
    th = dist[ys, xs]
    med = float(np.median(th[th > 0])) if np.any(th > 0) else 1.0
    thin = th < rel * med
    n = len(p)
    if min_run is None:
        min_run = max(3, int(n * 0.05))
    lim = max(2, int(n * max_trim))

    i = 0
    while i < lim and i < n and thin[i]:
        i += 1
    start = i if i >= min_run else 0
    j = 0
    while j < lim and j < n and thin[n - 1 - j]:
        j += 1
    end = n - j if j >= min_run else n
    if end - start >= 8:
        return p[start:end]
    return p
