import importlib.util
import io
import pathlib
import sys
import types
import unittest
from contextlib import redirect_stdout
from unittest import mock


MODULE_PATH = (pathlib.Path(__file__).parents[1]
               / "nodes" / "h3_model_runtime.py")
SPEC = importlib.util.spec_from_file_location("h3_model_runtime_test", MODULE_PATH)
RUNTIME = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNTIME)

GIB = 2**30


class _FakeVBAR:
    def __init__(self, staged=20 * GIB, loaded=4 * GIB):
        self.offset = staged
        self._loaded = loaded
        self.calls = []

    def loaded_size(self):
        return self._loaded

    def prioritize(self, clamp=None):
        self.calls.append(("prioritize", clamp))

    def set_watermark(self, size):
        self.calls.append(("watermark", size))


class _FakeBaseModel:
    h3_auto_reserve_model_name = "h3.safetensors"


class _FakePatcher:
    load_device = "cuda:3"

    def __init__(self, mode="auto", vbar=None):
        self.model = _FakeBaseModel()
        self.model.h3_activation_reserve_mode = mode
        self.model.h3_auto_reserve_enabled = mode == "auto"
        self.model.h3_manual_activation_reserve_bytes = 8 * GIB
        self.vbar = vbar or _FakeVBAR()

    def is_dynamic(self):
        return True

    def _vbar_get(self):
        return self.vbar

    def loaded_size(self):
        raise AssertionError("Dynamic measurement must not subtract VBAR bytes")


class DynamicVbarAutoTests(unittest.TestCase):
    def setUp(self):
        RUNTIME._auto_session.clear()
        RUNTIME._auto_last.update({"key": None, "model": None,
                                   "device": None})
        RUNTIME._auto_measure_active["current"] = None

    @staticmethod
    def _fake_comfy(free=10 * GIB, configured_keepout=0):
        management = types.ModuleType("comfy.model_management")
        management.get_free_memory = mock.Mock(return_value=free)
        management.extra_reserved_memory = mock.Mock(
            return_value=configured_keepout)
        comfy = types.ModuleType("comfy")
        comfy.__path__ = []
        comfy.model_management = management
        return comfy, management

    def test_manual_mode_enforces_a_real_absolute_vbar_cap(self):
        patcher = _FakePatcher(mode="manual")
        comfy, management = self._fake_comfy()

        with mock.patch.object(RUNTIME, "_auto_device_name",
                               return_value="Test GPU"), \
                mock.patch.dict(sys.modules, {
                    "comfy": comfy,
                    "comfy.model_management": management,
                }):
            result = RUNTIME._auto_apply_dynamic_vbar_plan(
                patcher, [1, 4, 8, 8])

        # 10 GiB free + 4 GiB currently resident - 8 GiB reserve - 1 GiB
        # keepout leaves a real 5 GiB upper bound for staged weights.
        self.assertTrue(result["applied"])
        self.assertEqual(result["cap"], 5 * GIB)
        self.assertEqual(patcher.vbar.calls, [
            ("prioritize", RUNTIME._AUTO_ASYNC_CLAMP),
            ("watermark", 5 * GIB),
        ])

    def test_stock_mode_never_touches_vbar(self):
        patcher = _FakePatcher(mode="stock")

        result = RUNTIME._auto_apply_dynamic_vbar_plan(
            patcher, [1, 4, 8, 8])

        self.assertFalse(result["applied"])
        self.assertEqual(patcher.vbar.calls, [])

    def test_prepare_wrapper_caps_only_after_stock_model_loading(self):
        patcher = _FakePatcher(mode="manual")
        comfy, management = self._fake_comfy()
        order = []
        original_set_watermark = patcher.vbar.set_watermark

        def set_watermark(size):
            order.append("cap")
            original_set_watermark(size)

        patcher.vbar.set_watermark = set_watermark

        def executor(*_args, **_kwargs):
            order.append("load")
            return ("prepared",)

        with mock.patch.object(RUNTIME, "_auto_device_name",
                               return_value="Test GPU"), \
                mock.patch.dict(sys.modules, {
                    "comfy": comfy,
                    "comfy.model_management": management,
                }):
            result = RUNTIME._auto_prepare_sampling_wrapper(
                executor, patcher, [1, 4, 8, 8], {})

        self.assertEqual(result, ("prepared",))
        self.assertEqual(order, ["load", "cap"])

    def test_first_step_feedback_retunes_current_sampling_without_cache(self):
        patcher = _FakePatcher(mode="auto")
        active = {
            "res": 2 * GIB,
            "alloc": 1 * GIB,
            "device": "cuda:3",
            "dynamic_prepared": True,
            "feedback_done": False,
            "plan": {
                "applied": True,
                "reserve": 8 * GIB,
                "cap": 5 * GIB,
                "staged": 20 * GIB,
                "budget": 14 * GIB,
                "keepout": 1 * GIB,
                "vbar": patcher.vbar,
            },
        }
        fake_cuda = types.SimpleNamespace(
            synchronize=mock.Mock(),
            max_memory_reserved=mock.Mock(return_value=12 * GIB),
            max_memory_allocated=mock.Mock(return_value=10 * GIB),
        )
        fake_torch = types.SimpleNamespace(cuda=fake_cuda)

        output = io.StringIO()
        with mock.patch.dict(sys.modules, {"torch": fake_torch}), \
                redirect_stdout(output):
            RUNTIME._auto_recalibrate_after_first_step(
                patcher, active, step=0, total_steps=8)

        # max(reserved growth=10, allocated growth=9) GiB; 25% margin gives a
        # 12.5 GiB reserve. From a stable 14 GiB pre-step budget and 1 GiB
        # keepout, the same sampling call lowers its cap to 0.5 GiB.
        self.assertTrue(active["feedback_done"])
        self.assertEqual(active["plan"]["measured_pool"], 10 * GIB)
        self.assertEqual(active["plan"]["measured_reserve"], 12.5 * GIB)
        self.assertEqual(patcher.vbar.calls, [("watermark", GIB // 2)])
        self.assertEqual(RUNTIME._auto_cache_load(), {})
        log = output.getvalue()
        self.assertIn("[AUTO 4/4] Calibration:", log)
        self.assertIn("7 step(s) remaining", log)
        self.assertNotIn("Cache", log)
        self.assertNotIn("second workflow", log)

    def test_auto_console_messages_exclude_implementation_chatter(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        for phrase in (
                "Cache disabled.",
                "Cache read/write: disabled.",
                "Persistent cache is disabled",
                "This adds no render, no sampler step and no second workflow",
        ):
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, source)


if __name__ == "__main__":
    unittest.main()
