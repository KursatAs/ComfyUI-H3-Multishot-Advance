"""Conditioning transport tests for canonical base and full-reference paths."""

import contextlib
import io
import unittest
from unittest import mock

from nodes.h3_prompt_contract import (
    H3PromptContractError,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
)
from nodes.h3_sampler_conditioning import h3_build_shot_conditioning
from nodes.h3_sampler_refs import h3_bind_full_reference_keyframes


class FakeLatent:
    shape = (1, 4, 1, 4, 4)


class FakeVAE:
    @staticmethod
    def encode(_image):
        return FakeLatent()


class FakeMiniMax:
    @staticmethod
    def _resize(image, _width, _height, _method):
        return image


class FakeNodeHelpers:
    @staticmethod
    def conditioning_set_values(conditioning, values):
        return conditioning, values


class RecordingClip:
    def __init__(self):
        self.calls = []

    def tokenize(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        return "tokens"

    @staticmethod
    def encode_from_tokens_scheduled(tokens):
        return "conditioning", tokens


def build_conditioning(clip, ref_items, kf_vision, keyframes, registry,
                       ref_blocks=None, capture_console=False,
                       prompt_builder_state=None):
    console = io.StringIO()
    with contextlib.redirect_stdout(console):
        result = h3_build_shot_conditioning(
            clip=clip,
            node_helpers=FakeNodeHelpers(),
            mmh3=FakeMiniMax(),
            video_vae=FakeVAE(),
            prompt="[Shot 1] A subject crosses the room.",
            si=0,
            ref_items=ref_items,
            ref_blocks=list(ref_blocks or []),
            kf_vision=kf_vision,
            keyframes=keyframes,
            reference_registry=registry,
            reference_subjects="",
            two_pass_upscale=False,
            width=64,
            height=64,
            frame_count=24,
            join_anchor_noise=0.0,
            shot_seed=0,
            speech_active=True,
            prompt_builder_state=prompt_builder_state,
        )
    if capture_console:
        return result, console.getvalue()
    return result


def first_keyframe(image="first-frame"):
    return {
        "resolved_frame_index": 0,
        "image": image,
        "reference_role": "concrete_first_frame",
        "reference_source": "first_frame",
    }


class ConditioningTransportTests(unittest.TestCase):
    def test_console_reports_metadata_without_full_prompt_text(self):
        clip = RecordingClip()
        _result, console = build_conditioning(
            clip,
            [],
            [],
            [],
            ReferenceRegistry(),
            capture_console=True,
        )

        self.assertIn("effective prompt | clip 1", console)
        self.assertNotIn("A subject crosses the room", console)
        self.assertNotIn("effective prompt text", console)

    def test_base_keyframe_uses_images_transport(self):
        clip = RecordingClip()
        keyframe = first_keyframe()
        build_conditioning(
            clip, [], ["first-frame"], [keyframe], ReferenceRegistry())
        self.assertEqual(len(clip.calls), 1)
        self.assertEqual(clip.calls[0][1], {"images": ["first-frame"]})

    def test_independent_base_and_full_reference_paths_are_rejected(self):
        clip = RecordingClip()
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity",
        )
        references = [{"type": "image", "data": "identity-reference"}]
        with self.assertRaisesRegex(
                H3PromptContractError, "Picture label namespace"):
            build_conditioning(
                clip,
                references,
                ["first-frame"],
                [first_keyframe()],
                registry,
            )

    def test_reference_items_are_used_when_keyframes_are_absent(self):
        clip = RecordingClip()
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity",
        )
        references = [{"type": "image", "data": "identity-reference"}]
        build_conditioning(clip, references, [], [], registry)
        self.assertEqual(len(clip.calls), 1)
        self.assertEqual(
            clip.calls[0][1], {"minimax_ref_items": references})

    def test_stale_builder_contract_warns_without_stopping_conditioning(self):
        clip = RecordingClip()
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity",
        )
        references = [{"type": "image", "data": "identity-reference"}]
        with mock.patch(
                "nodes.h3_sampler_conditioning._h3_warning") as notify:
            _result, console = build_conditioning(
                clip,
                references,
                [],
                [],
                registry,
                capture_console=True,
                prompt_builder_state={
                    "prompt_contract": "base",
                    "task_mode": "auto",
                    "reference_images": 1,
                    "reference_image_role": "identity_reference",
                },
            )

        self.assertEqual(
            clip.calls[0][1], {"minimax_ref_items": references})
        self.assertIn(
            "builder_contract_runtime_autocorrected", console)
        notify.assert_called_once()
        self.assertEqual(
            notify.call_args.kwargs["topic"], "prompt_builder")

    def test_full_reference_keyframe_uses_one_registry_transport(self):
        clip = RecordingClip()
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity",
        )
        references = [{"type": "image", "data": "identity-reference"}]
        keyframes = [first_keyframe()]
        h3_bind_full_reference_keyframes(references, registry, keyframes)
        build_conditioning(clip, references, [], keyframes, registry)
        self.assertEqual(len(clip.calls), 1)
        self.assertEqual(
            clip.calls[0][1], {"minimax_ref_items": references})
        self.assertEqual(registry.labels(), ("<Picture 1>", "<Picture 2>"))


if __name__ == "__main__":
    unittest.main()
