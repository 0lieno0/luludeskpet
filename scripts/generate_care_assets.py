# -*- coding: utf-8 -*-
"""生成「水豚噜噜」养成玩法配套图标素材。

输出目录：assets/care/
风格：圆润扁平插画 + 柔和渐变，描边深棕 #3B271C，统一暖色主色板，无文字，透明底 PNG。
实现：PySide6 QPainter 在 0–100 设计坐标系内矢量绘制，8 倍超采样后 LANCZOS 缩到目标尺寸。

用法：
    python scripts/generate_care_assets.py
"""
from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QBrush,
    QColor,
    QConicalGradient,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QTransform,
)

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "care"

# ---- 主色板 ----
OUT = "#3B271C"   # 描边深棕
RED = "#E05A5A"
ORG = "#F2A24B"
YEL = "#F5CF5B"
BLU = "#5BA8E0"
GRN = "#7AC47F"
PNK = "#F49AC1"
PUR = "#9B7EDE"
BRN = "#C68B59"
CRM = "#FFFDF8"

SS = 8  # 超采样倍数


# ---------------------------------------------------------------- 基础工具
def col(c):
    return QColor(c) if isinstance(c, str) else QColor(c)


def mix(c1, c2, t):
    a, b = col(c1), col(c2)
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def alpha(c, a):
    q = col(c)
    q.setAlpha(a)
    return q


def pen(color, width, a=255):
    p = QPen(alpha(color, a), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    return p


def vgrad(base, y1=10.0, y2=90.0, light=0.22, dark=0.12,
          light_to="#FFFDF8", dark_to="#7A4526"):
    """竖向柔和渐变：顶部提亮、底部压暗。"""
    g = QLinearGradient(QPointF(0, y1), QPointF(0, y2))
    g.setColorAt(0.0, mix(base, light_to, light))
    g.setColorAt(1.0, mix(base, dark_to, dark))
    return QBrush(g)


def lgrad(c1, c2, x1, y1, x2, y2):
    g = QLinearGradient(QPointF(x1, y1), QPointF(x2, y2))
    g.setColorAt(0.0, col(c1))
    g.setColorAt(1.0, col(c2))
    return QBrush(g)


def draw(p, path, brush, width=0.0, outline=OUT, a=255):
    if width > 0:
        p.setPen(pen(outline, width, a))
    else:
        p.setPen(Qt.NoPen)
    p.setBrush(brush if isinstance(brush, QBrush) else QBrush(col(brush)))
    p.drawPath(path)


def ellipse_path(cx, cy, rx, ry=None):
    if ry is None:
        ry = rx
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), rx, ry)
    return path


def rounded_rect_path(x, y, w, h, r):
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def rounded_polygon(points, radius):
    """圆角多边形（points 按顺时针/逆时针给出，radius 为顶点沿边切割距离）。"""
    path = QPainterPath()
    n = len(points)
    segs = []
    for i in range(n):
        prev = points[(i - 1) % n]
        cur = points[i]
        nxt = points[(i + 1) % n]
        v1 = (prev[0] - cur[0], prev[1] - cur[1])
        v2 = (nxt[0] - cur[0], nxt[1] - cur[1])
        l1 = math.hypot(*v1)
        l2 = math.hypot(*v2)
        k1 = min(radius, l1 * 0.45) / l1
        k2 = min(radius, l2 * 0.45) / l2
        segs.append(((cur[0] + v1[0] * k1, cur[1] + v1[1] * k1),
                     (cur[0], cur[1]),
                     (cur[0] + v2[0] * k2, cur[1] + v2[1] * k2)))
    path.moveTo(*segs[0][0])
    for i in range(n):
        s, c, e = segs[i]
        path.lineTo(*s)
        path.quadTo(QPointF(c[0], c[1]), QPointF(e[0], e[1]))
    path.closeSubpath()
    return path


def heart_path(cx, cy, w, h):
    path = QPainterPath()
    path.moveTo(0.0, 0.5)
    path.cubicTo(-0.12, 0.38, -0.5, 0.12, -0.5, -0.18)
    path.cubicTo(-0.5, -0.45, -0.16, -0.52, 0.0, -0.26)
    path.cubicTo(0.16, -0.52, 0.5, -0.45, 0.5, -0.18)
    path.cubicTo(0.5, 0.12, 0.12, 0.38, 0.0, 0.5)
    path.closeSubpath()
    t = QTransform()
    t.translate(cx, cy)
    t.scale(w, h)
    return t.map(path)


def star_path(cx, cy, ro, ri, n=5, rot=-90.0):
    path = QPainterPath()
    for i in range(n * 2):
        ang = math.radians(rot + i * 180.0 / n)
        r = ro if i % 2 == 0 else ri
        x = cx + math.cos(ang) * r
        y = cy + math.sin(ang) * r
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()
    return path


def sparkle_path(cx, cy, ro, ri_ratio=0.3):
    return star_path(cx, cy, ro, ro * ri_ratio, 4, -90.0)


def teardrop_path(cx, top, w, h):
    r = w / 2.0
    cy = top + h - r
    k = 0.5523
    path = QPainterPath()
    path.moveTo(cx, top)
    path.cubicTo(cx + r * 0.16, top + (cy - top) * 0.38,
                 cx + r, cy - r * 0.72, cx + r, cy)
    path.cubicTo(cx + r, cy + k * r, cx + k * r, cy + r, cx, cy + r)
    path.cubicTo(cx - k * r, cy + r, cx - r, cy + k * r, cx - r, cy)
    path.cubicTo(cx - r, cy - r * 0.72, cx - r * 0.16, top + (cy - top) * 0.38,
                 cx, top)
    path.closeSubpath()
    return path


def arc_pen(p, cx, cy, rx, ry, start, sweep, color, width, a=255):
    p.setPen(pen(color, width, a))
    p.setBrush(Qt.NoBrush)
    rect = QRectF(cx - rx, cy - ry, rx * 2, ry * 2)
    path = QPainterPath()
    path.arcMoveTo(rect, start)
    path.arcTo(rect, start, sweep)
    p.drawPath(path)


