"""Golden and invariant tests for the canonical H3 prompt contract."""

import unittest

from nodes.h3_prompt_contract import (
    AUDIO_RETENTION_MARKERS,
    BASE_SECTION_ORDER,
    FULL_REFERENCE_SECTION_ORDER,
    H3_PROMPT_CONTRACT_REVISION,
    H3PromptContractError,
    I2VA_ALIGNMENT,
    VISIBLE_RETENTION_MARKERS,
    BaseTaskMode,
    PromptContract,
    PromptIssueLevel,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
    compile_base_prompt,
    compile_full_reference_prompt,
    effective_duration_seconds,
    final_shot_number,
    format_alignment,
    normalize_shot_declaration_syntax,
    parse_prompt,
    resolve_base_task_mode,
    shot_declarations,
    validate_reference_transport,
)


BASE_DESCRIPTION = (
    "[Shot 1] Live-action, cinematic, a woman crosses a quiet workshop "
    "while the camera tracks beside her."
)
BASE_SOUNDSCAPE = "Soft footsteps and a steady ventilation hum fill the workshop."

FULL_SUBJECTS = (
    "<Subject 1> is the woman whose identity comes from <Picture 1>, with "
    "short dark hair and a blue work jacket.\n"
    "<Audio 1> is the voice-timbre reference for <Subject 1> (S1)."
)
FULL_SUMMARY = (
    "[reference generation + audio reference] The target video follows "
    "<Subject 1> through a workshop and uses <Audio 1> for voice timbre."
)
FULL_RETENTION = (
    "<Subject 1> (appears in [Shot 1]): fully_preserved - the same facial "
    "identity, short dark hair, and blue work jacket are retained.\n"
    "<Audio 1>: reference - its vocal timbre guides <Subject 1> without "
    "copying the original signal."
)
FULL_DESCRIPTION = (
    "The target video uses a realistic cinematic style with cool industrial "
    "lighting. [Shot 1] <Subject 1> (S1) walks through the workshop and says: "
    "<d>[English] The line is ready.</d>"
)


class BaseModeResolutionTests(unittest.TestCase):
    def test_mode_resolution_uses_actual_anchor_presence(self):
        self.assertEqual(
            resolve_base_task_mode(False, False), BaseTaskMode.T2VA)
        self.assertEqual(
            resolve_base_task_mode(True, False), BaseTaskMode.I2VA)
        self.assertEqual(
            resolve_base_task_mode(True, True), BaseTaskMode.FL2VA)
        self.assertEqual(
            resolve_base_task_mode(False, True), BaseTaskMode.L2VA)

    def test_installed_comfy_duration_convention(self):
        self.assertEqual(effective_duration_seconds(192, 24), 8.0)

    def test_contract_revision_is_explicit(self):
        self.assertGreaterEqual(H3_PROMPT_CONTRACT_REVISION, 1)


class AlignmentGoldenTests(unittest.TestCase):
    def test_i2va_alignment_is_canonical(self):
        self.assertEqual(format_alignment(BaseTaskMode.I2VA), I2VA_ALIGNMENT)

    def test_flf2va_alignment_is_canonical(self):
        self.assertEqual(
            format_alignment(BaseTaskMode.FL2VA, 8.0, 2),
            "How the reference pictures align with the target video — "
            "Picture 1 (from Shot 1) aligns with the 0.00-second mark of the "
            "target video; Picture 2 (from Shot 2) aligns with the 8.00-second "
            "mark of the target video.",
        )

    def test_l2va_alignment_is_canonical(self):
        self.assertEqual(
            format_alignment(BaseTaskMode.L2VA, 6.0, 1),
            "How the reference pictures align with the target video — "
            "<Picture 1> (from [Shot 1]) aligns with the 6.00-second mark of "
            "the target video.",
        )

    def test_t2va_has_no_alignment(self):
        self.assertEqual(format_alignment(BaseTaskMode.T2VA), "")


