"""Скелет -> одна траектория пера.

Идея: рука пишет букву одним движением, поэтому трасса — это обход скелета,
где каждое ребро проходится один раз, а на самопересечении (петля «а», «в»,
«б») выбирается ребро, которое лучше продолжает направление движения.
"""
from __future__ import annotations

import math

import numpy as np

N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


# ------------------------------------------------------------------ граф скелета

def _deg(sk):
    import cv2
    k = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], np.uint8)
    return (cv2.filter2D((sk > 0).astype(np.uint8), -1, k,
                         borderType=cv2.BORDER_CONSTANT) * (sk > 0)).astype(int)


def skeleton_graph(sk):
    """Вернуть (узлы, рёбра, смежность) для 8-связного скелета."""
    ys, xs = np.nonzero(sk)
    nodes = set(zip(ys.tolist(), xs.tolist()))
    adj = {}
    edges = set()
    for (y, x) in nodes:
        for dy, dx in N8:
            q = (y + dy, x + dx)
            if q in nodes:
                e = tuple(sorted([(y, x), q]))
                if e not in edges:
                    edges.add(e)
                    adj.setdefault((y, x), set()).add(q)
                    adj.setdefault(q, set()).add((y, x))
    return nodes, edges, adj


def pen_order(sk, heading_weight=0.87):
    """Обход скелета «как ведёт рука»; каждое ребро — один раз.

    heading_weight — насколько направление движения влияет на выбор ветки на
    перекрёстке (0.87 подобрано на реальном почерке: петли «а»/«в» проходятся
    целиком и без лишних возвратов).
    """
    nodes, edges, adj = skeleton_graph(sk)
    if not edges:
        return None
    deg = {v: len(adj[v]) for v in nodes}
    starts = [v for v, d in deg.items() if d == 1] or list(nodes)
    cur = min(starts, key=lambda v: (v[1] - v[0]))
    used = set()
    path = [cur]
    heading = None

    while True:
        cand = [tuple(sorted([cur, v])) for v in adj.get(cur, ())
                if tuple(sorted([cur, v])) not in used]
        if cand:
            if heading is None or len(cand) == 1:
                e = cand[0]
            else:
                def score(edge, cur=cur, heading=heading):
                    a, b = edge
                    nxt = b if a == cur else a
                    vy, vx = nxt[0] - cur[0], nxt[1] - cur[1]
                    n = math.hypot(vy, vx) or 1.0
                    return (vy * heading[0] + vx * heading[1]) / n
                e = max(cand, key=score)
        else:
            rest = [e for e in edges if e not in used]
            if not rest:
                break

            def dist(edge, cur=cur):
                a, b = edge
                return min((a[0] - cur[0]) ** 2 + (a[1] - cur[1]) ** 2,
                           (b[0] - cur[0]) ** 2 + (b[1] - cur[1]) ** 2)
            e = min(rest, key=dist)

        used.add(e)
        a, b = e
        nxt = b if a == cur else a
        vy, vx = nxt[0] - cur[0], nxt[1] - cur[1]
        n = math.hypot(vy, vx) or 1.0
        if heading is None:
            heading = (vy / n, vx / n)
        else:
            hx = heading_weight * heading[0] + (1 - heading_weight) * vy / n
            hy = heading_weight * heading[1] + (1 - heading_weight) * vx / n
            hn = math.hypot(hx, hy) or 1.0
            heading = (hx / hn, hy / hn)
        path.append(nxt)
        cur = nxt

    if len(path) < 2:
        return None
    return np.array([[x, y] for (y, x) in path], float)


def graph_diameter_path(sk):
    """Запасной вариант: самый длинный путь по скелету (диаметр графа)."""
    nodes, edges, adj = skeleton_graph(sk)
    if not nodes:
        return None
    src = min(nodes, key=lambda v: (v[1], -v[0]))

    def bfs(start):
        prev = {start: None}
        dist = {start: 0.0}
        frontier = [start]
        while frontier:
            nxt = []
            for v in frontier:
                for w in adj[v]:
                    if w in dist:
                        continue
                    step = 1.0 if (w[0] == v[0] or w[1] == v[1]) else 1.41421356
                    dist[w] = dist[v] + step
                    prev[w] = v
                    nxt.append(w)
            frontier = nxt
        far = max(dist, key=dist.get)
        return far, prev

    a, _ = bfs(src)
    b, prev = bfs(a)
    path = [b]
    while prev[path[-1]] is not None:
        path.append(prev[path[-1]])
    path.reverse()
    return np.array([[x, y] for (y, x) in path], float)


