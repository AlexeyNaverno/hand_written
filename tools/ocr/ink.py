"""Выделение чернил и оценка масштаба страницы.

Чернила в конспекте синие, бумага тёплая (кремовая) — поэтому самый устойчивый
признак не яркость, а разность каналов B-R: у синего штриха она положительна,
у бумаги, розовой страницы и металлических колец — отрицательна.
"""
import cv2
import numpy as np


def ink_score(im):
    """Карта «синевы»: B - R. Положительные значения — кандидаты в чернила."""
    b = im[:, :, 0].astype(np.float32)
    r = im[:, :, 2].astype(np.float32)
    return b - r


def ink_mask(im, thr=22, min_area=12):
    s = ink_score(im)
    m = (s > thr).astype(np.uint8)
    # закрасить одиночные дырки внутри штриха (блики/шум JPEG)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.zeros(n, bool)
    for i in range(1, n):
        keep[i] = st[i, cv2.CC_STAT_AREA] >= min_area
    out = keep[lab].astype(np.uint8)
    return out, s


def grid_period_px(im, mask=None):
    """Период сетки в пикселях по вертикали/горизонтали (5 мм клетка).

    Голубая сетка имеет собственную «синеву», но слабее чернил: берём среднее
    по столбцам/строкам от отклика на синеву в диапазоне слабых значений и
    находим период автокорреляцией.
    """
    s = ink_score(im)
    # слабая синева = сетка; чернила отбрасываем по маске
    weak = ((s > 6) & (s < 22)).astype(np.float32)
    if mask is not None:
        weak[mask > 0] = 0
    res = {}
    for axis, name in ((0, 'x'), (1, 'y')):
        prof = weak.mean(axis=axis)
        prof = prof - prof.mean()
        ac = np.correlate(prof, prof, 'full')[len(prof) - 1:]
        ac[:5] = 0
        lo, hi = 12, 80
        k = int(np.argmax(ac[lo:hi]) + lo)
        res[name] = k
    return res


def ink_detail(im, blur=25.0, gain=0.7):
    """Карта синевы с подавленным фоном освещения — даёт чистую маску чернил.

    Абсолютная «синева» сильно зависит от тени и угла к свету, поэтому из неё
    вычитается размытая копия (оценка фона) — работает и на тёмных фото.
    """
    import cv2 as _cv2
    s = ink_score(im)
    bg = _cv2.GaussianBlur(s, (0, 0), blur)
    return s - gain * bg
