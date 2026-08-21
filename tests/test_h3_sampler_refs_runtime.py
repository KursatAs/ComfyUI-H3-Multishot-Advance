"""Runtime reference and concrete-keyframe preparation tests."""

import unittest
from unittest import mock

from nodes.h3_prompt_contract import ReferenceKind, ReferenceRegistry, ReferenceRole
from nodes.h3_sampler_refs import (
    h3_bind_full_reference_keyframes,
    h3_build_shot_keyframes,
    h3_build_shot_refs,
    h3_validate_keyframe_inputs,
)


class FakeBatch:
    def __init__(self, count):
        self.shape = (count, 64, 64, 3)

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(self.shape[0])
            return FakeBatch(len(range(start, stop, step)))
        return FakeBatch(1)


class FakeMiniMax:
    @staticmethod
    def _resize(image, _width, _height, _method):
        return image


def build_keyframes(**overrides):
    values = {
        "mmh3": FakeMiniMax(),
        "si": 0,
        "continuity": "cut",
        "keyframe_images": None,
        "first_frame": None,
        "last_frame": None,
        "total_shots": 1,
        "last_tail": None,
        "width": 64,
        "height": 64,
        "frame_count": 24,
        "frames_per_shot": 24,
        "tail_k": 0,
        "handoff_depth": "block",
        "end_anchor": False,
        "house_frame": None,
        "dbg_pins": [],
    }
    values.update(overrides)
    return h3_build_shot_keyframes(**values)


class KeyframeInputValidationTests(unittest.TestCase):
    def test_flf_chain_requires_exact_n_plus_one_boundaries(self):
        with self.assertRaisesRegex(ValueError, r"exactly N\+1"):
            h3_validate_keyframe_inputs(
                "flf_chain", 3, FakeBatch(3), None, None)
        h3_validate_keyframe_inputs(
            "flf_chain", 3, FakeBatch(4), None, None)

    def test_flf_chain_ignores_parallel_first_last_inputs_with_warning(self):
        with mock.patch("nodes.h3_sampler_refs._h3_warning") as warning:
            h3_validate_keyframe_inputs(
                "flf_chain", 1, FakeBatch(2), FakeBatch(1), None)
        warning.assert_called_once()

    def test_unused_keyframe_images_are_ignored_with_warning(self):
        with mock.patch("nodes.h3_sampler_refs._h3_warning") as warning:
            h3_validate_keyframe_inputs(
                "cut", 1, FakeBatch(2), None, None)
        warning.assert_called_once()


class ConcreteKeyframePreparationTests(unittest.TestCase):
    def test_seamless_tail_patch_conflict_falls_back_to_first_anchor(self):
        status = lambda: {"layout": "foreign.patch", "registered": "pack"}
        ensure = lambda verbose=False: (False, "not available")
        with mock.patch(
                "nodes.h3_sampler_refs._load_interior_keyframe_patch",
                return_value=(status, ensure)), mock.patch(
                    "nodes.h3_sampler_refs._h3_warning") as warning:
            _vision, keyframes = build_keyframes(
                si=1,
                total_shots=2,
                continuity="seamless_tail",
                last_tail=FakeBatch(12),
                tail_k=2,
            )
        self.assertEqual(len(keyframes), 1)
        self.assertEqual(keyframes[0]["resolved_frame_index"], 0)
        warning.assert_called_once()

    def test_explicit_first_and_last_frames_form_fl2va_pair(self):
        vision, keyframes = build_keyframes(
            first_frame=FakeBatch(1),
            last_frame=FakeBatch(1),
        )
        self.assertEqual(len(vision), 2)
        self.assertEqual(
            [item["reference_role"] for item in keyframes],
            ["concrete_first_frame", "concrete_last_frame"],
        )
        self.assertEqual(
            [item["resolved_frame_index"] for item in keyframes], [0, 23])

    def test_generated_previous_tail_is_next_clip_first_frame(self):
        vision, keyframes = build_keyframes(
            si=1,
            total_shots=2,
            continuity="first_frame",
            last_tail=FakeBatch(5),
        )
        self.assertEqual(len(vision), 1)
        self.assertEqual(keyframes[0]["reference_role"], "concrete_first_frame")
        self.assertEqual(keyframes[0]["reference_source"], "previous_tail:1")

    def test_explicit_last_frame_takes_precedence_over_end_anchor(self):
        vision, keyframes = build_keyframes(
            si=1,
            total_shots=2,
            last_frame=FakeBatch(1),
            end_anchor=True,
            house_frame=FakeBatch(1),
        )
        self.assertEqual(len(vision), 1)
        self.assertEqual(len(keyframes), 1)
        self.assertEqual(keyframes[0]["reference_source"], "last_frame")

    def test_full_reference_keyframes_extend_one_registry(self):
        _, keyframes = build_keyframes(
            first_frame=FakeBatch(1),
            last_frame=FakeBatch(1),
        )
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity",
        )
        ref_items = [{"type": "image", "data": FakeBatch(1)}]
        count = h3_bind_full_reference_keyframes(
            ref_items, registry, keyframes)
        self.assertEqual(count, 2)
        self.assertEqual(registry.labels(), (
            "<Picture 1>", "<Picture 2>", "<Picture 3>"))
        self.assertEqual(len(ref_items), 3)
        self.assertEqual(
            [item["reference_label"] for item in keyframes],
            ["<Picture 2>", "<Picture 3>"],
        )


class BuilderReferenceRoleTests(unittest.TestCase):
    def test_storyboard_intent_marks_operator_picture_as_storyboard(self):
        _items, _blocks, registry = h3_build_shot_refs(
            None, None, None, 0, 64, 64, 0, None,
            [{"type": "image"}], [{"kind": "image"}], None,
            None, None, "first_frame", None,
            speech_active=False,
            reference_image_role="storyboard_reference",
        )
        self.assertEqual(
            registry.bindings[0].role,
            ReferenceRole.STORYBOARD_REFERENCE,
        )


if __name__ == "__main__":
    unittest.main()
