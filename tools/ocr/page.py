"""Страница: ректификация по линиям сетки и «чернильность» для маски.

Фотографии конспекта сняты с небольшим наклоном, поэтому перед разметкой строк
страница поворачивается так, чтобы линии тетрадной сетки стали строго
горизонтальными. Угол ищется перебором: на правильном угле проекция сеточного
отклика на ось Y собирается в узкие пики, и её дисперсия максимальна.

Сетка ищется по двум признакам сразу:
  * голубизна (B − R) — работает на тетради в клетку при нормальном балансе
    белого;
  * локальная темнота — работает и там, где баланс белого «съел» голубизну.
"""
import cv2
import numpy as np

from ink import ink_score


def _grid_response(im):
    """Отклик сетки: слабая голубизна ИЛИ слабая темнота (не чернила)."""
    s = ink_score(im)
    blue = ((s > 4) & (s < 20)).astype(np.float32)
    L = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)
    k = int(max(9, min(im.shape[:2]) * 0.06)) | 1
    paper = cv2.morphologyEx(L, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    dark = paper - L
    # слабая темнота = линия сетки; сильная = чернила/тени, её отбрасываем
    shadow = ((dark > 3) & (dark < 16)).astype(np.float32)
    return np.maximum(blue, shadow)


def estimate_angle(im, max_deg=8.0, step=0.25):
    """Угол наклона страницы в градусах (поворот, выпрямляющий сетку)."""
    small = cv2.resize(im, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    r = _grid_response(small)
    h, w = r.shape
    r = r[int(h * 0.05):int(h * 0.95), int(w * 0.1):int(w * 0.9)]
    if r.size == 0 or r.sum() < 10:
        return 0.0
    best, best_a = -1.0, 0.0
    for a in np.arange(-max_deg, max_deg + 1e-9, step):
        M = cv2.getRotationMatrix2D((r.shape[1] / 2, r.shape[0] / 2), a, 1.0)
        rot = cv2.warpAffine(r, M, (r.shape[1], r.shape[0]), flags=cv2.INTER_NEAREST)
        prof = rot.sum(axis=1)
        v = float(np.var(prof))
        if v > best:
            best, best_a = v, float(a)
    return best_a


def rotate(im, angle):
    h, w = im.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def rectified(bgr):
    """Фото -> (повёрнутое изображение, оценённый угол)."""
    a = estimate_angle(bgr)
    return rotate(bgr, a), a


def ink_detail(im, blur=25.0, gain=0.7):
    """Грубая карта синевы с подавленным фоном — для разметки строк."""
    s = ink_score(im)
    bg = cv2.GaussianBlur(s, (0, 0), blur)
    return s - gain * bg
