"""Imports kept for already published coco-ww character and team scripts."""
from importlib import import_module
from types import SimpleNamespace

from ok.util.file import get_path_relative_to_exe
from ok.util.handler import ExitEvent, Handler
from ok.util.logger import Logger

og = SimpleNamespace(
    app=None, config={}, device_manager=None, executor=None, global_config=None,
    main_window=None, my_app=None, ok=None, task_manager=None, use_dml=False,
)


class BaseScene:
    def reset(self):
        pass


_EXPORTS = {
    "ok.task.task": "BaseTask TriggerTask FindFeature OCR",
    "ok.task.TaskExecutor": "TaskExecutor",
    "ok.task.exceptions": "CannotFindException CaptureException FinishedException TaskDisabledException WaitFailedException",
    "ok.feature.Box": "Box average_width crop_image find_box_by_name find_boxes_by_name find_boxes_within_boundary find_highest_confidence_box get_bounding_box relative_box sort_boxes",
    "ok.feature.Feature": "Feature",
    "ok.feature.FeatureSet": "FeatureSet",
    "ok.util.collection": "safe_get",
    "ok.util.color": "calculate_color_percentage color_range_to_bound find_color_rectangles get_mask_in_color_range is_pure_black mask_white",
    "ok.util.config": "Config ConfigOption",
    "ok.util.GlobalConfig": "GlobalConfig",
    "ok.core.icons": "Icon",
    "ok.core.events": "communicate",
    "maawuwa.app": "run_task",
}

_modules = {name: module for module, names in _EXPORTS.items() for name in names.split()}
__all__ = ["BaseScene", "ExitEvent", "Handler", "Logger", "get_path_relative_to_exe", "og", *_modules]


def __getattr__(name):
    if name not in _modules:
        raise AttributeError(name)
    value = getattr(import_module(_modules[name]), name)
    globals()[name] = value
    return value
