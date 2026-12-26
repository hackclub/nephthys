from __future__ import annotations

import io
import math
from collections.abc import Sequence

from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

WIDTH = 1200
HEIGHT = 900


def _polar(
    cx: float, cy: float, radius: float, angle_deg: float
) -> tuple[float, float]:
    theta = math.radians(angle_deg)
    return cx + radius * math.cos(theta), cy - radius * math.sin(theta)


def render_pie_chart_png(
    y: Sequence[int | float],
    labels: Sequence[str],
    colours: Sequence[str],
    text_colour: str,
    bg_colour: str,
) -> bytes:
    """Render a simple pie chart to PNG bytes without loading matplotlib."""
    total = float(sum(y))
    if total <= 0:
        raise ValueError("Cannot render a pie chart without positive values")

    image = Image.new("RGB", (WIDTH, HEIGHT), bg_colour)
    draw = ImageDraw.Draw(image)

    cx = WIDTH / 2
    cy = HEIGHT / 2
    radius = min(WIDTH, HEIGHT) * 0.38
    bbox = (cx - radius, cy - radius, cx + radius, cy + radius)
    label_font = ImageFont.load_default(size=34)
    percentage_font = ImageFont.load_default(size=25)

    # Match matplotlib's default start angle (140 degrees, counter-clockwise).
    current_angle = 140.0
    for value, colour, label in zip(y, colours, labels):
        span = float(value) / total * 360.0
        if span <= 0:
            continue
        end_angle = current_angle + span
        if span >= 360.0 - 1e-6:
            draw.ellipse(bbox, fill=colour)
        else:
            # Pillow measures angles clockwise from 3 o'clock, so the arc runs
            # from the equivalent of the matplotlib end angle to the start.
            pil_start = (360.0 - end_angle) % 360.0
            pil_end = (360.0 - current_angle) % 360.0
            draw.pieslice(bbox, start=pil_start, end=pil_end, fill=colour)

        middle_angle = current_angle + span / 2.0
        percentage_x, percentage_y = _polar(cx, cy, radius * 0.60, middle_angle)
        draw.text(
            (percentage_x, percentage_y),
            f"{float(value) / total * 100:.1f}%",
            fill="black",
            font=percentage_font,
            anchor="mm",
        )
        label_x, label_y = _polar(cx, cy, radius * 1.16, middle_angle)
        draw.text(
            (label_x, label_y),
            label,
            fill=text_colour,
            font=label_font,
            anchor="mm",
        )
        current_angle = end_angle

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