def prune_skeleton(sk, max_spur):
    """Срезать короткие «усы» скелета — артефакты бинаризации."""
    s = (sk > 0).astype(np.uint8).copy()
    h, w = s.shape
    for _ in range(6):
        deg = _deg(s)
        ends = list(zip(*np.nonzero((s > 0) & (deg == 1))))
        removed = 0
        for (y, x) in ends:
            if not s[y, x]:
                continue
            path = [(y, x)]
            cur, prev = (y, x), None
            hit_junction = False
            while len(path) <= max_spur:
                nb = [(cur[0] + dy, cur[1] + dx) for dy, dx in N8
                      if 0 <= cur[0] + dy < h and 0 <= cur[1] + dx < w
                      and s[cur[0] + dy, cur[1] + dx]
                      and (cur[0] + dy, cur[1] + dx) != prev]
                if len(nb) != 1:
                    hit_junction = len(nb) > 1
                    break
                prev, cur = cur, nb[0]
                path.append(cur)
            if hit_junction and _deg(s)[cur] >= 3:
                for (yy, xx) in path[:-1]:
                    s[yy, xx] = 0
                removed += 1
        if not removed:
            break
    return s


# ------------------------------------------------------------------ упрощение

def despike(points, max_run=None, turn_cos=-0.2):
    """Убрать «заусенцы»: короткие возвраты назад (следы дублированных рёбер)."""
    p = np.asarray(points, float)
    if len(p) < 3:
        return p
    keep = np.ones(len(p), bool)
    if max_run is None:
        steps = np.hypot(*np.diff(p, axis=0).T)
        max_run = 3.0 * float(np.median(steps)) if len(steps) else 3.0
    changed = True
    guard = 0
    while changed and guard < 200:
        changed = False
        guard += 1
        idx = np.nonzero(keep)[0]
        if len(idx) < 3:
            break
        for k in range(1, len(idx) - 1):
            i0, i1, i2 = idx[k - 1], idx[k], idx[k + 1]
            a = p[i1] - p[i0]
            b = p[i2] - p[i1]
            la, lb = np.hypot(*a), np.hypot(*b)
            if la > max_run or lb > max_run or la < 1e-9 or lb < 1e-9:
                continue
            if float(a @ b) / (la * lb) < turn_cos:
                keep[i1] = False
                changed = True
    return p[keep]


def rdp(points, eps):
    """Упрощение Рамера—Дугласа—Пекера."""
    if len(points) < 3:
        return np.asarray(points, float)
    p = np.asarray(points, float)
    keep = np.zeros(len(p), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = p[i], p[j]
        ab = b - a
        L = float(np.hypot(*ab))
        seg = p[i + 1:j]
        if L < 1e-9:
            d = np.hypot(*(seg - a).T)
        else:
            d = np.abs(np.cross(ab, seg - a)) / L
        k = int(np.argmax(d))
        if d[k] > eps:
            keep[i + 1 + k] = True
            stack.append((i, i + 1 + k))
            stack.append((i + 1 + k, j))
    return p[keep]


def resample(points, n):
    """Равномерно пересэмплировать полилинию в n точек."""
    p = np.asarray(points, float)
    if len(p) < 2:
        return p
    d = np.hypot(*np.diff(p, axis=0).T)
    s = np.concatenate([[0], np.cumsum(d)])
    total = s[-1]
    if total < 1e-9:
        return np.repeat(p[:1], n, axis=0)
    t = np.linspace(0, total, n)
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], axis=1)


def smooth(points, iters=2, window=5):
    """Скользящее среднее по внутренним точкам."""
    p = np.asarray(points, float)
    if len(p) < 3:
        return p
    for _ in range(iters):
        q = p.copy()
        for i in range(1, len(p) - 1):
            lo = max(0, i - window // 2)
            hi = min(len(p), i + window // 2 + 1)
            q[i] = p[lo:hi].mean(axis=0)
        p = q
    return p


def catmull_rom(points, samples_per_seg=3):
    """Сглаживание сплайном Катмулла—Рома."""
    p = np.asarray(points, float)
    if len(p) < 3:
        return p
    ext = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(len(p) - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for t in np.linspace(0, 1, samples_per_seg, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t +
                              (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 +
                              (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(p[-1])
    return np.asarray(out)
