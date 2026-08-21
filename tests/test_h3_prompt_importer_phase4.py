"""Phase 4 External Importer contract and round-trip tests."""

import json
import unittest
from pathlib import Path

from nodes.h3_prompt_builder import MultishotAdvancePromptBuilder
from nodes.h3_prompt_contract import (
    BaseTaskMode,
    PromptContract,
    compile_base_prompt,
    compile_full_reference_prompt,
    parse_prompt,
)
from nodes.h3_prompt_importer import (
    import_external_prompt,
    resolve_imported_prompt,
)


def build_imported_state(state):
    kwargs = {
        key: value for key, value in state.items()
        if key != "external_prompt_import_message"
    }
    kwargs["project_name"] = "Importer_Roundtrip"
    return MultishotAdvancePromptBuilder().build(**kwargs)


def base_prompt(mode, description=None):
    description = description or (
        "[Shot 1] A woman crosses a quiet workshop. "
        "[Shot 2] At 00:04.000, the camera turns toward the doorway."
    )
    duration = 8.0 if mode in (BaseTaskMode.FL2VA, BaseTaskMode.L2VA) else None
    return compile_base_prompt(
        mode,
        description,
        "Quiet room tone and measured footsteps.",
        "N/A",
        duration_seconds=duration,
    )


def full_reference_prompt(description=None, soundscape=None):
    return compile_full_reference_prompt(
        "<Subject 1> is the woman whose identity and appearance are supplied "
        "by <Picture 1>.",
        "[reference generation] The target video is one continuous H3 clip "
        "featuring <Subject 1>.",
        "<Subject 1> (appears in [Shot 1]): fully_preserved - <Subject 1> "
        "retains the same distinct identity and visual appearance.",
        description or "[Shot 1] The woman turns toward a steel doorway.",
        soundscape or "Low industrial ambience and distant metal resonance.",
        "N/A",
    )


class ExternalImporterContractTests(unittest.TestCase):
    def test_lossless_payload_widget_is_internal_tail_and_persisted(self):
        required = list(MultishotAdvancePromptBuilder.INPUT_TYPES()["required"])
        self.assertEqual(required[-2:], [
            "external_prompt_import_hash",
            "external_prompt_import_payload",
        ])
        javascript = (
            Path(__file__).parents[1] / "web" / "js" /
            "h3_widget_persistence.js"
        ).read_text(encoding="utf-8")
        self.assertIn('"external_prompt_import_payload"', javascript)

    def test_detects_every_base_task_and_keeps_alignment_structured(self):
        for mode in BaseTaskMode:
            with self.subTest(mode=mode.value):
                source = base_prompt(mode)
                state = import_external_prompt(source)
                payload = json.loads(state["external_prompt_import_payload"])
                self.assertEqual(state["prompt_contract"], "base")
                self.assertEqual(state["task_mode"], mode.value)
                self.assertEqual(payload["format"], "base")
                alignment = payload["clips"][0]["alignment"]
                if mode == BaseTaskMode.T2VA:
                    self.assertIsNone(alignment)
                else:
                    self.assertEqual(alignment["mode"], mode.value)

    def test_full_reference_six_sections_are_lossless(self):
        source = full_reference_prompt()
        state = import_external_prompt(source)
        payload = json.loads(state["external_prompt_import_payload"])
        source_parsed = parse_prompt(source)
        imported_sections = payload["clips"][0]["sections"]
        self.assertEqual(state["prompt_contract"], "full_reference")
        self.assertEqual(payload["format"], "full_reference")
        self.assertEqual(imported_sections, source_parsed.sections)
        self.assertEqual(
            tuple(imported_sections),
            (
                "subject_definitions",
                "summary",
                "retention_analysis",
                "detailed_description",
                "overall_soundscape",
                "non_diegetic_music",
            ),
        )

    def test_video_continuation_task_maps_to_explicit_video_role(self):
        source = compile_full_reference_prompt(
            "<Subject 1> is a traveler.\n<Video 1> is the source video whose "
            "timeline is being continued.",
            "[video continuation] The target continues <Video 1>.",
            "<Subject 1> (appears in [Shot 1]): fully_preserved - identity.\n"
            "<Video 1>: fully_preserved - preserve the source timeline.",
            "[Shot 1] The traveler continues walking down the corridor.",
            "Soft corridor room tone.",
            "N/A",
        )
        state = import_external_prompt(source)
        self.assertEqual(state["reference_videos"], 1)
        self.assertEqual(
            state["reference_video_role"], "video_continuation_source")

    def test_internal_shots_remain_inside_one_target_clip(self):
        source = base_prompt(BaseTaskMode.T2VA)
        state = import_external_prompt(source)
        payload = json.loads(state["external_prompt_import_payload"])
        self.assertEqual(state["shot_count"], 1)
        self.assertEqual(len(payload["clips"]), 1)
        self.assertIn("[Shot 1]", state["shot_script"])
        self.assertIn("[Shot 2] At 00:04.000,", state["shot_script"])
        self.assertNotIn("\n---\n", state["shot_script"])

    def test_separator_creates_independent_clips_only(self):
        first = base_prompt(
            BaseTaskMode.T2VA,
            "[Shot 1] A woman enters a dark corridor.")
        second = base_prompt(
            BaseTaskMode.T2VA,
            "[Shot 1] She reaches a closed metal door.")
        state = import_external_prompt(first + "\n\n---\n\n" + second)
        payload = json.loads(state["external_prompt_import_payload"])
        self.assertEqual(state["shot_count"], 2)
        self.assertEqual(len(payload["clips"]), 2)
        self.assertTrue(all(
            record["description"].startswith("[Shot 1]")
            for record in payload["clips"]))

    def test_legacy_global_context_moves_into_description(self):
        state = import_external_prompt(
            "global_context:\nA foggy abandoned factory with rusted walls.")
        payload = json.loads(state["external_prompt_import_payload"])
        self.assertEqual(payload["format"], "base")
        self.assertNotIn("global_context:", payload["script"])
        self.assertIn("A foggy abandoned factory", payload["script"])
        self.assertTrue(payload["warnings"])

    def test_unknown_format_is_raw_preserved_with_warning(self):
        source = (
            "\nCUSTOM_DIRECTIVE => retain every unusual token :: [alpha]\n\n\n"
            "KEEP_SPACING => true\n"
        )
        state = import_external_prompt(source)
        payload = json.loads(state["external_prompt_import_payload"])
        self.assertEqual(payload["format"], "unknown_raw")
        self.assertEqual(payload["script"], source)
        self.assertEqual(state["shot_script"], source)
        self.assertIn("preserved verbatim", " ".join(payload["warnings"]))

    def test_editing_imported_fields_disables_stale_payload(self):
        state = import_external_prompt(base_prompt(BaseTaskMode.I2VA))
        current = dict(state)
        payload_text = current.pop("external_prompt_import_payload")
        current.pop("external_prompt_import_message")
        self.assertIsNotNone(resolve_imported_prompt(payload_text, current))
        current["shot_script"] += " Edited."
        self.assertIsNone(resolve_imported_prompt(payload_text, current))