class BaseCompilerTests(unittest.TestCase):
    def test_supported_time_aliases_all_emit_official_canonical_syntax(self):
        cases = (
            (
                "[Shot 1] At 00:00.000, Opening. "
                "[Shot 2] At 00:05, Second view."
            ),
            (
                "[Shot 1] At 0 seconds, Opening. "
                "[Shot 2] At 5.0s, Second view."
            ),
            (
                "[Shot 1] 00:00-00:05 Opening. "
                "[Shot 2] 00:05-00:10 Second view."
            ),
            (
                "[00:00–00:05] Shot 1 Opening. "
                "[00:05–00:10] [Shot 2] Second view."
            ),
            (
                "[Shot 1: 0s to 5s] Opening. "
                "[Shot 2 — 0:05 to 10 seconds] Second view."
            ),
            (
                "[Shot 1] At 0, Opening. "
                "[Shot 2] At 5, Second view."
            ),
        )
        for description in cases:
            with self.subTest(description=description):
                prompt = compile_base_prompt(
                    BaseTaskMode.T2VA,
                    description,
                    BASE_SOUNDSCAPE,
                    duration_seconds=10.0,
                )
                canonical = parse_prompt(prompt).sections[
                    "integrated_multimodal_description"]
                self.assertTrue(canonical.startswith("[Shot 1] Opening."))
                self.assertIn("[Shot 2] At 00:05.000,", canonical)
                self.assertNotIn("[Shot 1] At", canonical)
                self.assertEqual(
                    [int(match.group("number"))
                     for match in shot_declarations(canonical)],
                    [1, 2],
                )

    def test_range_headers_are_normalized_to_canonical_cut_markers(self):
        description = (
            "[Shot 1 – 00:00.000 to 00:05.000] She is walking.\n"
            "[Shot 2 — 00:05.000 to 00:10.000] Cut to her hands.\n"
            "[Shot 3 - 00:10.000 to 00:15.000] Cut to a wide view."
        )
        prompt = compile_base_prompt(
            BaseTaskMode.T2VA,
            description,
            BASE_SOUNDSCAPE,
            duration_seconds=15.0,
        )
        canonical = parse_prompt(prompt).sections[
            "integrated_multimodal_description"]
        self.assertIn("[Shot 1] She is walking.", canonical)
        self.assertIn("[Shot 2] At 00:05.000, Cut to her hands.", canonical)
        self.assertIn("[Shot 3] At 00:10.000, Cut to a wide view.", canonical)
        self.assertNotIn("00:00.000 to 00:05.000", canonical)
        self.assertNotIn("00:05.000 to 00:10.000", canonical)
        self.assertEqual(
            [int(match.group("number"))
             for match in shot_declarations(canonical)],
            [1, 2, 3],
        )

    def test_range_normalizer_preserves_inline_shot_references(self):
        normalized = normalize_shot_declaration_syntax(
            "[Shot 1 – 00:00.000 to 00:05.000] Opening. "
            "Continue the motion from [Shot 1]."
        )
        self.assertEqual(normalized.count("[Shot 1]"), 2)
        self.assertIn("from [Shot 1]", normalized)

    def test_invalid_or_oversized_ranges_are_rejected(self):
        cases = (
            "[Shot 1 – 00:00.000 to 00:05.000] Opening. "
            "[Shot 2 – 00:05.000 to 00:04.000] Invalid range.",
            "[Shot 1 – 00:00.000 to 00:09.000] Exceeds duration.",
        )
        for description in cases:
            with self.subTest(description=description):
                with self.assertRaises(H3PromptContractError):
                    compile_base_prompt(
                        BaseTaskMode.T2VA,
                        description,
                        BASE_SOUNDSCAPE,
                        duration_seconds=8.0,
                    )

    def test_overlapping_ranges_are_rejected(self):
        with self.assertRaisesRegex(
                H3PromptContractError, "begins before the previous range ends"):
            compile_base_prompt(
                BaseTaskMode.T2VA,
                "[Shot 1] 00:00-00:06 Opening. "
                "[Shot 2] 00:05-00:10 Overlapping view.",
                BASE_SOUNDSCAPE,
                duration_seconds=10.0,
            )

    def test_t2va_golden_structure(self):
        prompt = compile_base_prompt(
            BaseTaskMode.T2VA,
            BASE_DESCRIPTION,
            BASE_SOUNDSCAPE,
            "N/A",
        )
        self.assertTrue(prompt.startswith("integrated_multimodal_description:\n"))
        parsed = parse_prompt(prompt)
        self.assertEqual(parsed.contract, PromptContract.BASE)
        self.assertEqual(parsed.task_mode, BaseTaskMode.T2VA)
        self.assertEqual(parsed.section_order, BASE_SECTION_ORDER)
        self.assertFalse([
            issue for issue in parsed.issues
            if issue.level == PromptIssueLevel.ERROR
        ])

    def test_i2va_alignment_precedes_one_blank_line(self):
        prompt = compile_base_prompt(
            BaseTaskMode.I2VA,
            BASE_DESCRIPTION,
            BASE_SOUNDSCAPE,
            "N/A",
        )
        self.assertTrue(prompt.startswith(I2VA_ALIGNMENT + "\n\n"))
        self.assertEqual(parse_prompt(prompt).task_mode, BaseTaskMode.I2VA)

    def test_fl2va_uses_actual_final_internal_shot(self):
        description = (
            "[Shot 1] A woman enters the workshop. "
            "[Shot 2] At 00:03.500, the camera cuts to her hand reaching "
            "the control panel."
        )
        prompt = compile_base_prompt(
            BaseTaskMode.FL2VA,
            description,
            BASE_SOUNDSCAPE,
            "N/A",
            duration_seconds=8.0,
        )
        self.assertIn("Picture 2 (from Shot 2)", prompt.splitlines()[0])
        alignment = parse_prompt(prompt).alignment
        if alignment is None:
            self.fail("FL2VA prompt lost its alignment instruction.")
        self.assertEqual(alignment.final_shot, 2)

    def test_prose_cross_references_do_not_create_phantom_shots(self):
        description = (
            "[Shot 1] A woman enters the workshop. "
            "[Shot 2] At 00:03.500, the camera cuts to her hand reaching "
            "the control panel. Maintain continuity across [Shot 1] and "
            "[Shot 2]."
        )
        prompt = compile_base_prompt(
            BaseTaskMode.FL2VA,
            description,
            BASE_SOUNDSCAPE,
            "N/A",
            duration_seconds=8.0,
        )
        parsed_description = parse_prompt(prompt).sections[
            "integrated_multimodal_description"]
        self.assertEqual(
            [int(match.group("number"))
             for match in shot_declarations(parsed_description)],
            [1, 2],
        )
        self.assertEqual(final_shot_number(parsed_description), 2)
        self.assertIn("across [Shot 1] and [Shot 2]", parsed_description)
        self.assertIn("Picture 2 (from Shot 2)", prompt.splitlines()[0])

    def test_line_start_cut_without_timestamp_is_still_rejected(self):
        with self.assertRaisesRegex(
                H3PromptContractError, "must begin with an At MM:SS.mmm"):
            compile_base_prompt(
                BaseTaskMode.T2VA,
                "[Shot 1] Opening view.\n[Shot 2] Untimed close view.",
                BASE_SOUNDSCAPE,
            )

    def test_four_same_line_timed_shots_remain_declarations(self):
        description = (
            "[Shot 1] Opening. "
            "[Shot 2] At 00:01.000, Second. "
            "[Shot 3] At 00:02.000, Third. "
            "[Shot 4] At 00:03.000, Fourth."
        )
        self.assertEqual(
            [int(match.group("number"))
             for match in shot_declarations(description)],
            [1, 2, 3, 4],
        )
        compile_base_prompt(
            BaseTaskMode.T2VA,
            description,
            BASE_SOUNDSCAPE,
        )

    def test_l2va_round_trip(self):
        prompt = compile_base_prompt(
            BaseTaskMode.L2VA,
            BASE_DESCRIPTION,
            BASE_SOUNDSCAPE,
            "N/A",
            duration_seconds=6.0,
        )
        parsed = parse_prompt(prompt)
        self.assertEqual(parsed.contract, PromptContract.BASE)
        self.assertEqual(parsed.task_mode, BaseTaskMode.L2VA)
        if parsed.alignment is None:
            self.fail("L2VA prompt lost its alignment instruction.")
        self.assertEqual(parsed.alignment.duration_seconds, 6.0)

    def test_base_style_cannot_precede_shot_1(self):
        with self.assertRaisesRegex(H3PromptContractError, "style after"):
            compile_base_prompt(
                BaseTaskMode.T2VA,
                "Cinematic style. [Shot 1] A woman enters.",
                BASE_SOUNDSCAPE,
            )

    def test_soundscape_na_requires_explicit_total_silence(self):
        with self.assertRaisesRegex(H3PromptContractError, "complete_silence"):
            compile_base_prompt(
                BaseTaskMode.T2VA,
                BASE_DESCRIPTION,
                "N/A",
            )
        prompt = compile_base_prompt(
            BaseTaskMode.T2VA,
            BASE_DESCRIPTION,
            "",
            complete_silence=True,
        )
        self.assertIn("overall_soundscape:\nN/A", prompt)


