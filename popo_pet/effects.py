"""Floating visual effects & interactive treat items for Popo Desktop Pet."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen

ParticleKind = Literal["heart", "zzz", "anger", "sweat", "bite", "sparkle", "note", "tap", "click"]


@dataclass
class Particle:
    kind: ParticleKind
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    rotation: float = 0.0
    vrot: float = 0.0

    @property
    def progress(self) -> float:
        return 1.0 - max(0.0, self.life / max(self.max_life, 1e-5))

    @property
    def alpha(self) -> float:
        p = self.progress
        if p < 0.15:
            return p / 0.15
        if p > 0.70:
            return max(0.0, (1.0 - p) / 0.30)
        return 1.0


@dataclass
class Treat:
    """Interactive freeze-dried chicken/fish cube (冻干) tossed onto the desktop floor."""

    x: float  # Screen X coordinate
    y: float  # Screen Y coordinate
    vx: float
    vy: float
    floor_y: float
    landed: bool = False
    eaten: bool = False
    age: float = 0.0


class ParticleSystem:
    """Manages local-space cute floating icons above/around Popo."""

    def __init__(self) -> None:
        self.particles: list[Particle] = []

    def spawn(
        self,
        kind: ParticleKind,
        x: float,
        y: float,
        count: int = 1,
        spread: float = 18.0,
    ) -> None:
        for _ in range(count):
            ox = random.uniform(-spread, spread)
            oy = random.uniform(-spread * 0.4, spread * 0.4)
            if kind == "heart":
                vx = random.uniform(-14, 14)
                vy = random.uniform(-42, -26)
                life = random.uniform(1.0, 1.45)
                size = random.uniform(11, 16)
            elif kind == "zzz":
                vx = random.uniform(6, 14)
                vy = random.uniform(-22, -14)
                life = random.uniform(1.8, 2.3)
                size = random.uniform(12, 17)
            elif kind == "anger":
                vx = random.uniform(-10, 10)
                vy = random.uniform(-24, -14)
                life = random.uniform(0.9, 1.2)
                size = random.uniform(14, 18)
            elif kind == "sweat":
                vx = random.uniform(-18, 18)
                vy = random.uniform(-18, -6)
                life = random.uniform(0.75, 1.05)
                size = random.uniform(10, 14)
            elif kind == "bite":
                vx = random.uniform(-8, 8)
                vy = random.uniform(-20, -10)
                life = 0.95
                size = 18.0
            elif kind == "sparkle":
                vx = random.uniform(-22, 22)
                vy = random.uniform(-34, -16)
                life = random.uniform(0.7, 1.1)
                size = random.uniform(9, 14)
            elif kind == "tap":
                vx = random.uniform(-16, 16)
                vy = random.uniform(-28, -14)
                life = random.uniform(0.28, 0.42)
                size = random.uniform(6, 9)
            elif kind == "click":
                vx = 0.0
                vy = 0.0
                life = 0.28
                size = 16.0
            else:  # note / purr
                vx = random.uniform(-12, 16)
                vy = random.uniform(-28, -18)
                life = random.uniform(1.0, 1.4)
                size = random.uniform(12, 15)

            self.particles.append(
                Particle(
                    kind=kind,
                    x=x + ox,
                    y=y + oy,
                    vx=vx,
                    vy=vy,
                    life=life,
                    max_life=life,
                    size=size,
                    rotation=random.uniform(-12, 12),
                    vrot=random.uniform(-25, 25),
                )
            )

    def update(self, dt: float) -> None:
        alive: list[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life <= 0:
                continue
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.rotation += p.vrot * dt
            if p.kind == "sweat":
                p.vy += 65.0 * dt  # Little gravity arc for sweat drops
            elif p.kind == "heart":
                p.x += math.sin(p.progress * math.pi * 2.5) * 14.0 * dt
            alive.append(p)
        self.particles = alive

    def paint(self, painter: QPainter, font_family: str) -> None:
        for p in self.particles:
            a = int(255 * p.alpha)
            if a <= 4:
                continue
            painter.save()
            painter.translate(p.x, p.y)
            painter.rotate(p.rotation * 0.4)

            if p.kind == "heart":
                self._draw_heart(painter, p.size, QColor(255, 118, 148, a))
            elif p.kind == "zzz":
                font = QFont(font_family, max(8, int(p.size * 0.72)), QFont.Weight.Bold)
                painter.setFont(font)
                painter.setPen(QColor(82, 118, 158, a))
                painter.drawText(QRectF(-20, -16, 40, 32), Qt.AlignmentFlag.AlignCenter, "Z")
            elif p.kind == "anger":
                self._draw_anger_vein(painter, p.size, QColor(232, 82, 72, a))
            elif p.kind == "sweat":
                self._draw_sweat(painter, p.size, QColor(110, 195, 245, a))
            elif p.kind == "bite":
                self._draw_bite_tag(painter, p.size, a, font_family)
            elif p.kind == "sparkle":
                self._draw_sparkle(painter, p.size, QColor(255, 205, 86, a))
            elif p.kind == "tap":
                self._draw_tap_spark(painter, p.size, QColor(248, 178, 92, a))
            elif p.kind == "click":
                r = p.size * (0.45 + 0.85 * p.progress)
                painter.setPen(QPen(QColor(115, 172, 225, a), 2.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(0, 0), r, r * 0.65)
            else:
                font = QFont(font_family, max(8, int(p.size * 0.75)), QFont.Weight.Bold)
                painter.setFont(font)
                painter.setPen(QColor(232, 142, 92, a))
                painter.drawText(QRectF(-16, -16, 32, 32), Qt.AlignmentFlag.AlignCenter, "♪")

            painter.restore()

    @staticmethod
    def _draw_heart(painter: QPainter, size: float, color: QColor) -> None:
        s = size * 0.5
        path = QPainterPath()
        path.moveTo(0, s * 0.65)
        path.cubicTo(-s * 1.15, -s * 0.05, -s * 0.95, -s * 1.15, 0, -s * 0.35)
        path.cubicTo(s * 0.95, -s * 1.15, s * 1.15, -s * 0.05, 0, s * 0.65)
        painter.setPen(QPen(QColor(110, 48, 60, color.alpha()), 1.4))
        painter.setBrush(QBrush(color))
        painter.drawPath(path)

    @staticmethod
    def _draw_anger_vein(painter: QPainter, size: float, color: QColor) -> None:
        s = size * 0.42
        pen = QPen(color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Classic anime 4-corner anger mark
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            path = QPainterPath()
            path.moveTo(sx * s, sy * s * 0.25)
            path.quadTo(sx * s * 0.25, sy * s * 0.25, sx * s * 0.25, sy * s)
            painter.drawPath(path)

    @staticmethod
    def _draw_sweat(painter: QPainter, size: float, color: QColor) -> None:
        s = size * 0.5
        path = QPainterPath()
        path.moveTo(0, -s)
        path.cubicTo(s * 0.85, 0, s * 0.8, s, 0, s)
        path.cubicTo(-s * 0.8, s, -s * 0.85, 0, 0, -s)
        painter.setPen(QPen(QColor(60, 120, 175, color.alpha()), 1.3))
        painter.setBrush(QBrush(color))
        painter.drawPath(path)

    @staticmethod
    def _draw_sparkle(painter: QPainter, size: float, color: QColor) -> None:
        s = size * 0.55
        path = QPainterPath()
        path.moveTo(0, -s)
        path.quadTo(0, 0, s, 0)
        path.quadTo(0, 0, 0, s)
        path.quadTo(0, 0, -s, 0)
        path.quadTo(0, 0, 0, -s)
        painter.setPen(QPen(QColor(170, 120, 30, color.alpha()), 1.0))
        painter.setBrush(QBrush(color))
        painter.drawPath(path)

    @staticmethod
    def _draw_tap_spark(painter: QPainter, size: float, color: QColor) -> None:
        s = size * 0.55
        pen = QPen(color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(-s, 0), QPointF(s, 0))
        painter.drawLine(QPointF(0, -s), QPointF(0, s))

    @staticmethod
    def _draw_bite_tag(painter: QPainter, size: float, alpha: int, font_family: str) -> None:
        # Cute little "轻咬!" mini badge with tiny fang silhouette
        rect = QRectF(-26, -12, 52, 24)
        painter.setPen(QPen(QColor(115, 65, 60, alpha), 1.6))
        painter.setBrush(QBrush(QColor(255, 240, 236, alpha)))
        painter.drawRoundedRect(rect, 10, 10)
        font = QFont(font_family, 8, QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(200, 72, 72, alpha))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "轻咬♡")