class ExternalImporterRoundTripTests(unittest.TestCase):
    def test_base_alignment_and_sections_survive_builder_round_trip(self):
        source = base_prompt(BaseTaskMode.FL2VA)
        state = import_external_prompt(source)
        result = build_imported_state(state)
        self.assertEqual(result[0], source)
        parsed = parse_prompt(result[0])
        self.assertEqual(parsed.contract, PromptContract.BASE)
        self.assertEqual(parsed.task_mode, BaseTaskMode.FL2VA)

    def test_full_reference_sections_survive_builder_round_trip(self):
        source = full_reference_prompt()
        state = import_external_prompt(source)
        result = build_imported_state(state)
        self.assertEqual(
            parse_prompt(result[0]).sections,
            parse_prompt(source).sections,
        )
        self.assertEqual(result[2]["resolved_prompt_contract"], "full_reference")

    def test_per_clip_full_reference_sections_survive_round_trip(self):
        first = full_reference_prompt(
            "[Shot 1] The woman enters a steel corridor.",
            "Low ventilation hum.")
        second = full_reference_prompt(
            "[Shot 1] The woman stops beside a sealed door.",
            "A sharper electrical buzz near the door.")
        source = first + "\n\n---\n\n" + second
        state = import_external_prompt(source)
        result = build_imported_state(state)
        self.assertEqual(result[0], source)
        self.assertEqual(result[1], 2)
        payload = json.loads(state["external_prompt_import_payload"])
        self.assertEqual(len(payload["clips"]), 2)
        self.assertNotEqual(
            payload["clips"][0]["soundscape"],
            payload["clips"][1]["soundscape"],
        )

    def test_unknown_raw_prompt_survives_builder_round_trip(self):
        source = "UNKNOWN_FORMAT { keep: this, exactly: true }"
        state = import_external_prompt(source)
        result = build_imported_state(state)
        self.assertEqual(result[0], source)
        self.assertEqual(result[2]["resolved_prompt_contract"], "unknown")


if __name__ == "__main__":
    unittest.main()
