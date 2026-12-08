"""Maa recognition on the current BGR frame, with coco-ww coordinate semantics."""
from hashlib import blake2b

import cv2
import numpy as np
from maa.pipeline import JOCR, JTemplateMatch

from ok.feature.Box import Box


class MaaVision:
    def __init__(self, device):
        self.device = device
        self.templates = set()
        self.template_objects = {}

    def _recognize(self, kind, params, image):
        image = np.ascontiguousarray(image, dtype=np.uint8)
        if image.ndim == 2:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        context = self.device.context
        if context is not None:
            return context.run_recognition_direct(kind, params, image)
        tasker = self.device.recognition_tasker
        if tasker is None:
            return None
        job = tasker.post_recognition(kind, params, image)
        job.wait()
        task = job.get()
        if task and task.nodes:
            return task.nodes[-1].recognition
        return None

    def template_match(self, image, template, threshold, method, cacheable=False):
        # Maa's template loader uses color images. Replicate grayscale channels.
        cached = self.template_objects.get(id(template)) if cacheable else None
        if cached is not None:
            name = cached[1]
        else:
            bgr = template if template.ndim == 3 else cv2.cvtColor(template, cv2.COLOR_GRAY2BGR)
            bgr = np.ascontiguousarray(bgr, dtype=np.uint8)
            name = (f"coco/{bgr.shape[0]}x{bgr.shape[1]}-{blake2b(bgr, digest_size=16).hexdigest()}.png"
                    if cacheable else "coco/dynamic.png")
            if name not in self.templates or not cacheable:
                if not self.device.resource.override_image(name, bgr):
                    raise RuntimeError(f"载入 Maa 模板失败 {name}")
            if cacheable:
                self.templates.add(name)
                if len(self.template_objects) >= 1024:
                    self.template_objects.clear()
                self.template_objects[id(template)] = (template, name)
        detail = self._recognize(
            "TemplateMatch", JTemplateMatch(template=[name], threshold=[threshold], method=method), image
        )
        return detail.filtered_results if detail and detail.hit else []

    def ocr(self, box, image, scale, threshold):
        if not image.size:
            return []
        # The original text normalization and regex matching run on Maa's raw results.
        detail = self._recognize("OCR", JOCR(threshold=threshold), image)
        if detail is None:
            return []
        x, y = (box.x, box.y) if box else (0, 0)
        boxes = []
        for item in detail.filtered_results:
            left, top, width, height = item.box
            if width > 0 and height > 0:
                boxes.append(Box(x + round(left / scale), y + round(top / scale),
                                 round(width / scale), round(height / scale), item.score, item.text))
        return boxes
