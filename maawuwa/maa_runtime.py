"""Shared Maa resources, task dispatch and callback context."""
from pathlib import Path
from threading import local

from maa.custom_action import CustomAction
from maa.resource import Resource
from maa.tasker import Tasker

from ok.task.exceptions import FinishedException


class RunGameTask(CustomAction):
    def __init__(self, device, entry):
        super().__init__()
        self.device = device
        self.entry = entry

    def run(self, context, argv):
        invocation = self.device.invocation
        if invocation is None or invocation["entry"] != self.entry:
            return False
        self.device.local.context = context
        try:
            invocation["result"] = invocation["run"]()
            invocation["completed"] = True
            return True
        except Exception as error:
            invocation["error"] = error
            return False
        finally:
            try:
                if not invocation.get("completed"):
                    self.device.interaction.release_inputs()
            finally:
                self.device.local.context = None


class MaaTaskRuntime:
    def __init__(self, resource_dir, *, cpu=False):
        self.resource = Resource()
        if cpu:
            self.resource.use_cpu()
        path = Path(resource_dir)
        models = [path / "model" / "ocr" / name for name in ("det.onnx", "rec.onnx", "keys.txt")]
        if not all(model.is_file() and model.stat().st_size > 0 for model in models):
            raise RuntimeError("缺少 Maa OCR 资源，请恢复 resource/model/ocr 下的模型文件")
        if not self.resource.post_bundle(path).wait().succeeded:
            raise RuntimeError(f"载入 Maa 资源失败 {path}")
        self.local = local()
        self.invocation = None
        self.hwnd_window = None
        self.controller = None
        self.tasker = None
        self.recognition_tasker = None
        for entry in ("AutoCombat", "FarmEcho", "Daily", "NightmareNest", "Tacet", "EnhanceEcho",
                      "Tower", "Matrix", "Wastes"):
            if not self.resource.register_custom_action(entry, RunGameTask(self, entry)):
                raise RuntimeError(f"注册 Maa 自定义动作失败 {entry}")

    @property
    def context(self):
        return getattr(self.local, "context", None)

    def bind_controller(self, controller):
        tasker, recognition_tasker = Tasker(), Tasker()
        for worker in (tasker, recognition_tasker):
            if not worker.bind(self.resource, controller) or not worker.inited:
                raise RuntimeError("无法绑定 MaaFramework 任务器")
        self.controller = controller
        self.recognition_tasker, self.tasker = recognition_tasker, tasker

    def run_pipeline(self, entry, run):
        invocation = {"entry": entry, "run": run}
        self.invocation = invocation
        try:
            job = self.tasker.post_task(entry).wait()
        finally:
            self.invocation = None
        if error := invocation.get("error"):
            raise error
        if not job.succeeded or not invocation.get("completed"):
            if self.executor.exit_event.is_set():
                raise FinishedException()
            raise RuntimeError(f"Maa 任务执行失败 {entry}")
        return invocation.get("result")
