"""Строки текста и метрика письма.

Строка — полоса с заметной плотностью чернил по горизонтальной проекции.
Внутри полосы базовая линия и высота строчной буквы (x-height) находятся по
гистограмме толщины штриха: тело строчных букв — самая «толстая» часть строки,
выносные элементы (б, в, д, у, з) добавляют редкие пиксели сверху и снизу.
"""
import numpy as np


def row_profile(mask):
    return mask.sum(axis=1).astype(np.float32)


def text_bands(mask, min_ink=0.004, gap=3):
    prof = row_profile(mask)
    thr = max(6.0, min_ink * mask.shape[1] * 10)
    on = prof > thr
    bands = []
    i = 0
    n = len(on)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            if bands and i - bands[-1][1] <= gap:
                bands[-1] = (bands[-1][0], j)
            else:
                bands.append((i, j))
            i = j
        else:
            i += 1
    return [(a, b) for a, b in bands if b - a >= 8]


def column_profile(mask):
    return mask.sum(axis=0).astype(np.float32)


def word_boxes(mask, band, min_gap=6, min_ink_frac=0.02):
    """Разбить полосу строки на слова по пустым столбцам."""
    y0, y1 = band
    strip = mask[y0:y1]
    prof = column_profile(strip)
    thr = max(2.0, min_ink_frac * (y1 - y0))
    on = prof > thr
    words = []
    i = 0
    n = len(on)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            words.append((i, j))
            i = j
        else:
            i += 1
    # склеить куски, разделённые слишком маленьким зазором
    merged = []
    for a, b in words:
        if merged and a - merged[-1][1] < min_gap:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    out = []
    for a, b in merged:
        sub = strip[:, a:b]
        rows = np.where(sub.any(axis=1))[0]
        if len(rows) == 0:
            continue
        out.append(dict(x0=int(a), x1=int(b), y0=int(y0 + rows[0]), y1=int(y0 + rows[-1] + 1)))
    return out
