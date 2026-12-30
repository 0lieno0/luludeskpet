"""恶作剧装扮覆盖层的矢量绘制（墨镜 / 圣诞帽 / 告示牌）。

风格与 assets/care/ 养成素材一致：深棕描边 #3B271C、暖色主色板、
圆润扁平插画 + 柔和渐变。全部用 QPainter 在 0~1 设计坐标内绘制，
随桌宠窗口尺寸等比缩放。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QTransform,
)

OUTLINE = "#3B271C"
RED = "#E05A5A"
ORG = "#F2A24B"
YEL = "#F5CF5B"
BLU = "#5BA8E0"
PNK = "#F49AC1"
BRN = "#C68B59"
CRM = "#FFFDF8"

# 设计坐标尺寸（与预览图一致的 240 宽设计稿）
_SUN_W, _SUN_H = 210.0, 82.0
_SANTA_W, _SANTA_H = 240.0, 140.0
_SIGN_W, _SIGN_H = 240.0, 130.0


class PrankAnchors:
    """覆盖层在形象显示矩形内的比例锚点。"""

    def __init__(self, face_x: float, eye_y: float, hat_base_y: float, chest_y: float):
        self.face_x = face_x
        self.eye_y = eye_y
        self.hat_base_y = hat_base_y
        self.chest_y = chest_y


# 默认摩托噜噜（qq_lulu_12.gif 450×450）：按实际眼睛/头顶/胸口位置校准
SCOOTER_ANCHORS = PrankAnchors(face_x=0.56, eye_y=140.0 / 450.0, hat_base_y=131.0 / 450.0, chest_y=332.0 / 450.0)
# 其余居中站立的形象：沿用居中的比例，避免旧形象错位
DEFAULT_ANCHORS = PrankAnchors(face_x=0.50, eye_y=0.40, hat_base_y=0.28, chest_y=0.61)

# 覆盖层占显示矩形的宽度比例
SUN_W_RATIO = 204.0 / 450.0
SANTA_W_RATIO = 220.0 / 450.0
SIGN_W_RATIO = 258.0 / 450.0


def _col(c) -> QColor:
    return QColor(c) if isinstance(c, str) else QColor(c)


def _mix(c1, c2, t: float) -> QColor:
    a, b = _col(c1), _col(c2)
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def _alpha(c, a: int) -> QColor:
    q = _col(c)
    q.setAlpha(a)
    return q


def _pen(color, width: float, a: int = 255) -> QPen:
    return QPen(_alpha(color, a), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def _vgrad(base, y1: float, y2: float, light: float = 0.25, dark: float = 0.12,
           light_to: str = "#FFFDF8", dark_to: str = "#7A4526") -> QBrush:
    g = QLinearGradient(QPointF(0, y1), QPointF(0, y2))
    g.setColorAt(0.0, _mix(base, light_to, light))
    g.setColorAt(1.0, _mix(base, dark_to, dark))
    return QBrush(g)


def _draw(p: QPainter, path: QPainterPath, brush, width: float = 0.0, outline: str = OUTLINE) -> None:
    if width > 0:
        p.setPen(_pen(outline, width))
    else:
        p.setPen(Qt.NoPen)
    p.setBrush(brush if isinstance(brush, QBrush) else QBrush(_col(brush)))
    p.drawPath(path)


def _ellipse(cx: float, cy: float, rx: float, ry: float | None = None) -> QPainterPath:
    ry = rx if ry is None else ry
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), rx, ry)
    return path


def _rrect(x: float, y: float, w: float, h: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _star(cx: float, cy: float, ro: float, ri: float, n: int = 5, rot: float = -90.0) -> QPainterPath:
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


def _sparkle(cx: float, cy: float, ro: float, ratio: float = 0.3) -> QPainterPath:
    return _star(cx, cy, ro, ro * ratio, 4, -90.0)


# ---------------------------------------------------------------- 静态路径（只构建一次）
_SUN_OUTERS = (_rrect(6, 8, 96, 68, 26), _rrect(108, 8, 96, 68, 26))
_SUN_INNERS = (_rrect(14.5, 16.5, 79, 51, 19), _rrect(116.5, 16.5, 79, 51, 19))
_SUN_BRIDGE = QPainterPath()
_SUN_BRIDGE.moveTo(98, 40)
_SUN_BRIDGE.quadTo(105, 27, 112, 40)
_SUN_SPARKLES = (_sparkle(68, 32, 9.2), _sparkle(170, 32, 9.2))

_SANTA_CONE = QPainterPath()
_SANTA_CONE.moveTo(44, 118)
_SANTA_CONE.cubicTo(34, 78, 62, 30, 112, 21)
_SANTA_CONE.cubicTo(156, 14, 195, 33, 209, 64)
_SANTA_CONE.cubicTo(195, 58, 180, 64, 174, 79)
_SANTA_CONE.cubicTo(166, 96, 163, 108, 161, 118)
_SANTA_CONE.closeSubpath()

_SANTA_HL = QPainterPath()
_SANTA_HL.moveTo(76, 76)
_SANTA_HL.cubicTo(78, 54, 95, 39, 120, 33)

_SANTA_CREASE = QPainterPath()
_SANTA_CREASE.moveTo(136, 112)
_SANTA_CREASE.cubicTo(146, 96, 153, 82, 158, 68)


def _build_santa_brim() -> QPainterPath:
    brim = _rrect(14, 102, 212, 30, 15)
    bumps = (
        (30, 99, 12), (54, 94, 14), (80, 91, 13), (106, 90, 14),
        (132, 91, 13), (158, 92, 13), (182, 95, 12), (206, 99, 11),
        (38, 129, 8), (72, 131, 8.5), (108, 131, 9), (144, 130, 8.5),
        (180, 129, 8.5), (212, 126, 8.5),
    )
    for bx, by, br in bumps:
        brim = brim.united(_ellipse(bx, by, br))
    return brim


def _build_santa_pom() -> QPainterPath:
    px, py, pr = 207.0, 67.0, 17.5
    pom = _ellipse(px, py, pr)
    for ox, oy, k in ((0, 0, 1.0), (-0.62, -0.14, 0.66), (0.55, -0.26, 0.66),
                      (-0.34, 0.54, 0.62), (0.4, 0.5, 0.62), (0.02, -0.6, 0.6)):
        pom = pom.united(_ellipse(px + ox * pr, py + oy * pr, pr * k))
    return pom


_SANTA_BRIM = _build_santa_brim()
_SANTA_POM = _build_santa_pom()
_SANTA_BRIM_ARCS = ((62, 108, 7), (112, 104, 7), (160, 107, 6.5))

_SIGN_EARS = (_ellipse(98, 10, 10.5), _ellipse(142, 10, 10.5))
_SIGN_HEAD = _ellipse(120, 22, 26, 20)
_SIGN_BOARD = _rrect(4, 30, 232, 98, 17)
_SIGN_PANEL = _rrect(19, 45, 202, 68, 10)
_SIGN_PLATE_HL = QPainterPath()
_SIGN_PLATE_HL.moveTo(31, 51.5)
_SIGN_PLATE_HL.quadTo(44, 50.5, 58, 50.5)
_SIGN_TEXT = "我是猪"


def _draw_sunglasses(p: QPainter, sw: float) -> None:
    for idx, outer in enumerate(_SUN_OUTERS):
        inner = _SUN_INNERS[idx]
        _draw(p, outer, _vgrad(CRM, 6, 78, 0.6, 0.14, dark_to=BRN), sw * 1.05)
        x = 14.5 if idx == 0 else 116.5
        g = QLinearGradient(QPointF(x + 8, 16), QPointF(x + 84, 70))
        g.setColorAt(0.0, QColor("#5060A2"))
        g.setColorAt(0.52, QColor("#353A6B"))
        g.setColorAt(1.0, QColor("#262440"))
        _draw(p, inner, QBrush(g), sw * 0.62)
        # 镜片反光（裁切在镜片内）
        p.save()
        p.setClipPath(inner)
        band = QTransform()
        band.translate(x + 40, 40)
        band.rotate(-36)
        p.setPen(Qt.NoPen)
        p.setBrush(_alpha(CRM, 190))
        p.drawPath(band.map(_rrect(-26, -30, 11, 46, 5.5)))
        p.setBrush(_alpha(CRM, 105))
        p.drawPath(band.map(_rrect(-8, -27, 4.6, 30, 2.3)))
        p.setBrush(_alpha(BLU, 70))
        p.drawEllipse(QPointF(x + 64, 62), 22, 8)
        p.restore()
        # 星星闪片
        sx, sy = x + 62, 32
        _draw(p, _SUN_SPARKLES[idx], _vgrad(YEL, sy - 9, sy + 9, 0.5, 0.05, dark_to=ORG), sw * 0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(_alpha(CRM, 235))
        p.drawEllipse(QPointF(x + 31, 30), 2.6, 2.6)
        p.drawEllipse(QPointF(x + 25, 39), 1.4, 1.4)
    # 鼻梁拱桥
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen(OUTLINE, 12.5))
    p.drawPath(_SUN_BRIDGE)
    p.setPen(_pen(_mix(CRM, BRN, 0.12), 6.0))
    p.drawPath(_SUN_BRIDGE)
    # 重描外框，让鼻梁接头干净
    p.setPen(_pen(OUTLINE, sw * 1.05))
    p.setBrush(Qt.NoBrush)
    for outer in _SUN_OUTERS:
        p.drawPath(outer)


def _draw_santa(p: QPainter, sw: float) -> None:
    # 星屑
    _draw(p, _sparkle(30, 30, 10), _vgrad(YEL, 20, 40, 0.48, 0.05, dark_to=ORG), sw * 0.5)
    p.setPen(Qt.NoPen)
    p.setBrush(_col(BLU))
    p.drawEllipse(QPointF(228, 22), 3.2, 3.2)
    p.setBrush(_col(PNK))
    p.drawEllipse(QPointF(52, 12), 2.4, 2.4)
    # 帽身
    g = QLinearGradient(QPointF(60, 20), QPointF(180, 125))
    g.setColorAt(0.0, _mix(RED, CRM, 0.28))
    g.setColorAt(0.45, _col(RED))
    g.setColorAt(1.0, _mix(RED, OUTLINE, 0.22))
    _draw(p, _SANTA_CONE, QBrush(g), sw * 1.05)
    # 帽身弧面高光与褶皱
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen(_mix(RED, CRM, 0.55), 5.4, 205))
    p.drawPath(_SANTA_HL)
    p.setPen(_pen(_mix(RED, OUTLINE, 0.34), 3.6, 150))
    p.drawPath(_SANTA_CREASE)
    # 绒球
    _draw(p, _SANTA_POM, _vgrad(CRM, 42, 94, 0.6, 0.12, dark_to=BRN), sw * 0.95)
    arc = QTransform()
    arc.translate(207 - 4, 67 - 5)
    arc.rotate(-32)
    p.setPen(Qt.NoPen)
    p.setBrush(_alpha("#FFFFFF", 210))
    p.drawPath(arc.map(_ellipse(0, 0, 6.4, 3.0)))
    # 云朵绒边
    _draw(p, _SANTA_BRIM, _vgrad(CRM, 84, 140, 0.55, 0.16, dark_to="#B99A7A"), sw * 1.02)
    for ax, ay, ar in _SANTA_BRIM_ARCS:
        arc_rect = QRectF(ax - ar, ay - ar, ar * 2, ar * 2)
        a = QPainterPath()
        a.arcMoveTo(arc_rect, 110)
        a.arcTo(arc_rect, 110, 62)
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen("#FFFFFF", 3.0, 190))
        p.drawPath(a)


def _draw_placard(p: QPainter, sw: float) -> None:
    # 小猪探头（耳朵 + 脑袋）
    for ear in _SIGN_EARS:
        _draw(p, ear, _vgrad(PNK, 0, 22, 0.35, 0.10, dark_to="#D96C9C"), sw * 0.85)
    p.setPen(Qt.NoPen)
    p.setBrush(_alpha(_mix(PNK, RED, 0.42), 210))
    for ex in (98, 142):
        p.drawEllipse(QPointF(ex, 11), 4.6, 5.4)
    _draw(p, _SIGN_HEAD, _vgrad(PNK, 2, 42, 0.38, 0.10, dark_to="#D96C9C"), sw * 0.9)
    p.setPen(Qt.NoPen)
    p.setBrush(_col(OUTLINE))
    p.drawEllipse(QPointF(108, 19), 2.9, 3.1)
    p.drawEllipse(QPointF(132, 19), 2.9, 3.1)
    p.setBrush(_alpha(CRM, 220))
    p.drawEllipse(QPointF(107, 18), 1.0, 1.0)
    p.drawEllipse(QPointF(131, 18), 1.0, 1.0)
    p.setBrush(_alpha(RED, 90))
    p.drawEllipse(QPointF(100, 24), 4.2, 2.4)
    p.drawEllipse(QPointF(140, 24), 4.2, 2.4)
    # 木框
    g = QLinearGradient(QPointF(0, 30), QPointF(0, 128))
    g.setColorAt(0.0, _mix(BRN, CRM, 0.30))
    g.setColorAt(0.5, _col(BRN))
    g.setColorAt(1.0, _mix(BRN, "#7A4526", 0.24))
    _draw(p, _SIGN_BOARD, QBrush(g), sw * 1.05)
    p.setPen(_pen(_alpha(CRM, 115), 2.6))
    p.drawLine(QPointF(20, 41), QPointF(96, 41))
    p.drawLine(QPointF(150, 118), QPointF(212, 118))
    # 奶油色牌面
    _draw(p, _SIGN_PANEL, _vgrad(CRM, 45, 113, 0.55, 0.10, dark_to="#E9C98F"), sw * 0.62)
    # 四角小铆钉
    for nx, ny in ((27, 37.5), (213, 37.5), (27, 120.5), (213, 120.5)):
        p.setPen(_pen(OUTLINE, 2.2))
        p.setBrush(_col(YEL))
        p.drawEllipse(QPointF(nx, ny), 3.4, 3.4)
    # 文字
    font = QFont()
    font.setFamilies(["Microsoft YaHei", "Microsoft YaHei UI", "SimHei"])
    font.setBold(True)
    font.setPixelSize(50)
    p.setFont(font)
    p.setPen(_col(OUTLINE))
    p.drawText(QRectF(19, 43, 202, 70), Qt.AlignCenter, _SIGN_TEXT)
    # 牌面左上高光
    p.setPen(_pen(_alpha("#FFFFFF", 185), 2.4))
    p.setBrush(Qt.NoBrush)
    p.drawPath(_SIGN_PLATE_HL)


def paint_prank_overlay(painter: QPainter, kind: str, target: QRectF, anchors: PrankAnchors = DEFAULT_ANCHORS) -> None:
    """在形象显示矩形 target 上绘制恶作剧覆盖层（墨镜 / 圣诞帽 / 告示牌）。"""
    if kind not in ("sunglasses", "santa_hat", "note"):
        return
    w = max(1.0, float(target.width()))
    h = max(1.0, float(target.height()))
    left = float(target.x())
    top = float(target.y())
    cx = left + w * anchors.face_x

    def design_stroke(scale: float) -> float:
        # 设计稿描边 6 单位；极小窗口下保证至少约 1px 粗，轮廓不糊
        return max(6.0, 1.0 / max(scale, 1e-4))

    painter.save()
    if kind == "sunglasses":
        ow = w * SUN_W_RATIO
        oh = ow * _SUN_H / _SUN_W
        scale = ow / _SUN_W
        painter.translate(cx - ow / 2.0, top + h * anchors.eye_y - oh / 2.0)
        painter.scale(scale, scale)
        _draw_sunglasses(painter, design_stroke(scale))
    elif kind == "santa_hat":
        ow = w * SANTA_W_RATIO
        oh = ow * _SANTA_H / _SANTA_W
        scale = ow / _SANTA_W
        base_y = top + h * anchors.hat_base_y
        painter.translate(cx - ow / 2.0, base_y - oh)
        painter.scale(scale, scale)
        _draw_santa(painter, design_stroke(scale))
    elif kind == "note":
        ow = w * SIGN_W_RATIO
        oh = ow * _SIGN_H / _SIGN_W
        scale = ow / _SIGN_W
        cy = top + h * anchors.chest_y
        painter.translate(cx, cy)
        painter.rotate(-6)
        painter.translate(-ow / 2.0, -oh / 2.0)
        painter.scale(scale, scale)
        _draw_placard(painter, design_stroke(scale))
    painter.restore()