class FullReferenceCompilerTests(unittest.TestCase):
    @staticmethod
    def build_prompt(**overrides):
        values = {
            "subject_definitions": FULL_SUBJECTS,
            "summary": FULL_SUMMARY,
            "retention_analysis": FULL_RETENTION,
            "detailed_description": FULL_DESCRIPTION,
            "overall_soundscape": "Footsteps echo over a steady machine hum.",
            "non_diegetic_music": "N/A",
        }
        values.update(overrides)
        return compile_full_reference_prompt(**values)

    def test_full_reference_has_exact_six_section_order(self):
        parsed = parse_prompt(self.build_prompt())
        self.assertEqual(parsed.contract, PromptContract.FULL_REFERENCE)
        self.assertEqual(parsed.section_order, FULL_REFERENCE_SECTION_ORDER)
        self.assertNotIn("integrated_multimodal_description", parsed.sections)

    def test_short_generation_description_is_warning_not_error(self):
        parsed = parse_prompt(self.build_prompt())
        warnings = [issue.code for issue in parsed.issues
                    if issue.level == PromptIssueLevel.WARNING]
        self.assertIn("short_full_reference_description", warnings)

    def test_source_only_picture_does_not_need_retention_entry(self):
        parsed = parse_prompt(self.build_prompt())
        errors = [issue for issue in parsed.issues
                  if issue.level == PromptIssueLevel.ERROR]
        self.assertEqual(errors, [])

    def test_visible_reference_marker_is_rejected(self):
        with self.assertRaisesRegex(H3PromptContractError, "allowed markers"):
            self.build_prompt(retention_analysis=(
                "<Subject 1> (appears in [Shot 1]): reference - keep the face.\n"
                "<Audio 1>: reference - keep the voice timbre."
            ))

    def test_audio_reference_marker_is_valid(self):
        self.assertIn("reference", AUDIO_RETENTION_MARKERS)
        self.assertNotIn("reference", VISIBLE_RETENTION_MARKERS)
        self.build_prompt()

    def test_undefined_summary_label_is_rejected(self):
        with self.assertRaisesRegex(H3PromptContractError, "Audio 2"):
            self.build_prompt(summary=(
                "[audio reference] The target uses <Audio 2> for voice timbre."
            ))

    def test_invalid_task_type_is_rejected(self):
        with self.assertRaisesRegex(H3PromptContractError, "Unsupported"):
            self.build_prompt(summary=(
                "[video magic] The target follows <Subject 1>."
            ))

    def test_base_alignment_is_rejected_in_full_reference(self):
        prompt = I2VA_ALIGNMENT + "\n\n" + self.build_prompt()
        parsed = parse_prompt(prompt)
        error_codes = [issue.code for issue in parsed.issues
                       if issue.level == PromptIssueLevel.ERROR]
        self.assertIn("base_alignment_in_full_reference", error_codes)

    def test_legacy_global_context_is_read_but_not_a_final_section(self):
        prompt = self.build_prompt() + "\n\nglobal_context:\nLegacy room text."
        parsed = parse_prompt(prompt)
        self.assertEqual(parsed.legacy_sections["global_context"], "Legacy room text.")
        self.assertNotIn("global_context", FULL_REFERENCE_SECTION_ORDER)
        self.assertIn(
            "legacy_section_in_final_prompt",
            [issue.code for issue in parsed.issues],
        )