# ---------------------------------------------------------------- 食物 96×96
def food_fish(p, sw):
    # 背鳍
    fin = QPainterPath()
    fin.moveTo(44, 32)
    fin.quadTo(50, 12, 68, 20)
    fin.quadTo(61, 26, 58, 34)
    fin.closeSubpath()
    draw(p, fin, vgrad(ORG, 14, 40, 0.25, 0.15), sw * 0.9)
    # 尾鳍
    tail = QPainterPath()
    tail.moveTo(73, 52)
    tail.quadTo(82, 40, 93, 31)
    tail.quadTo(88, 43, 89, 52)
    tail.quadTo(88, 61, 93, 70)
    tail.quadTo(82, 63, 73, 52)
    tail.closeSubpath()
    draw(p, tail, vgrad(BRN, 30, 72, 0.22, 0.16), sw)
    # 身体
    body = QPainterPath()
    body.moveTo(10, 53)
    body.cubicTo(10, 35, 28, 27, 47, 29)
    body.cubicTo(66, 31, 77, 41, 79, 53)
    body.cubicTo(77, 65, 66, 75, 47, 77)
    body.cubicTo(28, 79, 10, 71, 10, 53)
    body.closeSubpath()
    g = QLinearGradient(QPointF(0, 29), QPointF(0, 77))
    g.setColorAt(0.0, mix(YEL, CRM, 0.25))
    g.setColorAt(0.55, ORG)
    g.setColorAt(1.0, mix(BRN, OUT, 0.05))
    draw(p, body, QBrush(g), sw)
    # 身体柔光
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 70))
    p.drawEllipse(QPointF(42, 40), 21, 6)
    # 鳃线
    p.setPen(pen(OUT, sw * 0.55))
    p.setBrush(Qt.NoBrush)
    gill = QPainterPath()
    gill.moveTo(40, 40)
    gill.quadTo(47, 53, 40, 66)
    p.drawPath(gill)
    # 鳞纹
    for (x, y) in ((53, 44), (61, 50), (53, 58)):
        a = QPainterPath()
        a.moveTo(x - 4, y)
        a.quadTo(x + 2, y + 4, x + 6, y)
        p.setPen(pen(OUT, sw * 0.42, 120))
        p.drawPath(a)
    # 眼睛
    p.setPen(Qt.NoPen)
    p.setBrush(col(OUT))
    p.drawEllipse(QPointF(29, 49), 4.6, 4.6)
    p.setBrush(col(CRM))
    p.drawEllipse(QPointF(27.5, 47.4), 1.7, 1.7)
    # 嘴
    p.setPen(pen(OUT, sw * 0.5))
    p.setBrush(Qt.NoBrush)
    m = QPainterPath()
    m.moveTo(14, 58)
    m.quadTo(19, 61, 23, 57)
    p.drawPath(m)
    # 腮红
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(PNK, 150))
    p.drawEllipse(QPointF(25, 63), 4.4, 2.8)
    # 高光星
    draw(p, sparkle_path(84, 17, 8.5), vgrad(YEL, 8, 26, 0.4, 0.05), sw * 0.72)
    p.setPen(Qt.NoPen)
    p.setBrush(col(BLU))
    p.drawEllipse(QPointF(72, 13), 2.4, 2.4)


def food_riceball(p, sw):
    tri = rounded_polygon([(50, 12), (88, 80), (12, 80)], 15)
    draw(p, tri, vgrad(CRM, 14, 86, 0.6, 0.10, dark_to=BRN), sw)
    # 腮红
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(PNK, 170))
    p.drawEllipse(QPointF(28, 61), 5.2, 3.1)
    p.drawEllipse(QPointF(72, 61), 5.2, 3.1)
    # 芝麻
    for (x, y, rot) in ((45, 40, -24), (56, 49, 18), (48, 55, -8)):
        t = QTransform()
        t.translate(x, y)
        t.rotate(rot)
        seed = t.map(ellipse_path(0, 0, 1.5, 2.6))
        p.setPen(Qt.NoPen)
        p.setBrush(mix(BRN, OUT, 0.35))
        p.drawPath(seed)
    # 海苔
    nori = rounded_rect_path(37, 63, 26, 26, 5)
    g = QLinearGradient(QPointF(0, 63), QPointF(0, 89))
    g.setColorAt(0.0, mix(OUT, BRN, 0.22))
    g.setColorAt(1.0, mix(OUT, "#000000", 0.12))
    draw(p, nori, QBrush(g), sw * 0.9)
    p.setPen(pen(mix(OUT, CRM, 0.22), 1.6, 150))
    hl = QPainterPath()
    hl.moveTo(42.5, 70)
    hl.lineTo(42.5, 82)
    p.drawPath(hl)
    # 米粒高光
    arc_pen(p, 44, 56, 22, 30, 108, 38, CRM, sw * 1.1, 165)


def food_cake(p, sw):
    # 樱桃梗
    stem = QPainterPath()
    stem.moveTo(50, 13)
    stem.quadTo(55, 5.5, 62, 7.5)
    p.setPen(pen(mix(BRN, OUT, 0.45), sw * 0.85))
    p.setBrush(Qt.NoBrush)
    p.drawPath(stem)
    # 纸杯
    wrap = QPainterPath()
    wrap.moveTo(20, 55)
    wrap.lineTo(80, 55)
    wrap.lineTo(72, 85)
    wrap.quadTo(71, 89, 66, 89)
    wrap.lineTo(34, 89)
    wrap.quadTo(29, 89, 28, 85)
    wrap.closeSubpath()
    draw(p, wrap, vgrad(ORG, 55, 90, 0.28, 0.16), sw)
    # 纸杯褶纹
    p.save()
    p.setClipPath(wrap)
    p.setPen(pen(mix(ORG, "#8A4A1E", 0.32), 3.2))
    for xt in (33, 42, 50, 58, 67):
        xb = 50 + (xt - 50) * 0.72
        p.drawLine(QPointF(xt, 55), QPointF(xb, 90))
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(wrap)
    # 奶油
    frost = ellipse_path(50, 33, 14, 14)
    frost = frost.united(ellipse_path(33, 45, 14, 13))
    frost = frost.united(ellipse_path(67, 45, 14, 13))
    frost = frost.united(ellipse_path(50, 46, 17, 15))
    frost = frost.united(ellipse_path(30, 55, 9, 8))
    frost = frost.united(ellipse_path(50, 57, 10, 8.5))
    frost = frost.united(ellipse_path(70, 55, 9, 8))
    draw(p, frost, vgrad(PNK, 18, 64, 0.42, 0.10, dark_to="#D95C8F"), sw)
    # 奶油高光
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 120))
    hl = QTransform()
    hl.translate(40, 30)
    hl.rotate(-32)
    p.drawPath(hl.map(ellipse_path(0, 0, 8.5, 3.6)))
    # 糖针
    for (x, y, rot, c) in ((37, 55, 28, YEL), (61, 56, -26, BLU), (51, 44, 14, GRN)):
        p.save()
        p.translate(x, y)
        p.rotate(rot)
        p.setPen(pen(c, 3.4))
        p.drawLine(QPointF(-4, 0), QPointF(4, 0))
        p.restore()
    # 樱桃
    draw(p, ellipse_path(50, 14, 7, 7), vgrad(RED, 7, 21, 0.38, 0.14), sw * 0.9)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 220))
    p.drawEllipse(QPointF(47.6, 11.8), 2.1, 2.1)


