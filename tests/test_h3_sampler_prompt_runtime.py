"""Runtime prompt compilation tests for sampler-resolved H3 contracts."""

import unittest

from nodes.h3_prompt_contract import (
    I2VA_ALIGNMENT,
    BaseTaskMode,
    H3PromptContractError,
    PromptContract,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
    parse_prompt,
    shot_declarations,
)
from nodes.h3_sampler_prompt_runtime import (
    h3_compile_effective_prompt,
    h3_validate_builder_intent,
)


def identity_registry():
    registry = ReferenceRegistry()
    registry.register(
        ReferenceKind.PICTURE,
        ReferenceRole.IDENTITY_SOURCE,
        "identity",
    )
    return registry


class RuntimeBasePromptTests(unittest.TestCase):
    def test_seconds_and_short_timecodes_become_canonical_at_runtime(self):
        source = (
            "[Shot 1] At 0s, She is walking. "
            "[Shot 2] At 0:05.5, Cut to a wide view."
        )
        effective = h3_compile_effective_prompt(
            source,
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=10.0,
            speech_active=True,
        )
        description = parse_prompt(effective.text).sections[
            "integrated_multimodal_description"]
        self.assertTrue(description.startswith("[Shot 1] She is walking."))
        self.assertIn("[Shot 2] At 00:05.500,", description)

    def test_range_headers_become_canonical_runtime_shots(self):
        source = (
            "[Shot 1 – 00:00.000 to 00:05.000] She is walking. "
            "[Shot 2 – 00:05.000 to 00:10.000] Cut to a wide view."
        )
        effective = h3_compile_effective_prompt(
            source,
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=10.0,
            speech_active=True,
        )
        description = parse_prompt(effective.text).sections[
            "integrated_multimodal_description"]
        self.assertIn("[Shot 1] She is walking.", description)
        self.assertIn("[Shot 2] At 00:05.000,", description)
        self.assertNotIn("00:00.000 to 00:05.000", description)
        self.assertNotIn("00:05.000 to 00:10.000", description)

    def test_unstructured_prompt_becomes_canonical_t2va(self):
        effective = h3_compile_effective_prompt(
            "A woman walks through a foggy factory.",
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        parsed = parse_prompt(effective.text)
        self.assertEqual(effective.contract, PromptContract.BASE)
        self.assertEqual(parsed.task_mode, BaseTaskMode.T2VA)
        self.assertTrue(
            parsed.sections["integrated_multimodal_description"].startswith(
                "[Shot 1]"))

    def test_actual_runtime_mode_replaces_stale_alignment(self):
        source = (
            I2VA_ALIGNMENT
            + "\n\nintegrated_multimodal_description:\n"
            + "[Shot 1] A woman crosses the room.\n\n"
            + "overall_soundscape:\nFootsteps and room tone.\n\n"
            + "non_diegetic_music:\nN/A"
        )
        effective = h3_compile_effective_prompt(
            source,
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertFalse(effective.text.startswith(I2VA_ALIGNMENT))
        self.assertEqual(parse_prompt(effective.text).task_mode, BaseTaskMode.T2VA)

    def test_independent_builder_shot_number_is_normalized(self):
        effective = h3_compile_effective_prompt(
            "[Shot 3] A woman opens a steel door.",
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertIn("[Shot 1]", effective.text)
        self.assertNotIn("[Shot 3]", effective.text)

    def test_runtime_ignores_inline_shot_cross_references(self):
        source = (
            "[Shot 1] A woman enters a workshop. "
            "[Shot 2] At 00:03.000, Cut to her hand. "
            "Maintain continuity across [Shot 1] and [Shot 2]."
        )
        effective = h3_compile_effective_prompt(
            source,
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        description = parse_prompt(effective.text).sections[
            "integrated_multimodal_description"]
        self.assertEqual(
            [int(match.group("number"))
             for match in shot_declarations(description)],
            [1, 2],
        )

    def test_explicit_builder_task_is_autocorrected_to_runtime_tensors(self):
        effective = h3_compile_effective_prompt(
            "A woman walks through a workshop.",
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        warnings = h3_validate_builder_intent(effective, {
            "prompt_contract": "base",
            "task_mode": "FL2VA",
        })
        self.assertEqual(
            [warning.code for warning in warnings],
            ["builder_task_runtime_autocorrected"],
        )
        self.assertIn("runtime task was used", warnings[0].message)


class RuntimeFullReferencePromptTests(unittest.TestCase):
    def test_identity_reference_builds_six_section_prompt(self):
        registry = identity_registry()
        effective = h3_compile_effective_prompt(
            "[Shot 1] A woman looks toward the camera.",
            registry,
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        parsed = parse_prompt(effective.text)
        self.assertEqual(effective.contract, PromptContract.FULL_REFERENCE)
        self.assertEqual(parsed.contract, PromptContract.FULL_REFERENCE)
        self.assertIn("<Picture 1>", parsed.sections["subject_definitions"])
        picture_lines = [
            line for line in parsed.sections["subject_definitions"].splitlines()
            if line.startswith("<Picture 1>")
        ]
        self.assertEqual(picture_lines, [])

    def test_explicit_builder_contract_is_autocorrected_to_runtime_refs(self):
        effective = h3_compile_effective_prompt(
            "A woman walks through a workshop.",
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        warnings = h3_validate_builder_intent(effective, {
            "prompt_contract": "base",
            "task_mode": "FL2VA",
        })
        self.assertEqual(
            [warning.code for warning in warnings],
            [
                "builder_contract_runtime_autocorrected",
                "builder_task_runtime_autocorrected",
            ],
        )
        self.assertIn("runtime contract was used", warnings[0].message)
        self.assertIn("stale task intent was ignored", warnings[1].message)
        self.assertEqual(h3_validate_builder_intent(effective, {
            "prompt_contract": "auto",
            "task_mode": "auto",
        }), ())

    def test_explicit_builder_video_role_must_match_runtime_registry(self):
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.VIDEO,
            ReferenceRole.VIDEO_CONTINUATION_SOURCE,
            "continuation_source",
        )
        effective = h3_compile_effective_prompt(
            "A subject continues moving through the same corridor.",
            registry,
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        h3_validate_builder_intent(effective, {
            "prompt_contract": "full_reference",
            "task_mode": "auto",
            "reference_videos": 1,
            "reference_video_role": "video_continuation_source",
        }, registry)
        warnings = h3_validate_builder_intent(effective, {
            "prompt_contract": "full_reference",
            "task_mode": "auto",
            "reference_videos": 1,
            "reference_video_role": "video_structure_reference",
        }, registry)
        self.assertEqual(
            [warning.code for warning in warnings],
            ["builder_video_role_runtime_autocorrected"],
        )

    def test_explicit_builder_picture_roles_must_match_runtime_registry(self):
        cases = (
            ("first_frame_anchor", ReferenceRole.CONCRETE_FIRST_FRAME),
            ("last_frame_anchor", ReferenceRole.CONCRETE_LAST_FRAME),
            ("storyboard_reference", ReferenceRole.STORYBOARD_REFERENCE),
        )
        for image_role, runtime_role in cases:
            with self.subTest(image_role=image_role):
                registry = ReferenceRegistry()
                registry.register(
                    ReferenceKind.PICTURE,
                    runtime_role,
                    image_role,
                )
                effective = h3_compile_effective_prompt(
                    "A subject moves through a controlled composition.",
                    registry,
                    base_mode=None,
                    duration_seconds=8.0,
                    speech_active=True,
                )
                h3_validate_builder_intent(effective, {
                    "prompt_contract": "full_reference",
                    "task_mode": "auto",
                    "reference_images": 1,
                    "reference_image_role": image_role,
                }, registry)
                warnings = h3_validate_builder_intent(effective, {
                    "prompt_contract": "full_reference",
                    "task_mode": "auto",
                    "reference_images": 1,
                    "reference_image_role": "identity_reference",
                }, registry)
                self.assertEqual(
                    [warning.code for warning in warnings],
                    ["builder_picture_role_runtime_autocorrected"],
                )

    def test_invalid_builder_metadata_is_ignored_with_warnings(self):
        effective = h3_compile_effective_prompt(
            "A woman walks through a workshop.",
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        warnings = h3_validate_builder_intent(effective, {
            "prompt_contract": "full_reference",
            "task_mode": "NOT_A_REAL_MODE",
            "reference_images": "not-an-integer",
        }, identity_registry())
        self.assertEqual(
            [warning.code for warning in warnings],
            [
                "builder_task_runtime_autocorrected",
                "invalid_builder_reference_count_ignored",
            ],
        )

    def test_existing_identity_picture_entry_is_folded_into_subject_source(self):
        source = (
            "subject_definitions:\n"
            "<Subject 1> is the woman in <Picture 1>.\n"
            "<Picture 1> is a reference photograph of <Subject 1>.\n\n"
            "summary:\n[reference generation] The target follows <Subject 1>.\n\n"
            "retention_analysis:\n"
            "<Subject 1> (appears in [Shot 1]): fully_preserved - identity.\n"
            "<Picture 1>: fully_preserved - appearance.\n\n"
            "detailed_description:\nCinematic style. [Shot 1] She looks up.\n\n"
            "overall_soundscape:\nNatural room tone.\n\n"
            "non_diegetic_music:\nN/A"
        )
        effective = h3_compile_effective_prompt(
            source,
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        parsed = parse_prompt(effective.text)
        self.assertFalse(any(
            line.startswith("<Picture 1>")
            for line in parsed.sections["subject_definitions"].splitlines()
        ))
        self.assertNotIn(
            "<Picture 1>:", parsed.sections["retention_analysis"])

    def test_keyframe_and_identity_share_full_reference_registry(self):
        registry = identity_registry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.CONCRETE_FIRST_FRAME,
            "first_frame",
        )
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.CONCRETE_LAST_FRAME,
            "last_frame",
        )
        effective = h3_compile_effective_prompt(
            "[Shot 1] A woman turns toward a window.",
            registry,
            base_mode=BaseTaskMode.FL2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        parsed = parse_prompt(effective.text)
        self.assertTrue(parsed.sections["summary"].startswith(
            "[keyframe completion + reference generation]"))
        self.assertIn("<Picture 2>", parsed.sections["subject_definitions"])
        self.assertIn("<Picture 3>", parsed.sections["retention_analysis"])

    def test_runtime_video_role_replaces_stale_continuation_task_type(self):
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.VIDEO,
            ReferenceRole.VIDEO_STRUCTURE_REFERENCE,
            "camera_reference",
        )
        source = (
            "subject_definitions:\n"
            "<Subject 1> is the primary subject.\n"
            "<Video 1> is a camera reference.\n\n"
            "summary:\n[video continuation] Preserve the camera language.\n\n"
            "retention_analysis:\n"
            "<Subject 1> (appears in [Shot 1]): fully_preserved - identity.\n"
            "<Video 1>: weak_reference - camera language.\n\n"
            "detailed_description:\nCinematic style. [Shot 1] The subject walks.\n\n"
            "overall_soundscape:\nNatural room tone.\n\n"
            "non_diegetic_music:\nN/A"
        )
        effective = h3_compile_effective_prompt(
            source,
            registry,
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        parsed = parse_prompt(effective.text)
        summary = parsed.sections["summary"]
        self.assertTrue(summary.startswith("[reference generation]"))
        self.assertNotIn("video continuation", summary)
        self.assertIn(
            "<Video 1> is a visual structure reference",
            parsed.sections["subject_definitions"],
        )
        self.assertIn(
            "<Video 1>: weak_reference -",
            parsed.sections["retention_analysis"],
        )

    def test_prompt_label_without_runtime_item_is_rejected(self):
        registry = identity_registry()
        source = (
            "subject_definitions:\n"
            "<Subject 1> is the woman shown in <Picture 1>.\n"
            "<Picture 2> is an extra storyboard image.\n\n"
            "summary:\n[reference generation] The target follows <Subject 1>.\n\n"
            "retention_analysis:\n"
            "<Subject 1> (appears in [Shot 1]): fully_preserved - identity.\n"
            "<Picture 2>: weak_reference - composition only.\n\n"
            "detailed_description:\nCinematic style. [Shot 1] She walks.\n\n"
            "overall_soundscape:\nFootsteps.\n\n"
            "non_diegetic_music:\nN/A"
        )
        with self.assertRaisesRegex(H3PromptContractError, "without runtime items"):
            h3_compile_effective_prompt(
                source,
                registry,
                base_mode=None,
                duration_seconds=8.0,
                speech_active=True,
            )

    def test_base_alignment_is_not_silently_kept_in_full_reference(self):
        effective = h3_compile_effective_prompt(
            I2VA_ALIGNMENT + "\n\n[Shot 1] A woman walks.",
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertEqual(effective.contract, PromptContract.FULL_REFERENCE)
        self.assertFalse(effective.text.startswith(I2VA_ALIGNMENT))
        self.assertIn(
            "base_alignment_in_full_reference_runtime_ignored",
            [warning.code for warning in effective.warnings],
        )

    def test_noncanonical_alignment_is_rebuilt_from_runtime_mode(self):
        source = (
            "For the target video, at zero seconds use Picture 1.\n\n"
            "integrated_multimodal_description:\n"
            "[Shot 1] A woman walks.\n\n"
            "overall_soundscape:\nFootsteps.\n\n"
            "non_diegetic_music:\nN/A"
        )
        effective = h3_compile_effective_prompt(
            source,
            ReferenceRegistry(),
            base_mode=BaseTaskMode.I2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertTrue(effective.text.startswith(I2VA_ALIGNMENT))
        self.assertIn(
            "noncanonical_alignment_runtime_autocorrected",
            [warning.code for warning in effective.warnings],
        )

    def test_mixed_contract_uses_runtime_reference_contract(self):
        source = (
            "integrated_multimodal_description:\n[Shot 1] Base wording.\n\n"
            "detailed_description:\n[Shot 1] Reference wording.\n\n"
            "overall_soundscape:\nRoom tone.\n\n"
            "non_diegetic_music:\nN/A"
        )
        effective = h3_compile_effective_prompt(
            source,
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertEqual(effective.contract, PromptContract.FULL_REFERENCE)
        self.assertIn("Reference wording", effective.text)
        self.assertNotIn("Base wording", effective.text)
        self.assertIn(
            "mixed_prompt_contract_runtime_autocorrected",
            [warning.code for warning in effective.warnings],
        )

    def test_duplicate_section_keeps_first_body_with_warning(self):
        source = (
            "integrated_multimodal_description:\n[Shot 1] First body.\n\n"
            "integrated_multimodal_description:\n[Shot 1] Second body.\n\n"
            "overall_soundscape:\nRoom tone.\n\n"
            "non_diegetic_music:\nN/A"
        )
        effective = h3_compile_effective_prompt(
            source,
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertIn("First body", effective.text)
        self.assertNotIn("Second body", effective.text)
        self.assertIn(
            "duplicate_section_runtime_autocorrected",
            [warning.code for warning in effective.warnings],
        )

    def test_legacy_global_context_content_is_migrated_without_header(self):
        source = (
            "subject_definitions:\n"
            "<Subject 1> is the woman shown in <Picture 1>.\n\n"
            "summary:\n[reference generation] The target follows <Subject 1>.\n\n"
            "retention_analysis:\n"
            "<Subject 1> (appears in [Shot 1]): fully_preserved - identity.\n\n"
            "global_context:\nDark industrial lighting. [Shot 1] She looks up."
        )
        effective = h3_compile_effective_prompt(
            source,
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        self.assertNotIn("global_context:", effective.text)
        self.assertIn("Dark industrial lighting", effective.text)


if __name__ == "__main__":
    unittest.main()
