from __future__ import annotations

import io
import math
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from stats_store import StatsSummary


MSK_TZ = timezone(timedelta(hours=3))


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _catmull_rom_spline(
    points: list[tuple[float, float]],
    samples_per_seg: int = 14,
) -> list[tuple[float, float]]:
    if len(points) < 2:
        return points
    pts = [points[0], *points, points[-1]]
    out: list[tuple[float, float]] = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    out.append(points[-1])
    return out


def _nice_y_max(peak: int) -> tuple[int, list[int]]:
    target = max(10, int(peak * 1.15))
    raw_step = target / 5
    magnitude = 10 ** math.floor(math.log10(raw_step))
    residual = raw_step / magnitude
    if residual <= 1:
        step = 1 * magnitude
    elif residual <= 2:
        step = 2 * magnitude
    elif residual <= 5:
        step = 5 * magnitude
    else:
        step = 10 * magnitude
    step = max(2, int(step))
    y_max = step * 5
    while y_max < peak:
        y_max += step
    ticks = list(range(0, y_max + 1, step))
    return y_max, ticks


def _period_texts(period_hours: int) -> tuple[str, str]:
    if period_hours <= 24:
        return "24 часа", "интервал 1 час"
    if period_hours <= 168:
        return "7 дней", "интервал 6 часов"
    return "30 дней", "интервал 1 день"


def _format_x_label(ts_val: int, period_hours: int) -> str:
    dt = datetime.fromtimestamp(ts_val, tz=UTC).astimezone(MSK_TZ)
    if period_hours <= 24:
        return dt.strftime("%H:%M")
    return dt.strftime("%d.%m")