def food_icecream(p, sw):
    # 蛋筒
    cone = QPainterPath()
    cone.moveTo(22, 46)
    cone.lineTo(78, 46)
    cone.lineTo(54, 91)
    cone.quadTo(50, 97, 46, 91)
    cone.closeSubpath()
    draw(p, cone, vgrad(BRN, 46, 94, 0.26, 0.2, dark_to="#8A5A34"), sw)
    p.save()
    p.setClipPath(cone)
    p.setPen(pen(mix(BRN, "#7A4526", 0.5), 2.0, 200))
    for i in range(-4, 10):
        p.drawLine(QPointF(10 + i * 11, 44), QPointF(10 + i * 11 + 56, 100))
        p.drawLine(QPointF(10 + i * 11, 100), QPointF(10 + i * 11 + 56, 44))
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(cone)
    # 下层香草球（带融化滴边）
    scoop_b = ellipse_path(50, 49, 23.5, 19.5)
    for (x, y, r) in ((35, 65, 5.2), (50, 69.5, 5.6), (65, 65, 5.2)):
        scoop_b = scoop_b.united(ellipse_path(x, y, r))
    draw(p, scoop_b, vgrad(YEL, 28, 72, 0.42, 0.10, dark_to="#E8923F"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 150))
    hl = QTransform()
    hl.translate(36, 44)
    hl.rotate(-30)
    p.drawPath(hl.map(ellipse_path(0, 0, 7.5, 3.2)))
    # 上层草莓球
    scoop_t = ellipse_path(50, 28, 19.5, 17)
    draw(p, scoop_t, vgrad(PNK, 12, 46, 0.42, 0.12, dark_to="#D95C8F"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 170))
    hl2 = QTransform()
    hl2.translate(41, 22)
    hl2.rotate(-32)
    p.drawPath(hl2.map(ellipse_path(0, 0, 6.8, 3.0)))
    # 樱桃
    draw(p, ellipse_path(50, 12, 5.8, 5.8), vgrad(RED, 6, 18, 0.4, 0.12), sw * 0.82)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 220))
    p.drawEllipse(QPointF(48.2, 10.2), 1.7, 1.7)


def food_milktea(p, sw):
    # 吸管
    straw = QPainterPath()
    straw.moveTo(55, 30)
    straw.lineTo(63.5, 8.5)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, sw * 2.45))
    p.drawPath(straw)
    p.setPen(pen(RED, sw * 1.2))
    p.drawPath(straw)
    # 杯身
    cup = QPainterPath()
    cup.moveTo(24, 34)
    cup.lineTo(76, 34)
    cup.lineTo(69, 86)
    cup.quadTo(68, 91, 62, 91)
    cup.lineTo(38, 91)
    cup.quadTo(32, 91, 31, 86)
    cup.closeSubpath()
    g = QLinearGradient(QPointF(0, 36), QPointF(0, 91))
    g.setColorAt(0.0, mix("#F3D9AE", CRM, 0.15))
    g.setColorAt(0.55, "#E3B87F")
    g.setColorAt(1.0, mix(BRN, "#8A5A34", 0.12))
    draw(p, cup, QBrush(g), sw)
    # 珍珠（裁剪在杯内）
    p.save()
    p.setClipPath(cup)
    for (x, y, r) in ((40, 81, 4.8), (52, 83, 4.8), (63, 80, 4.6), (46, 73, 4.5), (57, 73.5, 4.5), (35, 74, 4.2)):
        p.setPen(pen(OUT, 1.4))
        p.setBrush(col(OUT))
        p.drawEllipse(QPointF(x, y), r, r)
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(BRN, 190))
        p.drawEllipse(QPointF(x - r * 0.32, y - r * 0.32), r * 0.3, r * 0.3)
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(cup)
    # 杯身高光
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 105))
    p.drawRoundedRect(QRectF(29.5, 42, 4.6, 32), 2.3, 2.3)
    # 奶盖 / 杯顶
    dome = QPainterPath()
    dome.moveTo(23, 34)
    dome.cubicTo(23, 15, 77, 15, 77, 34)
    dome.closeSubpath()
    draw(p, dome, vgrad(CRM, 16, 36, 0.55, 0.10, dark_to=BRN), sw)
    arc_pen(p, 38, 27, 12, 10, 105, 55, CRM, 2.8, 210)
    # 杯盖封边
    band = rounded_rect_path(19, 29.5, 62, 9.5, 4.7)
    draw(p, band, vgrad(BLU, 29, 40, 0.35, 0.12), sw * 0.92)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 200))
    p.drawRoundedRect(QRectF(25, 32, 22, 1.8), 0.9, 0.9)


def food_coffee(p, sw):
    # 碟子
    draw(p, ellipse_path(47, 86, 37, 7.2), vgrad(CRM, 78, 94, 0.55, 0.13, dark_to=BRN), sw * 0.92)
    # 杯柄（管状描边）
    handle = QPainterPath()
    handle.moveTo(69, 52)
    handle.cubicTo(89, 48, 91, 72, 67, 70)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, 13.5))
    p.drawPath(handle)
    p.setPen(pen(mix(ORG, "#8A4A1E", 0.08), 7.5))
    p.drawPath(handle)
    # 杯身
    mug = QPainterPath()
    mug.moveTo(18, 38)
    mug.lineTo(72, 38)
    mug.lineTo(72, 72)
    mug.quadTo(72, 86, 57, 86)
    mug.lineTo(33, 86)
    mug.quadTo(18, 86, 18, 72)
    mug.closeSubpath()
    draw(p, mug, vgrad(ORG, 38, 87, 0.3, 0.16), sw)
    # 杯身奶油色环带
    p.save()
    p.setClipPath(mug)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 225))
    p.drawRect(QRectF(18, 67, 54, 7))
    p.setBrush(alpha(PNK, 230))
    p.drawRect(QRectF(18, 74, 54, 3.4))
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(mug)
    # 杯身高光
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 105))
    p.drawRoundedRect(QRectF(24.5, 46, 5, 16), 2.5, 2.5)
    # 杯口与咖啡
    draw(p, ellipse_path(45, 38, 27, 9.6), vgrad(CRM, 28, 48, 0.55, 0.12, dark_to=BRN), sw)
    draw(p, ellipse_path(45, 38.5, 21.5, 6.8),
         vgrad("#7A4A2A", 31, 46, 0.18, 0.25, dark_to=OUT), sw * 0.55)
    # 咖啡拉花小爱心
    draw(p, heart_path(45, 39, 14, 12.5), col(CRM), 0)
    # 蒸汽
    for dx in (-11, 10):
        s = QPainterPath()
        s.moveTo(45 + dx, 23)
        s.cubicTo(45 + dx - 5, 18, 45 + dx + 5, 14, 45 + dx, 8.5)
        p.setPen(pen(mix(BRN, OUT, 0.2), 3.0, 205))
        p.setBrush(Qt.NoBrush)
        p.drawPath(s)


# ---------------------------------------------------------------- 照顾动作 48×48
def care_feed(p, sw):
    # 碗里的粮
    for (x, y, r) in ((35, 43, 10), (51, 38, 12), (67, 43, 10)):
        draw(p, ellipse_path(x, y, r), vgrad(BRN, 26, 54, 0.4, 0.08, dark_to="#9A6A3E"), sw * 0.86)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 110))
    p.drawEllipse(QPointF(46, 34), 4.2, 2.4)
    p.setBrush(alpha(CRM, 95))
    p.drawEllipse(QPointF(31, 39), 3.2, 1.8)
    # 碗身
    bowl = QPainterPath()
    bowl.moveTo(11, 50)
    bowl.lineTo(89, 50)
    bowl.lineTo(89, 55)
    bowl.cubicTo(89, 74, 73, 88, 50, 88)
    bowl.cubicTo(27, 88, 11, 74, 11, 55)
    bowl.closeSubpath()
    draw(p, bowl, vgrad(ORG, 50, 88, 0.3, 0.17), sw)
    p.save()
    p.setClipPath(bowl)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 230))
    p.drawRect(QRectF(10, 64, 80, 9))
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(bowl)
    # 碗沿
    rim = rounded_rect_path(10.5, 44.5, 79, 11, 5.5)
    draw(p, rim, vgrad(mix(ORG, CRM, 0.28), 44, 56, 0.3, 0.1), sw * 0.95)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 140))
    p.drawRoundedRect(QRectF(16, 47.5, 20, 2.4), 1.2, 1.2)
    # 小爱心
    draw(p, heart_path(82, 21, 16, 15), vgrad(RED, 13, 30, 0.34, 0.12), sw * 0.72)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 200))
    p.drawEllipse(QPointF(78.2, 18.4), 1.8, 1.8)


