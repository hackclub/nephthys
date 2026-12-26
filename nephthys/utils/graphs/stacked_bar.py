from __future__ import annotations

import io
from collections.abc import Sequence

from PIL import Image
from PIL import ImageColor
from PIL import ImageDraw
from PIL import ImageFont

WIDTH = 1200
HEIGHT = 900


def _rgb(colour: str) -> tuple[int, int, int]:
    rgb = ImageColor.getrgb(colour)
    return rgb[0], rgb[1], rgb[2]


def _blend(
    background: tuple[int, int, int], foreground: tuple[int, int, int], alpha: float
) -> tuple[int, int, int]:
    red = round(background[0] * (1 - alpha) + foreground[0] * alpha)
    green = round(background[1] * (1 - alpha) + foreground[1] * alpha)
    blue = round(background[2] * (1 - alpha) + foreground[2] * alpha)
    return red, green, blue


def _text_image(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: str,
) -> Image.Image:
    bbox = font.getbbox(text)
    width = max(1, int(bbox[2] - bbox[0]))
    height = max(1, int(bbox[3] - bbox[1]))
    image = Image.new("RGBA", (width + 4, height + 4), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.text((2 - bbox[0], 2 - bbox[1]), text, font=font, fill=fill)
    return image


def render_stacked_bar_chart_png(
    x: Sequence[float],
    y: Sequence[Sequence[float]],
    labels: Sequence[str],
    text_colour: str,
    bg_colour: str,
    categories: Sequence[str],
    colours: Sequence[str],
    x_axis_label: str = "X",
) -> bytes:
    """Render a stacked bar chart to PNG bytes using Pillow."""
    if not x or len(labels) != len(x):
        raise ValueError("x and labels must have the same non-zero length")
    if not y or len(y) != len(categories) or len(categories) != len(colours):
        raise ValueError("y, categories, and colours must have the same length")
    if any(len(series) != len(x) for series in y):
        raise ValueError("each y series must have the same length as x")
    if any(value < 0 for series in y for value in series):
        raise ValueError("stacked bar values must be non-negative")

    totals = [sum(float(series[i]) for series in y) for i in range(len(x))]
    max_total = max(totals) if totals else 0.0
    if max_total <= 0:
        max_total = 1.0

    image = Image.new("RGB", (WIDTH, HEIGHT), bg_colour)
    draw = ImageDraw.Draw(image)
    background = _rgb(bg_colour)
    foreground = _rgb(text_colour)
    grid_colour = _blend(background, foreground, 0.15)

    left, right, top, bottom = 95, 260, 55, 170
    plot_left = left
    plot_right = WIDTH - right
    plot_top = top
    plot_bottom = HEIGHT - bottom
    plot_width = plot_right - plot_left
    plot_height = plot_bottom - plot_top

    title_font = ImageFont.load_default(size=24)
    axis_font = ImageFont.load_default(size=22)
    tick_font = ImageFont.load_default(size=20)
    bar_font = ImageFont.load_default(size=18)

    # Horizontal grid and y-axis tick labels.
    tick_count = 5
    for tick in range(tick_count + 1):
        fraction = tick / tick_count
        value = max_total * fraction
        y_pixel = plot_bottom - plot_height * fraction
        draw.line(
            [(plot_left, y_pixel), (plot_right, y_pixel)],
            fill=grid_colour,
            width=1,
        )
        label = (
            f"{value:.0f}"
            if abs(value - round(value)) < 1e-6
            else f"{value:.1f}"
        )
        draw.text(
            (plot_left - 12, y_pixel),
            label,
            fill=text_colour,
            font=tick_font,
            anchor="rm",
        )

    draw.line(
        [(plot_left, plot_top), (plot_left, plot_bottom), (plot_right, plot_bottom)],
        fill=text_colour,
        width=2,
    )

    group_width = plot_width / len(x)
    bar_width = group_width * 0.62
    for index, tick_label in enumerate(labels):
        centre_x = plot_left + group_width * (index + 0.5)
        bar_left = centre_x - bar_width / 2
        bar_right = centre_x + bar_width / 2
        cumulative = 0.0

        for series, colour in zip(y, colours):
            value = float(series[index])
            if value <= 0:
                continue
            y_bottom = plot_bottom - plot_height * (cumulative / max_total)
            y_top = plot_bottom - plot_height * ((cumulative + value) / max_total)
            draw.rectangle(
                [bar_left, y_top, bar_right, y_bottom],
                fill=colour,
            )
            if y_bottom - y_top >= 18:
                draw.text(
                    (centre_x, (y_top + y_bottom) / 2),
                    f"{int(value)}",
                    fill=text_colour,
                    font=bar_font,
                    anchor="mm",
                )
            cumulative += value

        draw.line(
            [(centre_x, plot_bottom), (centre_x, plot_bottom + 6)],
            fill=text_colour,
            width=2,
        )
        rotated = _text_image(tick_label, tick_font, text_colour).rotate(
            45, expand=True, resample=Image.Resampling.BICUBIC
        )
        image.paste(
            rotated,
            (round(centre_x - rotated.width / 2), plot_bottom + 10),
            rotated,
        )

    y_label = _text_image("Count", axis_font, text_colour).rotate(90, expand=True)
    image.paste(
        y_label,
        (14, round(plot_top + plot_height / 2 - y_label.height / 2)),
        y_label,
    )
    draw.text(
        ((plot_left + plot_right) / 2, HEIGHT - 22),
        x_axis_label,
        fill=text_colour,
        font=axis_font,
        anchor="mm",
    )

    legend_x = plot_right + 24
    draw.text(
        (legend_x, plot_top),
        "Status",
        fill=text_colour,
        font=title_font,
        anchor="lm",
    )
    row_y = plot_top + 44
    for category, colour in zip(categories, colours):
        draw.rectangle(
            [legend_x, row_y - 9, legend_x + 18, row_y + 9],
            fill=colour,
        )
        draw.text(
            (legend_x + 28, row_y),
            category,
            fill=text_colour,
            font=tick_font,
            anchor="lm",
        )
        row_y += 34

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