def render_online_chart(
    summary: StatsSummary,
    *,
    logo_path: Path | None = None,
) -> io.BytesIO:
    scale = 2
    width, height = 920 * scale, 420 * scale
    bg = Image.new("RGBA", (width, height), (22, 23, 28, 255))

    glow_bg = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_bg)
    gdraw.ellipse((width * 0.35, -height * 0.4, width * 1.05, height * 0.75), fill=(255, 160, 0, 26))
    glow_bg = glow_bg.filter(ImageFilter.GaussianBlur(70 * scale))
    bg = Image.alpha_composite(bg, glow_bg)

    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle(
        (2 * scale, 2 * scale, width - 3 * scale, height - 3 * scale),
        radius=16 * scale,
        outline=(54, 57, 68, 255),
        width=2 * scale,
    )

    f_title = _load_font(19 * scale, bold=True)
    f_sub = _load_font(13 * scale, bold=False)
    f_axis = _load_font(12 * scale, bold=False)
    f_badge = _load_font(12 * scale, bold=True)

    if logo_path is not None and logo_path.exists():
        logo = Image.open(logo_path).convert("RGBA").resize(
            (28 * scale, 28 * scale), Image.Resampling.LANCZOS
        )
        mask = Image.new("L", (28 * scale, 28 * scale), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, 28 * scale, 28 * scale), radius=7 * scale, fill=255
        )
        bg.paste(logo, (28 * scale, 22 * scale), mask)

    period_lbl, interval_lbl = _period_texts(summary.period_hours)
    draw.text(
        (66 * scale, 21 * scale),
        f"Динамика онлайна за {period_lbl}",
        font=f_title,
        fill=(245, 246, 250, 255),
    )
    draw.text(
        (66 * scale, 45 * scale),
        f"WayZer's Role Play  •  {interval_lbl}",
        font=f_sub,
        fill=(148, 155, 164, 255),
    )

    pill_text = f"ПИК: {summary.peak_players} ИГРОКОВ"
    pb = draw.textbbox((0, 0), pill_text, font=f_badge)
    pw = pb[2] - pb[0] + 24 * scale
    ph = 28 * scale
    px = width - 28 * scale - pw
    py = 24 * scale
    draw.rounded_rectangle(
        (px, py, px + pw, py + ph),
        radius=8 * scale,
        fill=(44, 33, 16, 235),
        outline=(255, 160, 0, 170),
        width=1 * scale,
    )
    draw.text((px + 12 * scale, py + 5 * scale), pill_text, font=f_badge, fill=(255, 188, 56, 255))

    left = 62 * scale
    right = width - 32 * scale
    top = 90 * scale
    bottom = height - 52 * scale
    pw_area = right - left
    ph_area = bottom - top

    points = list(summary.points)
    max_val = max([v for _, v in points], default=summary.peak_players)
    y_max, y_ticks = _nice_y_max(max(max_val, summary.peak_players))

    for y_val in y_ticks:
        yy = bottom - (y_val / y_max) * ph_area
        draw.line((left, yy, right, yy), fill=(45, 48, 58, 255), width=1 * scale)
        lbl = str(y_val)
        tb = draw.textbbox((0, 0), lbl, font=f_axis)
        draw.text(
            (left - 12 * scale - (tb[2] - tb[0]), yy - 8 * scale),
            lbl,
            font=f_axis,
            fill=(130, 136, 148, 255),
        )

    if len(points) < 2:
        msg = "Сбор статистики начат — график появится после накопления точек"
        tb = draw.textbbox((0, 0), msg, font=f_sub)
        draw.text(
            ((left + right - (tb[2] - tb[0])) / 2, (top + bottom - (tb[3] - tb[1])) / 2),
            msg,
            font=f_sub,
            fill=(160, 167, 176, 255),
        )
        out = io.BytesIO()
        bg.resize((920, 420), Image.Resampling.LANCZOS).save(out, format="PNG")
        out.seek(0)
        return out

    # X labels (~7-9 evenly spaced labels)
    label_count = min(8, len(points))
    for i in range(label_count):
        pt_idx = round(i * (len(points) - 1) / max(1, label_count - 1))
        frac = pt_idx / (len(points) - 1)
        xx = left + frac * pw_area
        draw.line((xx, top, xx, bottom), fill=(36, 38, 47, 180), width=1 * scale)
        h_lbl = "Сейчас" if i == label_count - 1 else _format_x_label(points[pt_idx][0], summary.period_hours)
        tb = draw.textbbox((0, 0), h_lbl, font=f_axis)
        tw = tb[2] - tb[0]
        draw.text((xx - tw / 2, bottom + 14 * scale), h_lbl, font=f_axis, fill=(140, 146, 158, 255))

    raw_pts: list[tuple[float, float]] = []
    for i, (_, val) in enumerate(points):
        xx = left + (i / (len(points) - 1)) * pw_area
        yy = bottom - (val / y_max) * ph_area
        raw_pts.append((xx, yy))

    smooth_pts = _catmull_rom_spline(raw_pts, samples_per_seg=14)
    smooth_pts = [(x, min(bottom, max(top, y))) for x, y in smooth_pts]

    # Gradient fill under curve
    grad = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    grad_px = grad.load()
    for y in range(int(top), int(bottom) + 1):
        t = 1.0 - (y - top) / max(1.0, (bottom - top))
        alpha = int(115 * (t**1.55))
        for x in range(int(left), int(right) + 1):
            grad_px[x, y] = (255, 160, 0, alpha)

    poly_mask = Image.new("L", (width, height), 0)
    poly_pts = [(left, bottom), *smooth_pts, (right, bottom)]
    ImageDraw.Draw(poly_mask).polygon(poly_pts, fill=255)
    area_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    area_layer.paste(grad, (0, 0), poly_mask)
    bg = Image.alpha_composite(bg, area_layer)

    glow_line = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(glow_line).line(smooth_pts, fill=(255, 160, 0, 130), width=8 * scale, joint="curve")
    glow_line = glow_line.filter(ImageFilter.GaussianBlur(5 * scale))
    bg = Image.alpha_composite(bg, glow_line)

    draw = ImageDraw.Draw(bg)
    draw.line(smooth_pts, fill=(255, 170, 20, 255), width=3 * scale, joint="curve")

    peak_idx = max(range(len(points)), key=lambda i: points[i][1])
    peak_x, peak_y = raw_pts[peak_idx]
    cur_x, cur_y = raw_pts[-1]

    for px_pt, py_pt, r_outer in ((peak_x, peak_y, 7 * scale), (cur_x, cur_y, 6 * scale)):
        draw.ellipse(
            (px_pt - r_outer, py_pt - r_outer, px_pt + r_outer, py_pt + r_outer),
            fill=(255, 160, 0, 255),
        )
        r_in = 3 * scale
        draw.ellipse(
            (px_pt - r_in, py_pt - r_in, px_pt + r_in, py_pt + r_in),
            fill=(22, 23, 28, 255),
        )

    tag = str(points[peak_idx][1])
    tb = draw.textbbox((0, 0), tag, font=f_badge)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    bx1 = max(left, min(right - tw - 16 * scale, peak_x - tw / 2 - 8 * scale))
    by1 = max(top + 4 * scale, peak_y - th - 22 * scale)
    bx2 = bx1 + tw + 16 * scale
    by2 = by1 + th + 12 * scale
    draw.rounded_rectangle((bx1, by1, bx2, by2), radius=5 * scale, fill=(255, 160, 0, 255))
    draw.text((bx1 + 8 * scale, by1 + 2 * scale), tag, font=f_badge, fill=(20, 20, 24, 255))

    out = io.BytesIO()
    bg.resize((920, 420), Image.Resampling.LANCZOS).save(out, format="PNG")
    out.seek(0)
    return out