def care_bath(p, sw):
    # 水管
    pipe = QPainterPath()
    pipe.moveTo(13, 11)
    pipe.lineTo(13, 19)
    pipe.quadTo(13, 30, 26, 30)
    pipe.lineTo(42, 30)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, 13.5))
    p.drawPath(pipe)
    p.setPen(pen(BLU, 7.2))
    p.drawPath(pipe)
    # 花洒头
    head_local = QPainterPath()
    head_local.moveTo(-26, -3)
    head_local.cubicTo(-26, -21, 26, -21, 26, -3)
    head_local.lineTo(26, 3)
    head_local.cubicTo(26, 9, -26, 9, -26, 3)
    head_local.closeSubpath()
    t = QTransform()
    t.translate(58, 32)
    t.rotate(18)
    head = t.map(head_local)
    draw(p, head, vgrad(BLU, 14, 42, 0.38, 0.15), sw * 0.95)
    # 出水小孔（一排圆点）
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 200))
    for lx in (-14, -5, 5, 14):
        pt = t.map(QPointF(lx, 3))
        p.drawEllipse(pt, 1.7, 1.7)
    # 水滴
    drops = ((46, 48, 13, 20), (62, 45, 12.5, 19), (78, 51, 11, 17),
             (54, 71, 10.5, 16), (70, 73, 10, 15.5))
    for (x, top, w, h) in drops:
        draw(p, teardrop_path(x, top, w, h),
             vgrad(BLU, top, top + h, 0.48, 0.10), sw * 0.72)
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(CRM, 190))
        p.drawEllipse(QPointF(x - w * 0.16, top + h * 0.62), w * 0.11, w * 0.16)
    # 泡泡
    draw(p, ellipse_path(17, 64, 8.5), vgrad(PNK, 55, 73, 0.55, 0.05, dark_to="#E37AA9"), sw * 0.62)
    arc_pen(p, 17, 64, 5.2, 5.2, 115, 60, CRM, 1.8, 220)


def care_wipe(p, sw):
    # 圆脸
    face = ellipse_path(44, 50, 27)
    draw(p, face, vgrad(YEL, 23, 78, 0.38, 0.08, dark_to="#E8A03A"), sw)
    # 眯眼笑
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, sw * 0.62))
    for cx in (33, 53):
        e = QPainterPath()
        e.moveTo(cx - 6.2, 50)
        e.quadTo(cx, 42.5, cx + 6.2, 50)
        p.drawPath(e)
    # 腮红
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(RED, 105))
    p.drawEllipse(QPointF(26, 59), 5.2, 3.1)
    p.drawEllipse(QPointF(52, 60), 4.4, 2.8)
    # 小嘴
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, sw * 0.5))
    m = QPainterPath()
    m.moveTo(40, 63)
    m.quadTo(44, 68, 48, 63)
    p.drawPath(m)
    # 毛巾（旋转的圆角方块）
    t = QTransform()
    t.translate(67, 64)
    t.rotate(-18)
    cloth = t.map(rounded_rect_path(-18.5, -15.5, 37, 31, 8.5))
    draw(p, cloth, vgrad(BLU, 48, 82, 0.42, 0.13), sw * 0.95)
    # 毛巾织纹
    p.save()
    p.setClipPath(cloth)
    c1 = t.map(rounded_rect_path(-18.5, -15.5, 37, 6.2, 3))
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 235))
    p.drawPath(c1)
    c2 = t.map(rounded_rect_path(-18.5, -7.6, 37, 2.6, 1.3))
    p.setBrush(alpha(CRM, 170))
    p.drawPath(c2)
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(cloth)
    # 闪光
    draw(p, sparkle_path(81, 22, 9.2), vgrad(YEL, 11, 32, 0.45, 0.05), sw * 0.6)
    p.setPen(Qt.NoPen)
    p.setBrush(col(PNK))
    p.drawEllipse(QPointF(69, 12), 2.4, 2.4)
    p.setBrush(col(BLU))
    p.drawEllipse(QPointF(89, 36), 2.2, 2.2)


def care_play(p, sw):
    cx, cy, r = 48, 54, 32
    ball = ellipse_path(cx, cy, r)
    draw(p, ball, vgrad(CRM, 22, 88, 0.55, 0.12, dark_to=BRN), sw)
    p.save()
    p.setClipPath(ball)
    colors = (PNK, YEL, BLU, PNK, YEL, BLU)
    for i, c in enumerate(colors):
        start = -90 + i * 60
        wedge = QPainterPath()
        wedge.moveTo(cx, cy)
        rect = QRectF(cx - r - 2, cy - r - 2, (r + 2) * 2, (r + 2) * 2)
        wedge.arcTo(rect, start, 60)
        wedge.closeSubpath()
        draw(p, wedge, vgrad(c, cy - r, cy + r, 0.3, 0.14), 0)
        # 扇形渐变裁切在圆内
    # 面板分隔线
    p.setPen(pen(CRM, 3.4))
    for i in range(6):
        ang = math.radians(-90 + i * 60)
        p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(ang) * (r + 2), cy + math.sin(ang) * (r + 2)))
    # 高光
    arc_pen(p, cx, cy, r * 0.7, r * 0.7, 108, 52, CRM, 3.4, 205)
    p.restore()
    # 球心与轮廓
    draw(p, ellipse_path(cx, cy, 5.2), col(CRM), sw * 0.55)
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(ball)
    # 闪光
    draw(p, sparkle_path(81, 22, 9.2), vgrad(YEL, 11, 32, 0.45, 0.05), sw * 0.6)
    p.setPen(Qt.NoPen)
    p.setBrush(col(RED))
    p.drawEllipse(QPointF(22, 17), 2.8, 2.8)
    p.setBrush(col(BLU))
    p.drawEllipse(QPointF(88, 40), 2.2, 2.2)


def care_sleep(p, sw):
    outer = ellipse_path(46, 52, 33)
    inner = ellipse_path(63, 42, 27)
    cres = outer.subtracted(inner)
    draw(p, cres, vgrad(YEL, 20, 86, 0.4, 0.12, dark_to="#E8923F"), sw)
    # 睡脸
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, sw * 0.55))
    eye = QPainterPath()
    eye.moveTo(31, 53)
    eye.quadTo(37, 59, 43, 53)
    p.drawPath(eye)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(RED, 110))
    p.drawEllipse(QPointF(29, 63), 4.2, 2.6)
    # 星星
    draw(p, sparkle_path(81, 26, 10.5), vgrad(YEL, 14, 38, 0.45, 0.05), sw * 0.62)
    draw(p, sparkle_path(64, 14, 5.8), vgrad(PNK, 8, 21, 0.4, 0.05), sw * 0.5)
    p.setPen(Qt.NoPen)
    p.setBrush(col(BLU))
    p.drawEllipse(QPointF(89, 45), 2.8, 2.8)


