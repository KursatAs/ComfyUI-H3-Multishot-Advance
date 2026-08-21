"""Prompt Builder integration guards for the Faz 3 H3 contract work."""

import unittest

from nodes.h3_prompt_builder import (
    MultishotAdvancePromptBuilder,
    _h3_pb_parse_shots,
    _h3_pb_preset_state,
)
from nodes.h3_prompt_contract import (
    BASE_SECTION_ORDER,
    FULL_REFERENCE_SECTION_ORDER,
    PromptContract,
    parse_prompt,
    shot_declarations,
)


def build_prompt(**overrides):
    values = {
        "project_name": "Builder_Test",
        "subject_name": "the woman in Picture 1",
        "subject_description": "A woman with short dark hair and a blue jacket.",
        "shot_script": "A woman walks through a quiet workshop while the camera tracks beside her.",
        "reference_images": 0,
        "prompt_contract": "base",
    }
    values.update(overrides)
    return MultishotAdvancePromptBuilder().build(**values)


class PromptBuilderClipSemanticsTests(unittest.TestCase):
    def test_nonzero_first_shot_alias_is_rejected_before_header_rebuild(self):
        with self.assertRaisesRegex(
                RuntimeError, "Shot 1.*00:00.000"):
            build_prompt(
                shot_script="[Shot 1] At 5s, She is already walking.",
            )

    def test_time_first_and_seconds_aliases_survive_builder_entry_parsing(self):
        result = build_prompt(
            prompt_contract="full_reference",
            reference_images=1,
            reference_image_role="identity_reference",
            shot_script=(
                "[00:00–00:05] Shot 1 She is walking. "
                "[Shot 2] At 5 seconds, Cut to her hands. "
                "[Shot 3] 00:10-00:15 Cut to a wide view."
            ),
        )
        description = parse_prompt(result[0]).sections[
            "detailed_description"]
        self.assertIn("[Shot 1] She is walking.", description)
        self.assertIn("[Shot 2] At 00:05.000,", description)
        self.assertIn("[Shot 3] At 00:10.000,", description)
        self.assertNotIn("00:00–00:05", description)

    def test_range_headers_compile_to_canonical_builder_shots(self):
        result = build_prompt(
            prompt_contract="full_reference",
            reference_images=1,
            reference_image_role="identity_reference",
            shot_script=(
                "[Shot 1 – 00:00.000 to 00:05.000] She is walking. "
                "[Shot 2 – 00:05.000 to 00:10.000] Cut to her hands. "
                "Continue the motion from [Shot 1]. "
                "[Shot 3 – 00:10.000 to 00:15.000] Cut to a wide view."
            ),
        )
        description = parse_prompt(result[0]).sections[
            "detailed_description"]
        self.assertIn("[Shot 1] She is walking.", description)
        self.assertIn("[Shot 2] At 00:05.000,", description)
        self.assertIn("[Shot 3] At 00:10.000,", description)
        self.assertIn("from [Shot 1]", description)
        self.assertEqual(
            [int(match.group("number"))
             for match in shot_declarations(description)],
            [1, 2, 3],
        )

    def test_every_independent_clip_restarts_at_shot_1(self):
        result = build_prompt(
            shot_script=(
                "[Shot 7] A woman enters a workshop.\n"
                "[Shot 8] At 00:02.000, Cut to her hand opening a cabinet.\n"
                "---\n"
                "[Shot 9] She examines the object inside the cabinet."
            ),
        )
        clips = _h3_pb_parse_shots(result[0])
        first = parse_prompt(clips[0]).sections[
            "integrated_multimodal_description"]
        second = parse_prompt(clips[1]).sections[
            "integrated_multimodal_description"]
        self.assertIn("[Shot 1]", first)
        self.assertIn("[Shot 2] At 00:02.000,", first)
        self.assertNotIn("[Shot 7]", first)
        self.assertEqual(second.count("[Shot 1]"), 1)
        self.assertNotIn("[Shot 2]", second)
        self.assertNotIn("[Shot 9]", second)

    def test_base_builder_output_has_only_three_canonical_sections(self):
        prompt = build_prompt()[0]
        parsed = parse_prompt(prompt)
        self.assertEqual(parsed.contract, PromptContract.BASE)
        self.assertEqual(parsed.section_order, BASE_SECTION_ORDER)
        self.assertIsNone(parsed.alignment)
        self.assertTrue(
            parsed.sections["integrated_multimodal_description"].startswith(
                "[Shot 1]"))

    def test_cross_references_are_not_renumbered_as_phantom_shots(self):
        result = build_prompt(
            prompt_contract="full_reference",
            reference_images=1,
            reference_image_role="identity_reference",
            shot_script=(
                "[Shot 1] A woman enters a workshop. "
                "[Shot 2] At 00:03.000, Cut to a closer view. "
                "Maintain continuity from [Shot 1]. "
                "[Shot 3] At 00:06.000, Cut to the final view. "
                "Preserve the transformation across [Shot 2] and [Shot 3]."
            ),
        )
        description = parse_prompt(result[0]).sections[
            "detailed_description"]
        self.assertEqual(
            [int(match.group("number"))
             for match in shot_declarations(description)],
            [1, 2, 3],
        )
        self.assertIn("from [Shot 1]", description)
        self.assertIn("across [Shot 2] and [Shot 3]", description)
        self.assertNotIn("[Shot 4]", description)
        self.assertNotIn("[Shot 5]", description)


