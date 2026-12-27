from __future__ import annotations

import io
from collections.abc import Sequence
from math import cos
from math import radians
from math import sin

from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

WIDTH = 1200
HEIGHT = 900


def render_pie_chart_png(
    slices: Sequence[tuple[int | float, str, str]],
    text_colour: str,
    bg_colour: str,
) -> bytes:
    """Render a simple pie chart to PNG bytes."""
    # Ported from matplotlib code to Pillow code by DeepSeek for lower RAM usage
    total = float(sum(value for value, _, _ in slices))
    if total <= 0:
        raise ValueError("Cannot render a pie chart without positive values")

    image = Image.new("RGB", (WIDTH, HEIGHT), bg_colour)
    draw = ImageDraw.Draw(image)

    cx = WIDTH / 2
    cy = HEIGHT / 2
    radius = min(WIDTH, HEIGHT) * 0.38
    bbox = (cx - radius, cy - radius, cx + radius, cy + radius)
    label_font = ImageFont.load_default(size=34)
    percentage_font = ImageFont.load_default(size=34)

    # Start the pie chart at 220 degrees clockwise
    angle = 220.0
    for value, label, colour in slices:
        span = float(value) / total * 360.0
        if span <= 0:
            continue
        start = angle - span
        draw.pieslice(bbox, start=start, end=angle, fill=colour)

        middle = radians(start + span / 2)
        cos_middle = cos(middle)
        sin_middle = sin(middle)
        draw.text(
            (cx + radius * 0.60 * cos_middle, cy + radius * 0.60 * sin_middle),
            f"{float(value) / total * 100:.1f}%",
            fill="black",
            font=percentage_font,
            anchor="mm",
        )
        draw.text(
            (cx + radius * 1.25 * cos_middle, cy + radius * 1.25 * sin_middle),
            label,
            fill=text_colour,
            font=label_font,
            anchor="mm",
        )
        angle = start

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