def care_status(p, sw):
    # 放大镜手柄
    handle = QPainterPath()
    handle.moveTo(63, 63)
    handle.lineTo(84, 84)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, 18))
    p.drawPath(handle)
    p.setPen(pen(BRN, 9.5))
    p.drawPath(handle)
    # 镜片
    lens = ellipse_path(42, 42, 27.5)
    rg = QRadialGradient(QPointF(33, 32), 42)
    rg.setColorAt(0.0, QColor(255, 255, 255, 245))
    rg.setColorAt(0.55, QColor(214, 238, 250, 240))
    rg.setColorAt(1.0, QColor(151, 208, 242, 240))
    draw(p, lens, QBrush(rg), sw * 1.05)
    # 镜片高光
    arc_pen(p, 42, 42, 21.5, 21.5, 192, 52, CRM, 3.0, 235)
    # 爱心
    draw(p, heart_path(42, 42.5, 27, 25), vgrad(RED, 29, 56, 0.34, 0.12), sw * 0.72)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 210))
    p.drawEllipse(QPointF(36.4, 37.6), 2.2, 2.2)


# ---------------------------------------------------------------- 状态条 32×32
def status_hunger(p, sw):
    mound = ellipse_path(50, 52, 34, 19)
    mound = mound.united(ellipse_path(33, 50, 15, 15))
    mound = mound.united(ellipse_path(50, 42, 19, 18))
    mound = mound.united(ellipse_path(67, 50, 15, 15))
    draw(p, mound, vgrad(CRM, 24, 70, 0.6, 0.12, dark_to=BRN), sw)
    # 米粒纹
    p.setPen(pen(mix(BRN, OUT, 0.25), 3.4, 200))
    for (x, y) in ((35, 40), (50, 34), (65, 40)):
        a = QPainterPath()
        a.moveTo(x - 4, y)
        a.quadTo(x, y + 3.4, x + 4, y)
        p.drawPath(a)
    # 碗
    bowl = QPainterPath()
    bowl.moveTo(11, 52)
    bowl.lineTo(89, 52)
    bowl.lineTo(89, 56)
    bowl.cubicTo(89, 76, 72, 89.5, 50, 89.5)
    bowl.cubicTo(28, 89.5, 11, 76, 11, 56)
    bowl.closeSubpath()
    draw(p, bowl, vgrad(ORG, 52, 90, 0.32, 0.16), sw)
    # 碗沿
    rim = rounded_rect_path(9.5, 47.5, 81, 11, 5.5)
    draw(p, rim, vgrad(mix(ORG, CRM, 0.3), 47, 59, 0.3, 0.1), sw * 0.9)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 165))
    p.drawRoundedRect(QRectF(19, 50.8, 22, 3.2), 1.6, 1.6)


def status_clean(p, sw):
    drop = teardrop_path(50, 10, 70, 80)
    draw(p, drop, vgrad(BLU, 20, 92, 0.48, 0.12), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 225))
    hl = QTransform()
    hl.translate(33.5, 57)
    hl.rotate(12)
    p.drawPath(hl.map(ellipse_path(0, 0, 4.0, 10.0)))
    p.setBrush(alpha(CRM, 210))
    p.drawEllipse(QPointF(59, 31), 4.8, 4.8)


def status_mood(p, sw):
    face = ellipse_path(50, 50, 37.5)
    draw(p, face, vgrad(YEL, 12, 88, 0.45, 0.06, dark_to="#F2A24B"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(col(OUT))
    p.drawEllipse(QPointF(35, 43), 4.8, 6.2)
    p.drawEllipse(QPointF(65, 43), 4.8, 6.2)
    p.setBrush(col(CRM))
    p.drawEllipse(QPointF(33.6, 40.8), 1.8, 1.8)
    p.drawEllipse(QPointF(63.6, 40.8), 1.8, 1.8)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, sw * 0.78))
    smile = QPainterPath()
    smile.moveTo(33, 60)
    smile.quadTo(50, 80, 67, 60)
    p.drawPath(smile)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(RED, 95))
    p.drawEllipse(QPointF(24, 61), 6.0, 3.6)
    p.drawEllipse(QPointF(76, 61), 6.0, 3.6)


def status_energy(p, sw):
    bolt = rounded_polygon([(61, 7), (21, 57), (43, 57), (37, 93), (81, 40), (57, 40)], 3.0)
    draw(p, bolt, vgrad(YEL, 8, 92, 0.46, 0.10, dark_to=ORG), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 140))
    hl = QPainterPath()
    hl.moveTo(52, 22)
    hl.lineTo(35, 49)
    hl.lineTo(42, 49)
    hl.lineTo(54, 30)
    hl.closeSubpath()
    p.drawPath(hl)


def status_bond(p, sw):
    h = heart_path(50, 50.5, 78, 79)
    draw(p, h, vgrad(RED, 10, 92, 0.36, 0.14, dark_to="#B83A50"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 205))
    hl = QTransform()
    hl.translate(33, 33)
    hl.rotate(-36)
    p.drawPath(hl.map(ellipse_path(0, 0, 8.5, 4.2)))


# ---------------------------------------------------------------- 头顶徽章 64×64
def badge_base(p, sw, ring, dark):
    draw(p, ellipse_path(50, 50, 41), vgrad(ring, 8, 92, 0.32, 0.14, dark_to=dark), sw)
    draw(p, ellipse_path(50, 50, 32.5), vgrad(CRM, 18, 82, 0.55, 0.10, dark_to="#E3CFAF"), sw)


def badge_hungry(p, sw):
    badge_base(p, sw, ORG, "#C97A2E")
    aw = sw * 0.82
    # 鱼尾
    tail = QPainterPath()
    tail.moveTo(62, 52)
    tail.quadTo(70, 44, 77, 38)
    tail.quadTo(74, 45, 74, 52)
    tail.quadTo(74, 59, 77, 66)
    tail.quadTo(70, 60, 62, 52)
    tail.closeSubpath()
    draw(p, tail, vgrad(BRN, 38, 66, 0.25, 0.15), aw)
    # 鱼身
    draw(p, ellipse_path(46, 52, 19.5, 12.8), vgrad(ORG, 39, 65, 0.38, 0.08, dark_to="#D9813A"), aw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 120))
    hl = QTransform()
    hl.translate(40, 46)
    hl.rotate(-22)
    p.drawPath(hl.map(ellipse_path(0, 0, 8, 3)))
    p.setPen(Qt.NoPen)
    p.setBrush(col(OUT))
    p.drawEllipse(QPointF(37, 49.5), 2.8, 2.8)
    p.setBrush(col(CRM))
    p.drawEllipse(QPointF(36, 48.4), 1.0, 1.0)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, 2.4))
    gill = QPainterPath()
    gill.moveTo(44, 46)
    gill.quadTo(47, 52, 44, 58)
    p.drawPath(gill)
    # 馋水滴
    drop = teardrop_path(68, 58, 7.5, 11)
    draw(p, drop, vgrad(BLU, 58, 69, 0.45, 0.08), 2.2)


