"""Конвейер «фото конспекта -> глиф приложения».

Использование как библиотеки:
    from pipeline import Page
    page = Page('photo.jpg')          # ректификация, масштаб письма
    g = page.glyph('а', (165, 205, 415, 436))   # box = x0, x1, y0, y1
    page.preview(g, 'a1.png')

Масштаб берётся со всей страницы: медианная высота строчных букв (x-height)
и медианное положение базовой линии. Поэтому одинаковые буквы из разных мест
страницы попадают на холст 600x600 одинаково.
"""
from __future__ import annotations

import json
import re
import sys

import cv2
import numpy as np

sys.path.insert(0, __file__.rsplit('/', 1)[0])

from glyphize import CANVAS, BASELINE_Y, XHEIGHT, glyph_json
from page import ink_detail, rotate, estimate_angle
from lines import text_bands
from trace_letter import vector_letter

STROKE_TARGET = 0.055  # желаемая толщина штриха на холсте (в долях высоты строчной)


class Page:
    def __init__(self, path, angle=None):
        self.path = path
        self.img = cv2.imread(path)
        if self.img is None:
            raise SystemExit(f'не читается файл: {path}')
        self.angle = estimate_angle(self.img) if angle is None else angle
        self.rect = rotate(self.img, self.angle)
        d = ink_detail(self.rect)
        m = (d > 10).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        self.mask = m
        self.bands = text_bands(m)
        hs = [b[1] - b[0] for b in self.bands if 10 <= b[1] - b[0] <= 40]
        self.xheight = float(np.median(hs)) if hs else 16.0
        # базовая линия строки: медиана нижней границы полос
        self.baseline = float(np.median([b[1] for b in self.bands if 10 <= b[1] - b[0] <= 40])) if hs else 100.0

    # ------------------------------------------------------------------
    def crop(self, box, pad=4):
        x0, x1, y0, y1 = box
        return self.rect[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]

    def glyph(self, char, box, pad=4, baseline=None, xheight=None, scale_ref=None):
        """box -> (GlyphData, diagnostics).

        xheight — высота строчной в пикселях фото. Если не задана, берётся
        высота самой буквы: для буквы без выносных элементов (а, о, е, и, м,
        н, с, х, ш, я…) это ровно x-height. Для букв с выносами (б, в, д, з,
        р, у, ц, щ, ф и заглавных) задайте высоту явно или через страницу.
        """
        c = self.crop(box, pad)
        p, info = vector_letter(c)
        if p is None:
            return None, info
        # базовая линия в координатах кропа — по маске страницы
        x0, x1, y0, y1 = box
        sub = self.mask[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
        ys = np.where(sub.any(axis=1))[0]
        base_local = float(ys[-1]) if len(ys) else float(c.shape[0] - 1)
        # Масштаб. Высота строчной берётся либо явно, либо как высота трассы:
        # для букв без выносных элементов (а, о, е, и, м, н, с, х, ш, я…)
        # это ровно x-height. scale_ref — общая высота для набора вариантов:
        # тогда все варианты одной буквы одинаковы по размеру на холсте.
        path_h = float(p[:, 1].max() - p[:, 1].min()) or 1.0
        if xheight is None:
            xheight = scale_ref if scale_ref else path_h
        k = XHEIGHT / max(1e-6, xheight)
        base_local = float(p[:, 1].max())
        q = p.copy()
        q[:, 1] = (q[:, 1] - base_local) * k + BASELINE_Y
        q[:, 0] = (q[:, 0] - q[:, 0].mean()) * k + CANVAS / 2
        g = glyph_json(char, q)
        info['xheight_px'] = round(float(xheight), 1)
        info['scale'] = round(k, 3)
        return g, info

    def preview(self, g, out, size=420, crop=None):
        from preview import draw_glyph
        vis = draw_glyph(g, size)
        if crop is not None:
            z = size / max(crop.shape[:2])
            c = cv2.resize(crop, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
            canvas = np.full((size, c.shape[1] + size + 12, 3), 255, np.uint8)
            canvas[:c.shape[0], :c.shape[1]] = c
            canvas[:size, c.shape[1] + 12:] = vis
            cv2.imwrite(out, canvas)
        else:
            cv2.imwrite(out, vis)
