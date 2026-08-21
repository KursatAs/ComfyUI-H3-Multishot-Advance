"""Phase 6 cartridge metadata and central registry integration tests."""

import unittest

from nodes.h3_cartridge import (
    CARTRIDGE_METADATA_TYPE,
    build_cartridge_metadata,
    build_subject_block,
)
from nodes.h3_prompt_builder import MultishotAdvancePromptBuilder
from nodes.h3_prompt_contract import parse_prompt


class CartridgeRegistryIntegrationTests(unittest.TestCase):
    def test_compatibility_fragment_has_no_fixed_runtime_reference_labels(self):
        fragment = build_subject_block(
            "Ari", "short silver hair and a dark field jacket", "calm alto")
        self.assertIn("<Subject 1>", fragment)
        self.assertNotIn("<Picture ", fragment)
        self.assertNotIn("<Audio ", fragment)
        self.assertNotIn("(S1)", fragment)

    def test_typed_metadata_contains_role_intent_without_indices(self):
        metadata = build_cartridge_metadata(
            "Ari",
            "short silver hair and a dark field jacket",
            "S1",
            "calm alto",
            "an industrial control room",
            3,
        )
        self.assertEqual(metadata["type"], CARTRIDGE_METADATA_TYPE)
        self.assertEqual(metadata["audio_role"], "voice_timbre_reference")
        self.assertEqual(metadata["available_reference_images"], 3)
        self.assertNotIn("<Picture", str(metadata))
        self.assertNotIn("<Audio", str(metadata))

    def test_builder_assigns_picture_and_audio_labels_from_declared_registry(self):
        metadata = build_cartridge_metadata(
            "Ari",
            "short silver hair, grey eyes, and a dark field jacket",
            "S1",
            "calm alto",
            "",
            1,
        )
        result = MultishotAdvancePromptBuilder().build(
            project_name="Cartridge_Phase6",
            subject_name="ignored while metadata is connected",
            subject_description="ignored while metadata is connected",
            shot_script="(S1) <d>[English] The signal is stable.</d>",
            reference_images=1,
            reference_image_role="identity_reference",
            reference_audios=1,
            prompt_contract="full_reference",
            reference_video_audio_role="voice_timbre_reference",
            cartridge_metadata=metadata,
        )
        parsed = parse_prompt(result[0])
        definitions = parsed.sections["subject_definitions"]
        self.assertIn("<subject 1> is ari", definitions.casefold())
        self.assertIn("<Picture 1>", definitions)
        self.assertIn(
            "<Audio 1> is a voice-timbre reference",
            definitions,
        )
        self.assertEqual(result[2]["cartridge_name"], "Ari")
        self.assertEqual(
            result[2]["cartridge_available_reference_images"], 1)


if __name__ == "__main__":
    unittest.main()