def badge_dirty(p, sw):
    badge_base(p, sw, BLU, "#3E85C2")
    aw = sw * 0.8
    # 臭气波浪
    for dx in (38, 60):
        s = QPainterPath()
        s.moveTo(dx, 46)
        s.quadTo(dx - 6, 39.5, dx, 34.5)
        s.quadTo(dx + 6, 29.5, dx, 24)
        p.setPen(pen(mix(GRN, "#3F7F4A", 0.22), 5.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(s)
    # 泥巴团
    mud = ellipse_path(50, 60, 16, 10)
    mud = mud.united(ellipse_path(35, 58, 7.5))
    mud = mud.united(ellipse_path(65, 58, 7.5))
    mud = mud.united(ellipse_path(50, 51, 10))
    draw(p, mud, vgrad(BRN, 42, 72, 0.22, 0.22, dark_to="#7A4A26"), aw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 110))
    p.drawEllipse(QPointF(42, 52), 4.2, 2.4)
    # 溅出的泥点
    for (x, y, r) in ((24, 69, 3.2), (75, 68, 2.8), (77, 59, 2.0), (24, 59, 2.0)):
        draw(p, ellipse_path(x, y, r), col(mix(BRN, "#8A5A34", 0.15)), 2.0)


def badge_sleepy(p, sw):
    badge_base(p, sw, PUR, "#7659BD")
    aw = sw * 0.82
    outer = ellipse_path(44, 55, 21.5)
    inner = ellipse_path(57, 47, 18)
    cres = outer.subtracted(inner)
    draw(p, cres, vgrad(YEL, 33, 78, 0.42, 0.10, dark_to="#E8923F"), aw)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, 3.0))
    eye = QPainterPath()
    eye.moveTo(28.5, 56)
    eye.quadTo(34, 61.5, 39.5, 56)
    p.drawPath(eye)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(RED, 120))
    p.drawEllipse(QPointF(27.5, 65), 3.6, 2.3)
    draw(p, sparkle_path(66, 33, 6.2), vgrad(YEL, 26, 40, 0.45, 0.05), 2.6)
    draw(p, sparkle_path(55, 24, 4.2), vgrad(PNK, 19, 29, 0.4, 0.05), 2.0)


def badge_happy(p, sw):
    badge_base(p, sw, PNK, "#D9719F")
    aw = sw * 0.82
    face = ellipse_path(50, 52, 23)
    draw(p, face, vgrad(YEL, 28, 76, 0.42, 0.08, dark_to="#F2A24B"), aw)
    # 弯弯眼
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(OUT, 3.6))
    for cx in (39.5, 60.5):
        e = QPainterPath()
        e.moveTo(cx - 5.4, 49)
        e.quadTo(cx, 41, cx + 5.4, 49)
        p.drawPath(e)
    # 腮红
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(RED, 115))
    p.drawEllipse(QPointF(31.5, 57), 4.2, 2.7)
    p.drawEllipse(QPointF(68.5, 57), 4.2, 2.7)
    # 张嘴笑
    mouth = QPainterPath()
    mouth.moveTo(38, 57.5)
    mouth.quadTo(50, 76, 62, 57.5)
    mouth.closeSubpath()
    draw(p, mouth, mix(RED, OUT, 0.42), 3.4)
    p.save()
    p.setClipPath(mouth)
    p.setPen(Qt.NoPen)
    p.setBrush(col(PNK))
    p.drawEllipse(QPointF(50, 69), 7.2, 5.0)
    p.restore()
    p.setPen(pen(OUT, 3.4))
    p.setBrush(Qt.NoBrush)
    p.drawPath(mouth)


def badge_clean(p, sw):
    badge_base(p, sw, GRN, "#5BA867")
    # 大泡泡
    r = 16.5
    rg = QRadialGradient(QPointF(38, 49), 25)
    rg.setColorAt(0.0, QColor(255, 255, 255, 250))
    rg.setColorAt(0.55, QColor(203, 234, 250, 235))
    rg.setColorAt(1.0, QColor(141, 203, 242, 235))
    draw(p, ellipse_path(44, 57, r), QBrush(rg), 4.2)
    arc_pen(p, 44, 57, 11, 11, 112, 56, CRM, 3.0, 240)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 215))
    p.drawEllipse(QPointF(53.2, 66.2), 1.9, 1.9)
    # 小泡泡
    draw(p, ellipse_path(67, 40, 9.6),
         QBrush(lgrad(alpha(CRM, 250), alpha(mix(PNK, CRM, 0.3), 235), 60, 32, 74, 48)), 3.4)
    arc_pen(p, 67, 40, 5.4, 5.4, 112, 60, CRM, 2.2, 235)
    draw(p, ellipse_path(66, 68, 6.0),
         QBrush(lgrad(alpha(CRM, 250), alpha(mix(YEL, CRM, 0.35), 235), 60, 63, 72, 74)), 3.0)
    # 闪光
    draw(p, sparkle_path(32, 34, 6.4), vgrad(YEL, 25, 43, 0.45, 0.05), 2.6)
    p.setPen(Qt.NoPen)
    p.setBrush(col(BLU))
    p.drawEllipse(QPointF(72, 60), 2.2, 2.2)
    p.setBrush(col(PNK))
    p.drawEllipse(QPointF(23, 50), 2.2, 2.2)


# ---------------------------------------------------------------- 洗澡泡泡 256×256 序列帧
BUBBLE_FRAMES = 6