class PromptBuilderReferenceContractTests(unittest.TestCase):
    def test_full_reference_output_has_exact_six_section_order(self):
        prompt = build_prompt(
            prompt_contract="full_reference",
            reference_images=1,
            reference_image_role="identity_reference",
        )[0]
        parsed = parse_prompt(prompt)
        self.assertEqual(parsed.contract, PromptContract.FULL_REFERENCE)
        self.assertEqual(parsed.section_order, FULL_REFERENCE_SECTION_ORDER)
        self.assertIsNone(parsed.alignment)

    def test_identity_picture_is_subject_source_not_standalone_entry(self):
        prompt = build_prompt(
            prompt_contract="full_reference",
            reference_images=1,
            reference_image_role="identity_reference",
        )[0]
        parsed = parse_prompt(prompt)
        definitions = parsed.sections["subject_definitions"]
        retention = parsed.sections["retention_analysis"]
        self.assertIn("<Picture 1>", definitions.splitlines()[0])
        self.assertFalse(any(
            line.startswith("<Picture 1>") for line in definitions.splitlines()))
        self.assertFalse(any(
            line.startswith("<Picture 1>:") for line in retention.splitlines()))

    def test_concrete_and_storyboard_pictures_are_standalone(self):
        cases = (
            ("first_frame_anchor", "is the concrete first-frame", "fully_preserved"),
            ("last_frame_anchor", "is the concrete final-frame", "fully_preserved"),
            ("storyboard_reference", "is a storyboard and composition", "weak_reference"),
        )
        for role, definition_text, marker in cases:
            with self.subTest(role=role):
                prompt = build_prompt(
                    prompt_contract="full_reference",
                    reference_images=1,
                    reference_image_role=role,
                )[0]
                parsed = parse_prompt(prompt)
                definitions = parsed.sections["subject_definitions"]
                retention = parsed.sections["retention_analysis"]
                self.assertIn("<Picture 1> " + definition_text, definitions)
                self.assertIn("<Picture 1>: " + marker + " -", retention)
                self.assertIsNone(parsed.alignment)

    def test_video_task_type_comes_from_explicit_role(self):
        structural = build_prompt(
            prompt_contract="full_reference",
            reference_videos=1,
            reference_video_role="video_structure_reference",
        )[0]
        continuation = build_prompt(
            prompt_contract="full_reference",
            reference_videos=1,
            reference_video_role="video_continuation_source",
        )[0]
        structural_summary = parse_prompt(structural).sections["summary"]
        continuation_summary = parse_prompt(continuation).sections["summary"]
        self.assertTrue(structural_summary.startswith("[reference generation]"))
        self.assertNotIn("video continuation", structural_summary)
        self.assertTrue(continuation_summary.startswith("[video continuation]"))

    def test_visible_refs_never_use_audio_only_reference_marker(self):
        prompt = build_prompt(
            prompt_contract="full_reference",
            reference_images=1,
            reference_image_role="storyboard_reference",
            reference_videos=1,
            reference_video_role="video_structure_reference",
        )[0]
        retention = parse_prompt(prompt).sections["retention_analysis"]
        self.assertNotIn("<Picture 1>: reference -", retention)
        self.assertNotIn("<Video 1>: reference -", retention)


class PromptBuilderMigrationTests(unittest.TestCase):
    def test_prompt_controls_are_grouped_before_multiline_text_fields(self):
        required = list(MultishotAdvancePromptBuilder.INPUT_TYPES()["required"])
        self.assertEqual(required, [
            "project_name",
            "project_picker",
            "subject_name",
            "identity_mode",
            "prompt_contract",
            "task_mode",
            "reference_images",
            "reference_image_groups",
            "reference_image_role",
            "reference_videos",
            "reference_video_role",
            "reference_video_audio_role",
            "reference_audios",
            "global_placement",
            "style_preset",
            "shot_template",
            "camera_preset",
            "shot_count",
            "speech_policy",
            "subject_description",
            "retention_focus",
            "secondary_subjects",
            "global_prompt",
            "style_prompt",
            "soundscape_prompt",
            "music_prompt",
            "shot_script",
            "external_prompt_import_hash",
            "external_prompt_import_payload",
        ])

    def test_legacy_preset_gains_safe_role_and_contract_defaults(self):
        migrated = _h3_pb_preset_state({
            "shot_template": "H3 reference sections",
            "reference_videos": 1,
        }, "1.1.1")
        self.assertEqual(migrated["prompt_contract"], "full_reference")
        self.assertEqual(migrated["task_mode"], "auto")
        self.assertEqual(
            migrated["reference_video_role"], "video_structure_reference")
        self.assertEqual(migrated["external_prompt_import_payload"], "")
        self.assertEqual(
            migrated["reference_video_audio_role"], "voice_timbre_reference")

    def test_builder_state_carries_intent_but_reports_resolved_contract(self):
        state = build_prompt(
            prompt_contract="auto",
            task_mode="FL2VA",
            reference_images=1,
            reference_image_role="identity_reference",
        )[2]
        self.assertEqual(state["version"], 6)
        self.assertEqual(state["prompt_contract"], "auto")
        self.assertEqual(state["resolved_prompt_contract"], "full_reference")
        self.assertEqual(state["task_mode"], "FL2VA")


if __name__ == "__main__":
    unittest.main()