class TransportInvariantTests(unittest.TestCase):
    def test_base_fl2va_shape_is_valid(self):
        try:
            validate_reference_transport(
                PromptContract.BASE,
                base_image_count=2,
                keyframe_latent_count=2,
                task_mode=BaseTaskMode.FL2VA,
            )
        except H3PromptContractError as exc:
            self.fail(str(exc))

    def test_base_and_full_reference_label_paths_cannot_mix(self):
        with self.assertRaisesRegex(H3PromptContractError, "Picture label namespace"):
            validate_reference_transport(
                PromptContract.BASE,
                base_image_count=2,
                full_reference_item_count=1,
                full_reference_picture_count=1,
                keyframe_latent_count=2,
                task_mode=BaseTaskMode.FL2VA,
            )

    def test_full_reference_keyframe_completion_is_valid(self):
        try:
            validate_reference_transport(
                PromptContract.FULL_REFERENCE,
                full_reference_item_count=4,
                full_reference_picture_count=2,
                keyframe_latent_count=2,
            )
        except H3PromptContractError as exc:
            self.fail(str(exc))

    def test_full_reference_keyframe_needs_registry_picture(self):
        with self.assertRaisesRegex(H3PromptContractError, "Picture item"):
            validate_reference_transport(
                PromptContract.FULL_REFERENCE,
                full_reference_item_count=1,
                full_reference_picture_count=0,
                keyframe_latent_count=1,
            )

    def test_wrong_base_transport_shape_is_rejected(self):
        with self.assertRaisesRegex(H3PromptContractError, "FL2VA requires 2"):
            validate_reference_transport(
                PromptContract.BASE,
                base_image_count=1,
                keyframe_latent_count=1,
                task_mode=BaseTaskMode.FL2VA,
            )