def bubble_frame(p, t, sw):
    phase = 2 * math.pi * t / BUBBLE_FRAMES
    cx = 50 + 1.2 * math.sin(phase)
    cy = 50 + 2.6 * math.sin(phase)
    R = 29.0 + 1.2 * math.sin(phase * 2 + 0.7)
    rx = R * (1 + 0.03 * math.sin(phase))
    ry = R * (1 - 0.03 * math.sin(phase))

    # 背景微光星屑（闪烁）
    sparkles = ((13, 19, 6.2, YEL, 0.0), (87, 23, 5.6, PNK, 2.1), (14, 82, 5.4, BLU, 4.2))
    for (sx, sy, ro, c, off) in sparkles:
        k = 0.34 + 0.66 * (0.5 + 0.5 * math.sin(phase + off))
        draw(p, sparkle_path(sx, sy, ro * k, 0.3), vgrad(c, sy - ro, sy + ro, 0.4, 0.05), 1.05)
    for (dx, dy, r, off) in ((9, 52, 1.2, 1.0), (92, 70, 1.0, 3.0), (24, 92, 1.1, 5.0)):
        k = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(phase + off))
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(PUR, int(190 * k)))
        p.drawEllipse(QPointF(dx, dy), r * k, r * k)

    # 环绕的小泡泡
    minis = ((40.5, 5.2, PNK, 0.0), (41.0, 3.6, YEL, 2.094), (39.6, 4.4, PUR, 4.189))
    for (d, r, tint, off) in minis:
        a = phase + off
        mx = 50 + d * math.cos(a)
        my = 50 + d * 0.95 * math.sin(a) + 1.2 * math.sin(phase)
        rg = QRadialGradient(QPointF(mx - r * 0.3, my - r * 0.35), r * 1.5)
        rg.setColorAt(0.0, alpha(CRM, 240))
        rg.setColorAt(0.55, alpha(mix(tint, CRM, 0.45), 200))
        rg.setColorAt(1.0, alpha(tint, 190))
        p.setPen(pen(OUT, 1.05, 225))
        p.setBrush(QBrush(rg))
        p.drawEllipse(QPointF(mx, my), r, r)
        p.setPen(pen(CRM, 0.85, 230))
        p.setBrush(Qt.NoBrush)
        rect = QRectF(mx - r * 0.62, my - r * 0.62, r * 1.24, r * 1.24)
        arc = QPainterPath()
        arc.arcMoveTo(rect, 112)
        arc.arcTo(rect, 112, 62)
        p.drawPath(arc)

    # 主泡泡：半透明球体
    rg = QRadialGradient(QPointF(cx - rx * 0.25, cy - ry * 0.3), R * 1.45)
    rg.setColorAt(0.0, QColor(255, 255, 255, 34))
    rg.setColorAt(0.55, QColor(204, 234, 250, 52))
    rg.setColorAt(0.86, QColor(150, 208, 244, 105))
    rg.setColorAt(1.0, QColor(120, 190, 235, 175))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(rg))
    p.drawEllipse(QPointF(cx, cy), rx, ry)

    # 暗色外描边（统一风格）
    p.setPen(pen(OUT, sw, 235))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), rx, ry)

    # 彩虹膜边缘
    cg = QConicalGradient(QPointF(cx, cy), math.degrees(phase) * 0.5)
    for pos, c in ((0.0, PNK), (0.2, YEL), (0.4, GRN), (0.6, BLU), (0.8, PUR), (1.0, PNK)):
        cg.setColorAt(pos, alpha(c, 240))
    ring_pen = QPen(QBrush(cg), 2.0)
    ring_pen.setCapStyle(Qt.RoundCap)
    p.setPen(ring_pen)
    p.setBrush(Qt.NoBrush)
    inset = 2.4
    p.drawEllipse(QPointF(cx, cy), rx - inset, ry - inset)

    # 内圈细高光
    p.setPen(pen(CRM, 0.8, 95))
    p.drawEllipse(QPointF(cx, cy), rx - 4.6, ry - 4.6)

    # 左上新月高光
    hl_shift = 1.2 * math.sin(phase - 0.5)
    hrx, hry = rx - 5.4, ry - 5.4
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(CRM, 3.2, 242))
    rect = QRectF(cx - hrx, cy - hry, hrx * 2, hry * 2)
    arc = QPainterPath()
    arc.arcMoveTo(rect, 108 + hl_shift * 3)
    arc.arcTo(rect, 108 + hl_shift * 3, 58)
    p.drawPath(arc)

    # 右下反光小弧
    p.setPen(pen(CRM, 1.5, 150))
    irx, iry = rx - 5.8, ry - 5.8
    rect2 = QRectF(cx - irx, cy - iry, irx * 2, iry * 2)
    arc2 = QPainterPath()
    arc2.arcMoveTo(rect2, 300)
    arc2.arcTo(rect2, 300, 30)
    p.drawPath(arc2)

    # 右下高光圆点
    px = cx + rx * 0.52
    py = cy + ry * 0.54
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 225))
    p.drawEllipse(QPointF(px, py), 1.9, 1.9)
    p.setBrush(alpha(CRM, 150))
    p.drawEllipse(QPointF(px + 3.6, py + 2.4), 1.0, 1.0)

    # 泡泡内部柔和光斑
    bx = cx - rx * 0.32 + 2.0 * math.sin(phase + 1.2)
    by = cy - ry * 0.34 + 1.4 * math.cos(phase)
    p.setBrush(alpha(CRM, 55))
    p.drawEllipse(QPointF(bx, by), rx * 0.24, ry * 0.16)


# ---------------------------------------------------------------- 庆祝粒子
def particle_heart(p, sw):
    draw(p, heart_path(50, 50.5, 80, 79), vgrad(RED, 8, 93, 0.36, 0.14, dark_to="#B83A50"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 215))
    hl = QTransform()
    hl.translate(34.5, 33)
    hl.rotate(-38)
    p.drawPath(hl.map(ellipse_path(0, 0, 9.2, 4.8)))


def particle_star(p, sw):
    draw(p, star_path(50, 51.5, 41, 19.8), vgrad(YEL, 8, 92, 0.48, 0.08, dark_to=ORG), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 190))
    hl = QTransform()
    hl.translate(42, 38)
    hl.rotate(-30)
    p.drawPath(hl.map(ellipse_path(0, 0, 6.0, 3.0)))


def particle_confetti(p, sw):
    t = QTransform()
    t.translate(50, 50)
    t.rotate(-28)
    shape = t.map(rounded_rect_path(-33, -14.5, 66, 29, 8.5))
    draw(p, shape, lgrad(mix(PUR, CRM, 0.18), mix(PNK, CRM, 0.05), 18, 68, 82, 32), sw)
    p.save()
    p.setClipPath(shape)
    p.setPen(pen(CRM, 3.4, 165))
    p.drawLine(t.map(QPointF(-20, -8.8)), t.map(QPointF(10, -8.8)))
    p.setPen(pen(alpha(OUT, 70), 2.2))
    p.drawLine(t.map(QPointF(-22, 6.0)), t.map(QPointF(20, 6.0)))
    p.restore()
    p.setPen(pen(OUT, sw))
    p.setBrush(Qt.NoBrush)
    p.drawPath(shape)


# ---------------------------------------------------------------- 亲密度徽章 96×96
def level_base(p, sw, ring, dark):
    draw(p, ellipse_path(50, 50, 43), vgrad(ring, 5, 95, 0.34, 0.14, dark_to=dark), sw)
    draw(p, ellipse_path(50, 50, 34.5), vgrad(CRM, 15, 85, 0.55, 0.10, dark_to="#E3CFAF"), sw)


def level_1(p, sw):
    level_base(p, sw, BRN, "#9C6A3E")
    draw(p, heart_path(50, 52, 38, 37), vgrad(PNK, 33, 71, 0.42, 0.10, dark_to="#DB7BA8"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 205))
    hl = QTransform()
    hl.translate(42, 43)
    hl.rotate(-36)
    p.drawPath(hl.map(ellipse_path(0, 0, 5.6, 2.9)))


def level_2(p, sw):
    level_base(p, sw, ORG, "#C97A2E")
    draw(p, heart_path(42, 55, 36, 35), vgrad(RED, 37, 73, 0.34, 0.12, dark_to="#B83A50"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 205))
    hl = QTransform()
    hl.translate(37, 48)
    hl.rotate(-36)
    p.drawPath(hl.map(ellipse_path(0, 0, 4.5, 2.3)))
    draw(p, heart_path(64, 42, 24, 23.5), vgrad(PNK, 30, 54, 0.42, 0.10, dark_to="#DB7BA8"), sw * 0.9)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 205))
    hl2 = QTransform()
    hl2.translate(59, 37)
    hl2.rotate(-36)
    p.drawPath(hl2.map(ellipse_path(0, 0, 3.0, 1.6)))


