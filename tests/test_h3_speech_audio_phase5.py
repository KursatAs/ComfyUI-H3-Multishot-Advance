"""Phase 5 structured speech and independent audio-role tests."""

import unittest

from nodes.h3_prompt_builder import MultishotAdvancePromptBuilder
from nodes.h3_prompt_contract import (
    BaseTaskMode,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
    parse_prompt,
)
from nodes.h3_prompt_importer import import_external_prompt
from nodes.h3_sampler_prompt_runtime import h3_compile_effective_prompt
from nodes.h3_sampler_refs import h3_build_shot_refs
from nodes.h3_speech_guard import h3_detect_foreground_speech


class FakeBatch:
    def __init__(self, count):
        self.shape = (count, 64, 64, 3)

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(self.shape[0])
            return FakeBatch(len(range(start, stop, step)))
        if isinstance(key, list):
            return FakeBatch(len(key))
        return FakeBatch(1)


class FakeLatent:
    shape = (1, 1, 2, 4, 4)


class FakeMiniMax:
    FPS = 24

    @staticmethod
    def _resize(value, _width, _height, _method):
        return value

    @staticmethod
    def adapt_canvas(width, height):
        return width, height

    @staticmethod
    def _encode_ref_audio(_audio_vae, _audio):
        return FakeLatent(), 4


class FakeVideoVae:
    @staticmethod
    def encode(_value):
        return FakeLatent()


def build_video_refs(*, speech_active, audio, audio_role):
    return h3_build_shot_refs(
        FakeMiniMax(), FakeVideoVae(), object(), 0, 64, 64,
        0, None, [], [], None, FakeBatch(24), audio,
        "first_frame", None,
        speech_active=speech_active,
        reference_video_audio_role=audio_role,
    )


class StructuredSpeechDetectionTests(unittest.TestCase):
    def test_quoted_on_screen_text_does_not_activate_speech(self):
        active, reason = h3_detect_foreground_speech(
            'A neon sign reads "OPEN ALL NIGHT" above the doorway.')
        self.assertFalse(active)
        self.assertEqual(reason, "no speech cue")

    def test_dialogue_tag_has_first_priority(self):
        active, reason = h3_detect_foreground_speech(
            "Ambient sound only. <d>[English] Open the door.</d>")
        self.assertTrue(active)
        self.assertEqual(reason, "dialogue tag")

    def test_stable_speaker_event_activates_speech(self):
        active, reason = h3_detect_foreground_speech(
            "(S2) turns toward the camera before the reply.")
        self.assertTrue(active)
        self.assertEqual(reason, "speaker event")


class PositiveSilentPolicyTests(unittest.TestCase):
    def test_runtime_keeps_silent_policy_inside_canonical_sections(self):
        effective = h3_compile_effective_prompt(
            "[Shot 1] A woman watches the rain through a window.",
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=False,
        )
        parsed = parse_prompt(effective.text)
        description = parsed.sections["integrated_multimodal_description"]
        soundscape = parsed.sections["overall_soundscape"]
        self.assertIn("naturally closed mouth", description)
        self.assertIn("synchronized environmental ambience", soundscape)
        lowered = effective.text.casefold()
        for forbidden in (
                "no speech", "no dialogue", "no voiceover", "no singing",
                "lip-synced words"):
            self.assertNotIn(forbidden, lowered)

    def test_builder_force_silent_uses_positive_description_and_soundscape(self):
        prompt = MultishotAdvancePromptBuilder().build(
            project_name="Phase5",
            subject_name="the woman",
            subject_description="A woman in a dark coat.",
            shot_script="She watches rain move across the glass.",
            reference_images=0,
            prompt_contract="base",
            speech_policy="force_silent",
        )[0]
        parsed = parse_prompt(prompt)
        self.assertIn(
            "naturally closed mouth",
            parsed.sections["integrated_multimodal_description"],
        )
        self.assertIn(
            "synchronized environmental ambience",
            parsed.sections["overall_soundscape"],
        )
        self.assertNotIn("no dialogue", prompt.casefold())


