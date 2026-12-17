"""Real-backdrop frosted glass capture and warm Win11 acrylic card painter."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QScreen,
)

from eyecare.ui.theme import ThemePalette


def capture_frosted_backdrop(
    screen: QScreen | None,
    global_rect: QRect,
    blur_radius: float = 18.0,
) -> QPixmap | None:
    """Capture desktop pixels under `global_rect` and apply creamy Gaussian blur.

    Returns None gracefully if running headless or capture is unavailable.
    """
    target_screen = screen or QGuiApplication.primaryScreen()
    if target_screen is None or global_rect.width() <= 0 or global_rect.height() <= 0:
        return None

    try:
        from PIL import Image, ImageFilter

        screen_geo = target_screen.geometry()
        clipped = global_rect.intersected(screen_geo)
        if clipped.isEmpty():
            return None

        local_x = clipped.x() - screen_geo.x()
        local_y = clipped.y() - screen_geo.y()
        raw_pm = target_screen.grabWindow(
            0,
            local_x,
            local_y,
            clipped.width(),
            clipped.height(),
        )
        if raw_pm.isNull() or raw_pm.width() <= 0 or raw_pm.height() <= 0:
            return None

        dpr = raw_pm.devicePixelRatio() or 1.0
        qimg = raw_pm.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = qimg.width(), qimg.height()
        raw_bytes = bytes(qimg.constBits())
        pil_img = Image.frombuffer(
            "RGBA",
            (width, height),
            raw_bytes,
            "raw",
            "RGBA",
            qimg.bytesPerLine(),
            1,
        ).copy()

        # If global_rect extended outside screen_geo (e.g. top-edge slide offset),
        # pad the grabbed image to full global_rect size so the backdrop aligns 1:1.
        full_w = max(width, int(round(global_rect.width() * dpr)))
        full_h = max(height, int(round(global_rect.height() * dpr)))
        if full_w != width or full_h != height:
            pad_x = max(0, int(round((clipped.x() - global_rect.x()) * dpr)))
            pad_y = max(0, int(round((clipped.y() - global_rect.y()) * dpr)))
            padded = Image.new("RGBA", (full_w, full_h), (0, 0, 0, 0))
            padded.paste(pil_img, (pad_x, pad_y))
            # Replicate top/edge row into overhang so Gaussian blur never bleeds black/transparent
            if pad_y > 0 and height > 0:
                top_strip = pil_img.crop((0, 0, width, 1)).resize((width, pad_y), Image.Resampling.NEAREST)
                padded.paste(top_strip, (pad_x, 0))
            pil_img = padded
            width, height = full_w, full_h

        # Half-scale blur -> smooth bilinear upsample yields silky acrylic glass in < 3ms
        small_w = max(1, width // 2)
        small_h = max(1, height // 2)
        blurred = (
            pil_img.resize((small_w, small_h), Image.Resampling.BILINEAR)
            .filter(ImageFilter.GaussianBlur(radius=max(1.0, blur_radius * 0.55)))
            .resize((width, height), Image.Resampling.BILINEAR)
        )

        out_bytes = blurred.tobytes("raw", "RGBA")
        out_img = QImage(
            out_bytes,
            width,
            height,
            width * 4,
            QImage.Format.Format_RGBA8888,
        ).copy()
        out_pm = QPixmap.fromImage(out_img)
        out_pm.setDevicePixelRatio(dpr)
        return out_pm
    except Exception:
        return None


def paint_warm_glass_card(
    painter: QPainter,
    card_rect: QRectF,
    radius: float,
    palette: ThemePalette,
    backdrop: QPixmap | None = None,
    backdrop_origin: QPointF | None = None,
    shadow_layers: int = 5,
) -> None:
    """Paint a Win11-inspired Warm Frosted Glass rounded surface with ambient shadow."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # 1. Soft multi-layer warm ambient shadow
    base_alpha = palette.shadow_color.alpha()
    for i in range(shadow_layers, 0, -1):
        spread = i * 2.2
        y_shift = i * 1.15
        alpha = max(3, int(base_alpha * (1.0 - (i - 1) / (shadow_layers + 1)) * 0.52))
        shadow = QColor(
            palette.shadow_color.red(),
            palette.shadow_color.green(),
            palette.shadow_color.blue(),
            alpha,
        )
        s_rect = card_rect.adjusted(-spread, -spread + y_shift, spread, spread + y_shift)
        s_path = QPainterPath()
        s_path.addRoundedRect(s_rect, radius + spread * 0.55, radius + spread * 0.55)
        painter.fillPath(s_path, shadow)

    # 2. Clipped frosted glass body
    clip_path = QPainterPath()
    clip_path.addRoundedRect(card_rect, radius, radius)

    painter.save()
    painter.setClipPath(clip_path)

    if backdrop is not None and not backdrop.isNull():
        origin = backdrop_origin or QPointF(0.0, 0.0)
        painter.drawPixmap(origin, backdrop)
        painter.fillRect(card_rect, palette.glass_tint)
    else:
        painter.fillRect(card_rect, palette.glass_fallback)

    # Warm sunlit left-top bloom
    warm_glow = QRadialGradient(
        QPointF(card_rect.left() + card_rect.width() * 0.18, card_rect.top() + card_rect.height() * 0.25),
        max(card_rect.width(), card_rect.height()) * 0.65,
    )
    warm_glow.setColorAt(0.0, palette.glow_warm)
    warm_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(card_rect, warm_glow)

    # Gentle sage right-bottom bloom
    sage_glow = QRadialGradient(
        QPointF(card_rect.right() - card_rect.width() * 0.14, card_rect.bottom() - card_rect.height() * 0.12),
        max(card_rect.width(), card_rect.height()) * 0.58,
    )
    sage_glow.setColorAt(0.0, palette.glow_sage)
    sage_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(card_rect, sage_glow)

    # Subtle top glass sheen
    sheen = QLinearGradient(
        QPointF(card_rect.left(), card_rect.top()),
        QPointF(card_rect.left(), card_rect.top() + card_rect.height() * 0.42),
    )
    sheen.setColorAt(0.0, palette.sheen_top)
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillRect(card_rect, sheen)
    painter.restore()

    # 3. Inner specular glass rim
    inner_rect = card_rect.adjusted(1.0, 1.0, -1.0, -1.0)
    inner_path = QPainterPath()
    inner_path.addRoundedRect(inner_rect, max(1.0, radius - 1.0), max(1.0, radius - 1.0))
    rim_grad = QLinearGradient(
        QPointF(inner_rect.left(), inner_rect.top()),
        QPointF(inner_rect.left(), inner_rect.bottom()),
    )
    rim_grad.setColorAt(0.0, palette.border_inner_top)
    rim_grad.setColorAt(0.45, palette.border_inner_bottom)
    rim_grad.setColorAt(1.0, palette.border_inner_bottom)
    painter.setPen(QPen(rim_grad, 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(inner_path)

    # 4. Crisp outer warm hairline stroke
    outer_rect = card_rect.adjusted(0.5, 0.5, -0.5, -0.5)
    outer_path = QPainterPath()
    outer_path.addRoundedRect(outer_rect, radius, radius)
    painter.setPen(QPen(palette.border_outer, 1.0))
    painter.drawPath(outer_path)

    painter.restore()