def level_3(p, sw):
    level_base(p, sw, YEL, "#D9A93C")
    # 顶星
    draw(p, sparkle_path(50, 26, 6.4), vgrad(YEL, 19, 33, 0.45, 0.05), 3.0)
    # 两侧小爱心
    draw(p, heart_path(32, 47, 22, 21.5), vgrad(PNK, 36, 58, 0.42, 0.10, dark_to="#DB7BA8"), sw * 0.88)
    draw(p, heart_path(68, 47, 22, 21.5), vgrad(ORG, 36, 58, 0.38, 0.10, dark_to="#D9813A"), sw * 0.88)
    # 中央大爱心
    draw(p, heart_path(50, 58, 38, 36.5), vgrad(RED, 40, 77, 0.34, 0.12, dark_to="#B83A50"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 210))
    hl = QTransform()
    hl.translate(43, 51)
    hl.rotate(-36)
    p.drawPath(hl.map(ellipse_path(0, 0, 5.0, 2.6)))


def level_4(p, sw):
    level_base(p, sw, PNK, "#D9719F")
    aw = sw * 0.95
    # 噜噜耳朵
    draw(p, ellipse_path(35, 31, 6.6), vgrad(ORG, 24, 39, 0.32, 0.10, dark_to="#D9813A"), aw)
    draw(p, ellipse_path(65, 31, 6.6), vgrad(ORG, 24, 39, 0.32, 0.10, dark_to="#D9813A"), aw)
    # 噜噜脑袋
    draw(p, ellipse_path(50, 43, 21, 14.5), vgrad(YEL, 28, 58, 0.4, 0.08, dark_to="#E8A03A"), aw)
    # 大嘴巴
    draw(p, ellipse_path(50, 47, 12, 7.6), vgrad(ORG, 39, 55, 0.28, 0.10, dark_to="#D9813A"), sw * 0.78)
    # 眼睛
    p.setPen(Qt.NoPen)
    p.setBrush(col(OUT))
    p.drawEllipse(QPointF(41, 38), 2.6, 2.6)
    p.drawEllipse(QPointF(59, 38), 2.6, 2.6)
    # 腮红
    p.setBrush(alpha(RED, 110))
    p.drawEllipse(QPointF(34.5, 44.5), 3.6, 2.2)
    p.drawEllipse(QPointF(65.5, 44.5), 3.6, 2.2)
    # 怀抱的爱心
    draw(p, heart_path(50, 64, 37, 35), vgrad(RED, 46, 82, 0.34, 0.12, dark_to="#B83A50"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 210))
    hl = QTransform()
    hl.translate(43, 57)
    hl.rotate(-36)
    p.drawPath(hl.map(ellipse_path(0, 0, 4.6, 2.4)))


def level_5(p, sw):
    level_base(p, sw, PUR, "#7659BD")
    # 大爱心
    draw(p, heart_path(50, 62, 44, 41.5), vgrad(RED, 42, 82, 0.34, 0.14, dark_to="#B83A50"), sw)
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(CRM, 210))
    hl = QTransform()
    hl.translate(38, 55)
    hl.rotate(-36)
    p.drawPath(hl.map(ellipse_path(0, 0, 5.6, 2.9)))
    # 皇冠
    crown = rounded_polygon([(34, 47), (31, 28), (41, 36), (50, 22), (59, 36), (69, 28), (66, 47)], 2.4)
    draw(p, crown, vgrad(YEL, 22, 48, 0.46, 0.08, dark_to=ORG), sw * 0.95)
    # 宝石
    p.setPen(pen(OUT, 1.6))
    p.setBrush(col(PNK))
    p.drawEllipse(QPointF(50, 37.5), 3.4, 3.4)
    p.setBrush(col(BLU))
    p.drawEllipse(QPointF(40.5, 39.5), 2.4, 2.4)
    p.drawEllipse(QPointF(59.5, 39.5), 2.4, 2.4)
    # 两侧闪光
    draw(p, sparkle_path(29, 36, 5.6), vgrad(YEL, 30, 42, 0.45, 0.05), 2.8)
    draw(p, sparkle_path(71, 36, 5.6), vgrad(YEL, 30, 42, 0.45, 0.05), 2.8)


# ---------------------------------------------------------------- 清单与渲染
ASSETS = [
    # (文件名, 尺寸, 描边设计宽度, 绘制函数)
    ("food_fish.png", 96, 4.2, food_fish),
    ("food_riceball.png", 96, 4.2, food_riceball),
    ("food_cake.png", 96, 4.2, food_cake),
    ("food_icecream.png", 96, 4.2, food_icecream),
    ("food_milktea.png", 96, 4.2, food_milktea),
    ("food_coffee.png", 96, 4.2, food_coffee),
    ("care_feed.png", 48, 6.4, care_feed),
    ("care_bath.png", 48, 6.4, care_bath),
    ("care_wipe.png", 48, 6.4, care_wipe),
    ("care_play.png", 48, 6.4, care_play),
    ("care_sleep.png", 48, 6.4, care_sleep),
    ("care_status.png", 48, 6.4, care_status),
    ("status_hunger.png", 32, 8.6, status_hunger),
    ("status_clean.png", 32, 8.6, status_clean),
    ("status_mood.png", 32, 8.6, status_mood),
    ("status_energy.png", 32, 8.6, status_energy),
    ("status_bond.png", 32, 8.6, status_bond),
    ("badge_hungry.png", 64, 5.4, badge_hungry),
    ("badge_dirty.png", 64, 5.4, badge_dirty),
    ("badge_sleepy.png", 64, 5.4, badge_sleepy),
    ("badge_happy.png", 64, 5.4, badge_happy),
    ("badge_clean.png", 64, 5.4, badge_clean),
    ("particle_heart.png", 32, 8.4, particle_heart),
    ("particle_star.png", 32, 8.4, particle_star),
    ("particle_confetti.png", 24, 9.4, particle_confetti),
    ("level_1.png", 96, 4.2, level_1),
    ("level_2.png", 96, 4.2, level_2),
    ("level_3.png", 96, 4.2, level_3),
    ("level_4.png", 96, 4.2, level_4),
    ("level_5.png", 96, 4.2, level_5),
]


def render_asset(name, size, sw, fn, extra=None):
    big = size * SS
    img = QImage(big, big, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.scale(big / 100.0, big / 100.0)
    if extra is None:
        fn(p, sw)
    else:
        fn(p, extra, sw)
    p.end()

    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "raw.png")
        img.save(tmp, "PNG")
        im = Image.open(tmp).convert("RGBA")
        # 预乘 alpha 后再缩放，避免透明边缘发黑
        prem = im.convert("RGBa")
        prem = prem.resize((size, size), Image.Resampling.LANCZOS)
        out = prem.convert("RGBA")
        # 清除 LANCZOS 负瓣产生的极低 alpha 振铃，保证边缘像素完全透明
        r, g, b, a = out.split()
        a = a.point(lambda v: 0 if v < 8 else v)
        out = Image.merge("RGBA", (r, g, b, a))
        dst = OUT_DIR / name
        out.save(dst, "PNG", optimize=True)
    return dst


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, size, sw, fn in ASSETS:
        render_asset(name, size, sw, fn)
    for i in range(BUBBLE_FRAMES):
        render_asset(f"bubble_{i + 1:02d}.png", 256, 1.05, bubble_frame, extra=i)
    print(f"generated {len(ASSETS) + BUBBLE_FRAMES} files -> {OUT_DIR}")


if __name__ == "__main__":
    main()