class ReferenceRegistryTests(unittest.TestCase):
    def test_numbering_is_independent_per_reference_kind(self):
        registry = ReferenceRegistry()
        first_picture = registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "operator_identity_1",
        )
        first_audio = registry.register(
            ReferenceKind.AUDIO,
            ReferenceRole.AUDIO_REFERENCE,
            "operator_voice_1",
        )
        first_video = registry.register(
            ReferenceKind.VIDEO,
            ReferenceRole.VIDEO_STRUCTURE_REFERENCE,
            "bank_clip_1",
        )
        second_picture = registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.CONCRETE_LAST_FRAME,
            "last_frame_1",
        )
        self.assertEqual(first_picture.label, "<Picture 1>")
        self.assertEqual(first_audio.label, "<Audio 1>")
        self.assertEqual(first_video.label, "<Video 1>")
        self.assertEqual(second_picture.label, "<Picture 2>")

    def test_asset_role_determines_task_type(self):
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.VIDEO,
            ReferenceRole.VIDEO_STRUCTURE_REFERENCE,
            "camera_rhythm_ref",
        )
        self.assertEqual(registry.task_type_prefix(), "[reference generation]")

        continuation_registry = ReferenceRegistry()
        continuation_registry.register(
            ReferenceKind.VIDEO,
            ReferenceRole.VIDEO_CONTINUATION_SOURCE,
            "source_video_tail",
        )
        self.assertEqual(
            continuation_registry.task_type_prefix(), "[video continuation]")

    def test_full_reference_keyframes_and_identity_share_one_registry(self):
        registry = ReferenceRegistry()
        identity = registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity_picture",
        )
        first_frame = registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.CONCRETE_FIRST_FRAME,
            "first_frame_picture",
        )
        last_frame = registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.CONCRETE_LAST_FRAME,
            "last_frame_picture",
        )
        self.assertFalse(identity.standalone_definition)
        self.assertTrue(first_frame.standalone_definition)
        self.assertTrue(last_frame.standalone_definition)
        self.assertEqual(
            registry.task_types(),
            ("keyframe completion", "reference generation"),
        )
        validate_reference_transport(
            PromptContract.FULL_REFERENCE,
            full_reference_item_count=registry.item_count,
            full_reference_picture_count=registry.count(ReferenceKind.PICTURE),
            keyframe_latent_count=2,
        )

    def test_audio_role_selects_audio_marker(self):
        registry = ReferenceRegistry()
        copied = registry.register(
            ReferenceKind.AUDIO,
            ReferenceRole.AUDIO_FULL_COPY,
            "complete_soundtrack",
        )
        referenced = registry.register(
            ReferenceKind.AUDIO,
            ReferenceRole.AUDIO_REFERENCE,
            "voice_timbre",
        )
        self.assertEqual(copied.retention_marker, "fully_copy")
        self.assertEqual(referenced.retention_marker, "reference")
        self.assertEqual(
            registry.task_types(), ("audio reuse", "audio reference"))

    def test_role_kind_mismatch_is_rejected(self):
        registry = ReferenceRegistry()
        with self.assertRaisesRegex(H3PromptContractError, "cannot be assigned"):
            registry.register(
                ReferenceKind.PICTURE,
                ReferenceRole.AUDIO_REFERENCE,
                "invalid_picture_audio_role",
            )

    def test_duplicate_runtime_source_is_rejected(self):
        registry = ReferenceRegistry()
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "identity_picture",
        )
        with self.assertRaisesRegex(H3PromptContractError, "already registered"):
            registry.register(
                ReferenceKind.PICTURE,
                ReferenceRole.IDENTITY_SOURCE,
                "identity_picture",
            )


if __name__ == "__main__":
    unittest.main()
