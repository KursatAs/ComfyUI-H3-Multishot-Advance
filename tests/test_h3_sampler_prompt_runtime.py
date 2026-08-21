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

    def test_explicit_builder_task_must_match_runtime_tensors(self):
        effective = h3_compile_effective_prompt(
            "A woman walks through a workshop.",
            ReferenceRegistry(),
            base_mode=BaseTaskMode.T2VA,
            duration_seconds=8.0,
            speech_active=True,
        )
        with self.assertRaisesRegex(
                H3PromptContractError, "requested FL2VA.*resolved T2VA"):
            h3_validate_builder_intent(effective, {
                "prompt_contract": "base",
                "task_mode": "FL2VA",
            })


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

    def test_explicit_builder_contract_must_match_runtime_refs(self):
        effective = h3_compile_effective_prompt(
            "A woman walks through a workshop.",
            identity_registry(),
            base_mode=None,
            duration_seconds=8.0,
            speech_active=True,
        )
        with self.assertRaisesRegex(
                H3PromptContractError, "requested base.*full_reference"):
            h3_validate_builder_intent(effective, {
                "prompt_contract": "base",
                "task_mode": "auto",
            })
        h3_validate_builder_intent(effective, {
            "prompt_contract": "auto",
            "task_mode": "auto",
        })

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
        with self.assertRaisesRegex(
                H3PromptContractError, "video roles.*do not match"):
            h3_validate_builder_intent(effective, {
                "prompt_contract": "full_reference",
                "task_mode": "auto",
                "reference_videos": 1,
                "reference_video_role": "video_structure_reference",
            }, registry)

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
                with self.assertRaisesRegex(
                        H3PromptContractError, "picture roles.*do not match"):
                    h3_validate_builder_intent(effective, {
                        "prompt_contract": "full_reference",
                        "task_mode": "auto",
                        "reference_images": 1,
                        "reference_image_role": "identity_reference",
                    }, registry)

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
        with self.assertRaisesRegex(H3PromptContractError, "cannot use"):
            h3_compile_effective_prompt(
                I2VA_ALIGNMENT + "\n\n[Shot 1] A woman walks.",
                identity_registry(),
                base_mode=None,
                duration_seconds=8.0,
                speech_active=True,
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
