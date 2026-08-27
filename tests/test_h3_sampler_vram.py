import ast
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest import mock


MODULE_PATH = (pathlib.Path(__file__).parents[1]
               / "nodes" / "h3_sampler_vram.py")
SPEC = importlib.util.spec_from_file_location("h3_sampler_vram_test", MODULE_PATH)
VRAM = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VRAM)


class _FakeModel:
    load_device = "cuda:7"

    def __init__(self, loaded=8 * 2**30):
        self.loaded = loaded

    def loaded_size(self):
        return self.loaded


class _TargetedModelManagement:
    def __init__(self, model):
        self.model = model
        self.calls = []
        self.free_values = iter((2 * 2**30, 10 * 2**30))

    def get_free_memory(self, device):
        self.calls.append(("free", device))
        return next(self.free_values)

    def unload_model_and_clones(self, model, unload_additional_models=True,
                                all_devices=False):
        self.calls.append(("unload", model, unload_additional_models,
                           all_devices))
        model.loaded = 0

    def soft_empty_cache(self):
        self.calls.append(("empty",))


class ReclaimBeforeVaeTests(unittest.TestCase):
    def test_disabled_is_a_noop(self):
        model = _FakeModel()

        result = VRAM.h3_reclaim_dit_before_vae(False, model, object())

        self.assertFalse(result["attempted"])
        self.assertFalse(result["success"])
        self.assertIsNone(result["device"])
        self.assertEqual(model.loaded_size(), 8 * 2**30)

    def test_schema_and_sampler_expose_the_same_disabled_default(self):
        root = pathlib.Path(__file__).parents[1]
        schema_source = (root / "nodes" / "h3_sampler_schema.py").read_text(
            encoding="utf-8")
        sampler_source = (
            root / "nodes" / "h3_multishot_sampler.py").read_text(
                encoding="utf-8")

        self.assertIn('"reclaim_dit_before_vae": ("BOOLEAN", {',
                      schema_source)
        self.assertIn('"default": False,',
                      schema_source[schema_source.index(
                          '"reclaim_dit_before_vae"'):])

        tree = ast.parse(sampler_source)
        sampler_class = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef)
            and node.name == "MultishotAdvanceSampler")
        run = next(
            node for node in sampler_class.body
            if isinstance(node, ast.FunctionDef) and node.name == "run")
        positional = [arg.arg for arg in run.args.args]
        defaults = dict(zip(positional[-len(run.args.defaults):],
                            run.args.defaults))

        self.assertIn("reclaim_dit_before_vae", positional)
        self.assertIsInstance(defaults["reclaim_dit_before_vae"], ast.Constant)
        self.assertIs(defaults["reclaim_dit_before_vae"].value, False)

        calls = {}
        for node in ast.walk(run):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None)
            if name in {"h3_reclaim_dit_before_vae",
                        "h3_decode_shot_outputs"}:
                calls[name] = node.lineno
        self.assertLess(calls["h3_reclaim_dit_before_vae"],
                        calls["h3_decode_shot_outputs"])

    def test_targeted_unload_preserves_the_model_manager_contract(self):
        model = _FakeModel()
        manager = _TargetedModelManagement(model)
        fake_cuda = types.SimpleNamespace(
            is_available=lambda: True,
            synchronize=mock.Mock(),
        )
        fake_torch = types.SimpleNamespace(cuda=fake_cuda)

        with mock.patch.dict(sys.modules, {"torch": fake_torch}):
            result = VRAM.h3_reclaim_dit_before_vae(True, model, manager)

        self.assertTrue(result["attempted"])
        self.assertTrue(result["success"])
        self.assertEqual(result["device"], "cuda:7")
        self.assertEqual(result["free_before"], 2 * 2**30)
        self.assertEqual(result["free_after"], 10 * 2**30)
        self.assertEqual(result["loaded_before"], 8 * 2**30)
        self.assertEqual(result["loaded_after"], 0)
        fake_cuda.synchronize.assert_called_once_with("cuda:7")
        self.assertIn(("unload", model, True, True), manager.calls)

    def test_old_comfyui_falls_back_to_device_scoped_reclaim(self):
        model = _FakeModel()

        class OldModelManagement:
            def __init__(self):
                self.calls = []
                self.free_values = iter((1 * 2**30, 1 * 2**30,
                                         9 * 2**30, 9 * 2**30))

            def get_free_memory(self, device):
                self.calls.append(("free", device))
                return next(self.free_values)

            def free_memory(self, amount, device):
                self.calls.append(("reclaim", amount, device))
                model.loaded = 0

            def soft_empty_cache(self):
                self.calls.append(("empty",))

        manager = OldModelManagement()
        fake_torch = types.SimpleNamespace(cuda=types.SimpleNamespace(
            is_available=lambda: False,
            synchronize=mock.Mock(),
        ))

        with mock.patch.dict(sys.modules, {"torch": fake_torch}):
            result = VRAM.h3_reclaim_dit_before_vae(True, model, manager)

        self.assertTrue(result["success"])
        self.assertIn(("reclaim", 1e30, "cuda:7"), manager.calls)
        self.assertEqual(model.loaded_size(), 0)

    def test_unload_failure_does_not_block_decode_path(self):
        model = _FakeModel()

        class BrokenModelManagement:
            def get_free_memory(self, _device):
                return 2 * 2**30

            def unload_model_and_clones(self, _model, all_devices=False):
                raise RuntimeError("synthetic unload failure")

        fake_torch = types.SimpleNamespace(cuda=types.SimpleNamespace(
            is_available=lambda: False,
            synchronize=mock.Mock(),
        ))
        with mock.patch.dict(sys.modules, {"torch": fake_torch}):
            result = VRAM.h3_reclaim_dit_before_vae(
                True, model, BrokenModelManagement())

        self.assertTrue(result["attempted"])
        self.assertFalse(result["success"])
        self.assertEqual(model.loaded_size(), 8 * 2**30)


if __name__ == "__main__":
    unittest.main()