class AudioRoleRuntimeTests(unittest.TestCase):
    def test_builder_emits_voice_audio_label_only_for_speaking_clip(self):
        script = MultishotAdvancePromptBuilder().build(
            project_name="Phase5_Voice",
            subject_name="the woman in Picture 1",
            subject_description="A woman in a dark coat.",
            shot_script=(
                'A neon sign reading "OPEN" flickers behind her.\n---\n'
                "<d>[English] Open the door.</d>"
            ),
            reference_images=1,
            reference_image_role="identity_reference",
            reference_audios=1,
            prompt_contract="full_reference",
            reference_video_audio_role="voice_timbre_reference",
        )[0]
        silent, speaking = script.split("\n\n---\n\n")
        self.assertNotIn("<Audio 1>", silent)
        self.assertIn("<Audio 1>", speaking)

    def test_builder_and_importer_preserve_explicit_ambience_role(self):
        prompt = MultishotAdvancePromptBuilder().build(
            project_name="Phase5_Audio",
            subject_name="the main subject",
            subject_description="A traveler in a dark corridor.",
            shot_script="The traveler crosses the corridor.",
            reference_images=0,
            reference_audios=1,
            prompt_contract="full_reference",
            reference_video_audio_role="ambience_reference",
        )[0]
        parsed = parse_prompt(prompt)
        self.assertIn(
            "<Audio 1> is an environmental ambience reference",
            parsed.sections["subject_definitions"],
        )
        self.assertIn(
            "<Audio 1>: reference -",
            parsed.sections["retention_analysis"],
        )
        imported = import_external_prompt(prompt)
        self.assertEqual(
            imported["reference_video_audio_role"], "ambience_reference")

    def test_voice_block_is_registered_only_for_speech_active_clip(self):
        silent = h3_build_shot_refs(
            None, None, None, 0, 64, 64, 0, None, [], [],
            {"kind": "audio"}, None, None, "first_frame", None,
            speech_active=False,
        )[2]
        speaking = h3_build_shot_refs(
            None, None, None, 0, 64, 64, 0, None, [], [],
            {"kind": "audio"}, None, None, "first_frame", None,
            speech_active=True,
        )[2]
        self.assertEqual(silent.count(ReferenceKind.AUDIO), 0)
        self.assertEqual(speaking.count(ReferenceKind.AUDIO), 1)
        self.assertEqual(
            speaking.bindings[0].role,
            ReferenceRole.VOICE_TIMBRE_REFERENCE,
        )

    def test_missing_real_audio_never_creates_audio_marker(self):
        items, _blocks, registry = build_video_refs(
            speech_active=True,
            audio=None,
            audio_role="voice_timbre_reference",
        )
        self.assertEqual([item["type"] for item in items], ["video"])
        self.assertEqual(registry.count(ReferenceKind.AUDIO), 0)

    def test_voice_timbre_audio_is_withheld_from_silent_clip(self):
        items, _blocks, registry = build_video_refs(
            speech_active=False,
            audio={"waveform": object(), "sample_rate": 32000},
            audio_role="voice_timbre_reference",
        )
        self.assertEqual([item["type"] for item in items], ["video"])
        self.assertEqual(registry.count(ReferenceKind.AUDIO), 0)

    def test_ambience_audio_can_condition_silent_clip_independently(self):
        items, _blocks, registry = build_video_refs(
            speech_active=False,
            audio={"waveform": object(), "sample_rate": 32000},
            audio_role="ambience_reference",
        )
        self.assertEqual([item["type"] for item in items], ["audio", "video"])
        audio_binding = next(
            item for item in registry.bindings
            if item.kind == ReferenceKind.AUDIO)
        video_binding = next(
            item for item in registry.bindings
            if item.kind == ReferenceKind.VIDEO)
        self.assertEqual(audio_binding.role, ReferenceRole.AMBIENCE_REFERENCE)
        self.assertEqual(
            video_binding.role, ReferenceRole.VIDEO_STRUCTURE_REFERENCE)


if __name__ == "__main__":
    unittest.main()
