from PySide6.QtCore import QCoreApplication

def _t(context: str, text: str) -> str:
    return QCoreApplication.translate(context, text)


def format_elapsed(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


def game_display_name(config) -> str:
    """The translated ``game_name`` config, or a generic "Game"."""

    from ok import og

    name = (config or {}).get('game_name')
    if name:
        return og.app.tr(name) if og.app is not None else name
    return _t("RunBar", "Game")

