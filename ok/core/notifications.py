from ok.core.events import communicate


def alert_error(message, title=None, tray=False, **kwargs):
    communicate.notification.emit(message, title, True, tray, None, None, None)


def alert_info(message, title=None, tray=False, **kwargs):
    communicate.notification.emit(message, title, False, tray, None, None, None)
