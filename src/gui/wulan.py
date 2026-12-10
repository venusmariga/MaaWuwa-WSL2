"""Wallpaper-derived tones for the MaaWuwa desktop workspace."""

from collections import defaultdict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from ok.ui.qt.kit.theme import readable_accent


DEFAULT_HUE = 0.76


def wallpaper_hue(image):
    """Prefer prevalent chromatic midtones over highlights, shadows and tiny accents."""
    if image.isNull():
        return DEFAULT_HUE
    sample = image.scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    buckets = defaultdict(list)
    for y in range(sample.height()):
        for x in range(sample.width()):
            hue, saturation, lightness, alpha = sample.pixelColor(x, y).getHslF()
            if hue >= 0 and saturation >= 0.12 and 0.16 < lightness < 0.88 and alpha >= 0.5:
                weight = min(saturation, 0.65) * (1 - abs(lightness - 0.52))
                buckets[round(hue * 18) % 18].append((hue, weight))
    if not buckets:
        return DEFAULT_HUE
    best = max(buckets.values(), key=lambda bucket: sum(weight for _, weight in bucket))
    return max(best, key=lambda entry: entry[1])[0]


def wallpaper_theme(image: QImage):
    hue = wallpaper_hue(image)

    def tones(spec):
        return {role: QColor.fromHslF(hue, saturation, lightness).name()
                for role, (saturation, lightness) in spec.items()}

    light = tones({
        'window': (0.24, 0.967), 'sidebar': (0.26, 0.935), 'surface': (0.25, 0.992),
        'surface_alt': (0.31, 0.979), 'control_hover': (0.33, 0.943),
        'control_pressed': (0.30, 0.903), 'border': (0.17, 0.89),
        'border_strong': (0.17, 0.82), 'separator': (0.18, 0.91),
        'text': (0.25, 0.16), 'text_secondary': (0.15, 0.32), 'text_tertiary': (0.13, 0.39),
    })
    dark = tones({
        'window': (0.18, 0.106), 'sidebar': (0.21, 0.138), 'surface': (0.17, 0.164),
        'surface_alt': (0.22, 0.19), 'control': (0.19, 0.21), 'control_hover': (0.23, 0.25),
        'control_pressed': (0.18, 0.17), 'border': (0.14, 0.27),
        'border_strong': (0.18, 0.35), 'separator': (0.18, 0.23),
        'text': (0.24, 0.94), 'text_secondary': (0.17, 0.78), 'text_tertiary': (0.15, 0.71),
    })
    return readable_accent(QColor.fromHslF(hue, 0.48, 0.42)), light, dark
