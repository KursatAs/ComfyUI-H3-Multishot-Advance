import importlib.util
import json
import pathlib
import sys
import unittest
from unittest import mock


MODULE_PATH = (pathlib.Path(__file__).parents[1]
               / "nodes" / "h3_ref2va_prompt_studio.py")
SPEC = importlib.util.spec_from_file_location(
    "h3_ref2va_prompt_studio_test", MODULE_PATH)
STUDIO = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STUDIO)

NODES_PATH = MODULE_PATH.parent
if str(NODES_PATH) not in sys.path:
    sys.path.insert(0, str(NODES_PATH))
IMPORTER_PATH = NODES_PATH / "h3_prompt_importer.py"
IMPORTER_SPEC = importlib.util.spec_from_file_location(
    "h3_prompt_importer_test", IMPORTER_PATH)
IMPORTER = importlib.util.module_from_spec(IMPORTER_SPEC)
IMPORTER_SPEC.loader.exec_module(IMPORTER)
BUILDER_PATH = NODES_PATH / "h3_prompt_builder.py"
BUILDER_SPEC = importlib.util.spec_from_file_location(
    "h3_prompt_builder_test", BUILDER_PATH)
BUILDER = importlib.util.module_from_spec(BUILDER_SPEC)
BUILDER_SPEC.loader.exec_module(BUILDER)


def _model_response(scene_count=1):
    return json.dumps({
        "subjects": [
            {
                "index": 1,
                "name": "the frightened woman",
                "description": "a woman with a narrow face and a dark field jacket",
                "source_labels": [],
            },
            {
                "index": 2,
                "name": "the duck-bodied monster",
                "description": "a hulking creature with a green head and a duck-like torso",
                "source_labels": [],
            },
        ],
        "retention_focus": "both distinct identities, proportions, and wardrobe",
        "global_prompt": "A damp cave system remains spatially continuous.",
        "style_prompt": "Cinematic live action with cold directional light.",
        "soundscape_prompt": "Water drips and chains scrape across stone.",
        "music_prompt": "N/A",
        "scenes": [
            "[Shot 1] Scene %d action with <Subject 1> and <Subject 2>." % index
            for index in range(1, scene_count + 1)
        ],
        "generation_notes": "Both subjects are fictional from the scenario.",
    })


def _generate_kwargs(scene_count=1):
    return {
        "backend": "ollama",
        "server_url": "http://127.0.0.1:11434",
        "chat_model": "test-chat",
        "vision_model": "",
        "analyze_visual_references": True,
        "temperature": 0.55,
        "num_ctx": 16384,
        "timeout_seconds": 600,
        "scenario": "A woman is captured in a cave by a green duck monster.",
        "scene_count": scene_count,
        "scene_briefs": "",
        "duration_per_scene": 10,
        "visual_style": "cinematic",
        "camera_notes": "",
        "dialogue_notes": "",
        "dialogue_language": "preserve",
        "soundscape_notes": "",
        "music_notes": "",
        "reference_image_groups": "",
        "reference_image_role": "identity_reference",
        "reference_video_role": "video_structure_reference",
        "reference_audio_role": "voice_timbre_reference",
        "reference_image_notes": "",
        "reference_video_notes": "",
        "reference_audio_notes": "",
    }


class PromptStudioNormalisationTests(unittest.TestCase):
    def test_output_schema_requires_exact_requested_scene_count(self):
        one_scene = STUDIO._output_schema_for_scene_count(1)
        three_scenes = STUDIO._output_schema_for_scene_count(3)

        self.assertEqual(
            one_scene["properties"]["scenes"]["minItems"], 1)
        self.assertEqual(
            one_scene["properties"]["scenes"]["maxItems"], 1)
        self.assertEqual(
            three_scenes["properties"]["scenes"]["minItems"], 3)
        self.assertEqual(
            three_scenes["properties"]["scenes"]["maxItems"], 3)
        self.assertNotIn(
            "minItems", STUDIO._OUTPUT_SCHEMA["properties"]["scenes"])
        self.assertNotIn(
            "maxItems", STUDIO._OUTPUT_SCHEMA["properties"]["scenes"])

    def test_ollama_request_uses_scene_constrained_schema(self):
        with mock.patch.object(
                STUDIO, "_request_json",
                return_value={"message": {"content": _model_response(2)}}
        ) as request:
            STUDIO._chat_completion(
                "ollama", "http://127.0.0.1:11434", "test-chat",
                "system", "user", 0.5, 16384, 600, scene_count=2)

        payload = request.call_args.args[1]
        scenes = payload["format"]["properties"]["scenes"]
        self.assertEqual(scenes["minItems"], 2)
        self.assertEqual(scenes["maxItems"], 2)

    def test_builder_image_group_semantics(self):
        self.assertEqual(STUDIO._image_subject_map("", 3), ([1, 1, 1], ""))
        self.assertEqual(
            STUDIO._image_subject_map("2,1", 3),
            ([1, 1, 2], "2,1"),
        )

    def test_multiple_scenes_become_prompt_builder_blocks(self):
        state = STUDIO._normalise_generation(_model_response(2), 2)
        self.assertIn("the duck-bodied monster", state["secondary_subjects"])
        self.assertEqual(state["shot_script"].count("[Shot 1]"), 2)
        self.assertIn("\n\n---\n\n", state["shot_script"])

    def test_extra_scene_is_not_silently_discarded(self):
        with self.assertRaisesRegex(
                STUDIO.H3PromptStudioError,
                r"returned 2 scene\(s\); exactly 1 were requested"):
            STUDIO._normalise_generation(_model_response(2), 1)

    def test_non_contiguous_subject_numbers_are_rejected(self):
        payload = json.loads(_model_response())
        payload["subjects"][1]["index"] = 3
        with self.assertRaisesRegex(
                STUDIO.H3PromptStudioError, "non-contiguous"):
            STUDIO._normalise_generation(json.dumps(payload), 1)

    def test_selected_spoken_language_survives_english_prompt_contract(self):
        payload = json.loads(_model_response())
        payload["scenes"] = [
            "[Shot 1] The woman turns toward the camera and says "
            "<d>[English] Beni burada bırakma.</d>"
        ]
        state = STUDIO._normalise_generation(
            json.dumps(payload), 1, "Turkish")
        self.assertIn(
            "<d>[Turkish] Beni burada bırakma.</d>",
            state["shot_script"],
        )
        self.assertNotIn("<d>[English]", state["shot_script"])

    def test_auto_spoken_language_does_not_force_english(self):
        scene = "[Shot 1] She says <d>[Turkish] Merhaba.</d>"
        self.assertEqual(
            STUDIO._enforce_dialogue_language(
                scene, "auto-detect and preserve spoken language"),
            scene,
        )

    def test_system_contract_accepts_any_input_language_but_outputs_english(self):
        self.assertIn("ANY language", STUDIO._SYSTEM_PROMPT)
        self.assertIn("Every generated Prompt Builder field", STUDIO._SYSTEM_PROMPT)
        self.assertIn("Never change a selected spoken language", STUDIO._SYSTEM_PROMPT)

    def test_single_block_round_trips_into_prompt_builder_fields(self):
        generated = STUDIO._normalise_generation(_model_response(2), 2)
        generated["builder_settings"] = "\n".join([
            "identity_mode: subject_definitions + retention_analysis",
            "prompt_contract: full_reference",
            "task_mode: auto",
            "reference_images: 1",
            "reference_image_groups: (blank)",
            "reference_image_role: identity_reference",
            "reference_videos: 0",
            "reference_video_role: video_structure_reference",
            "reference_audios: 0",
            "reference_video_audio_role: voice_timbre_reference",
            "shot_count: 2",
        ])
        generated["generation_report"] = "test report"

        state = IMPORTER.import_external_prompt(
            STUDIO._compose_prompt_output(generated))

        self.assertEqual(state["subject_name"], "the frightened woman")
        self.assertIn("duck-bodied monster", state["secondary_subjects"])
        self.assertEqual(state["reference_images"], 1)
        self.assertEqual(state["reference_image_groups"], "")
        self.assertEqual(state["reference_image_role"], "identity_reference")
        self.assertEqual(state["shot_count"], 2)
        self.assertEqual(state["shot_script"].count("[Shot 1]"), 2)
        self.assertEqual(state["external_prompt_import_payload"], "")
        self.assertIn("Run again", state["external_prompt_import_message"])

    def test_empty_studio_sections_do_not_create_fake_builder_subjects(self):
        generated = STUDIO._normalise_generation(_model_response(), 1)
        generated["secondary_subjects"] = ""
        generated["builder_settings"] = "shot_count: 1"
        generated["generation_report"] = "test report"

        state = IMPORTER.import_external_prompt(
            STUDIO._compose_prompt_output(generated))

        self.assertEqual(state["secondary_subjects"], "")
        self.assertEqual(state["music_prompt"], "N/A")

    def test_new_studio_prompt_blocks_every_builder_output_on_first_run(self):
        class FakeExecutionBlocker:
            def __init__(self, value):
                self.value = value

        generated = STUDIO._normalise_generation(_model_response(), 1)
        generated["builder_settings"] = "\n".join([
            "identity_mode: subject_definitions + retention_analysis",
            "prompt_contract: full_reference",
            "reference_images: 0",
            "shot_count: 1",
        ])
        generated["generation_report"] = "test report"
        prompt_output = STUDIO._compose_prompt_output(generated)

        with mock.patch.object(
                BUILDER, "_H3ExecutionBlocker", FakeExecutionBlocker):
            response = BUILDER.MultishotAdvancePromptBuilder().build(
                "", "", "", "", external_prompt_input=prompt_output)

        self.assertEqual(
            len(response["result"]),
            len(BUILDER.MultishotAdvancePromptBuilder.RETURN_TYPES),
        )
        self.assertTrue(all(
            isinstance(value, FakeExecutionBlocker)
            for value in response["result"]
        ))
        imported = response["ui"]["external_prompt_import_state"][0]
        self.assertEqual(imported["subject_name"], "the frightened woman")
        self.assertIn("Run again", response["ui"][
            "external_prompt_import_message"][0])


class PromptStudioNodeTests(unittest.TestCase):
    def test_schema_has_optional_media_and_runs_as_standalone_output(self):
        schema = STUDIO.MultishotAdvanceRef2VAPromptStudio.INPUT_TYPES()
        self.assertEqual(list(schema["required"]), [
            "backend",
            "server_url",
            "chat_model",
            "vision_model",
            "analyze_visual_references",
            "temperature",
            "num_ctx",
            "timeout_seconds",
            "scene_count",
            "duration_per_scene",
            "dialogue_language",
            "reference_image_groups",
            "reference_image_role",
            "reference_video_role",
            "reference_audio_role",
            "scene_briefs",
            "visual_style",
            "camera_notes",
            "dialogue_notes",
            "soundscape_notes",
            "music_notes",
            "reference_image_notes",
            "reference_video_notes",
            "reference_audio_notes",
            "scenario",
        ])
        self.assertIn("reference_images", schema["optional"])
        self.assertIn("reference_video_1", schema["optional"])
        self.assertIn("reference_audio_1", schema["optional"])
        self.assertEqual(
            schema["required"]["chat_model"][1]["default"],
            "huihui_ai/gemma3-abliterated:4b",
        )
        self.assertEqual(schema["required"]["vision_model"][1]["default"], "auto")
        self.assertEqual(schema["required"]["timeout_seconds"][1]["default"], 60)
        self.assertNotIn("prompt_output", schema["required"])
        self.assertNotIn("subject_name", schema["required"])
        self.assertEqual(
            STUDIO.MultishotAdvanceRef2VAPromptStudio.RETURN_TYPES,
            ("STRING",),
        )
        self.assertEqual(
            STUDIO.MultishotAdvanceRef2VAPromptStudio.RETURN_NAMES,
            ("prompt_output",),
        )
        self.assertTrue(STUDIO.MultishotAdvanceRef2VAPromptStudio.OUTPUT_NODE)
        self.assertNotIn(
            "IS_CHANGED",
            STUDIO.MultishotAdvanceRef2VAPromptStudio.__dict__,
        )

    def test_auto_models_use_available_prompt_studio_preferences(self):
        records = [
            {
                "name": "huihui_ai/gemma3-abliterated:4b",
                "capabilities": ["completion"],
                "details": {"parameter_size": "4.0B"},
            },
            {
                "name": "visual-model:9b",
                "capabilities": ["vision", "completion"],
                "details": {"parameter_size": "9.0B"},
            },
        ]
        with mock.patch.object(STUDIO, "_list_models", return_value=records), \
                mock.patch.object(STUDIO, "_load_prompt_studio_defaults", return_value={
                    "llm_backend": "ollama",
                    "chat_model": "general-chat:12b",
                    "vision_model": "visual-model:9b",
                }):
            chat, vision, discovered = STUDIO._resolve_models(
                "ollama", "http://127.0.0.1:11434",
                "auto", "", True, 30)

        self.assertEqual(chat, "huihui_ai/gemma3-abliterated:4b")
        self.assertEqual(vision, "visual-model:9b")
        self.assertEqual(discovered, [
            "huihui_ai/gemma3-abliterated:4b", "visual-model:9b",
        ])

    def test_missing_vision_model_keeps_picture_binding_and_generates(self):
        class FakeImages:
            shape = (1, 64, 64, 3)

            def __getitem__(self, _index):
                return object()

        kwargs = _generate_kwargs()
        kwargs.update({
            "chat_model": "auto",
            "vision_model": "auto",
            "reference_images": FakeImages(),
        })
        records = [{
            "name": "text-only:7b",
            "capabilities": ["completion"],
            "details": {"parameter_size": "7.0B"},
        }]
        node = STUDIO.MultishotAdvanceRef2VAPromptStudio()
        with mock.patch.object(STUDIO, "_list_models", return_value=records), \
                mock.patch.object(STUDIO, "_load_prompt_studio_defaults", return_value={}), \
                mock.patch.object(STUDIO, "_vision_completion") as vision, \
                mock.patch.object(
                    STUDIO, "_chat_completion",
                    return_value=_model_response()) as chat, \
                mock.patch.object(
                    STUDIO, "_offload_models",
                    return_value=["text-only:7b: unloaded"]) as offload:
            result = node.generate(**kwargs)

        vision.assert_not_called()
        user_prompt = chat.call_args.args[4]
        self.assertIn("identity_subject: <Subject 1>", user_prompt)
        self.assertIn("skipped (no vision-capable model was found", user_prompt)
        self.assertEqual(len(result["result"]), 1)
        self.assertIn("Visual analysis: skipped", result["result"][0])
        offload.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434", ["text-only:7b"])

    def test_no_references_still_generates_fictional_ref2va_subjects(self):
        node = STUDIO.MultishotAdvanceRef2VAPromptStudio()
        with mock.patch.object(
                STUDIO, "_chat_completion", return_value=_model_response()) as chat, \
                mock.patch.object(
                    STUDIO, "_offload_models",
                    return_value=["test-chat: unloaded"]) as offload:
            result = node.generate(**_generate_kwargs())

        prompt_output = result["result"][0]
        self.assertEqual(len(result["result"]), 1)
        self.assertIn("===== SUBJECT NAME =====", prompt_output)
        self.assertIn("===== SECONDARY SUBJECTS =====", prompt_output)
        self.assertIn("duck-bodied monster", prompt_output)
        self.assertIn("prompt_contract: full_reference", prompt_output)
        self.assertEqual(result["ui"]["h3_ref2va_prompt_studio_state"][0], {
            "prompt_output": prompt_output,
        })
        user_prompt = chat.call_args.args[4]
        self.assertIn("no media references supplied", user_prompt)
        offload.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434", ["test-chat"])

    def test_picture_one_binds_subject_one_and_vision_model_is_offloaded(self):
        class FakeImages:
            shape = (1, 64, 64, 3)

            def __getitem__(self, _index):
                return object()

        payload = json.loads(_model_response())
        payload["subjects"][0]["source_labels"] = ["<Picture 1>"]
        kwargs = _generate_kwargs()
        kwargs.update({
            "vision_model": "test-vision",
            "reference_images": FakeImages(),
            "reference_image_notes": "the protagonist's identity",
        })
        node = STUDIO.MultishotAdvanceRef2VAPromptStudio()
        with mock.patch.object(STUDIO, "_tensor_to_pil", return_value=object()), \
                mock.patch.object(STUDIO, "_pil_to_b64", return_value="png64"), \
                mock.patch.object(
                    STUDIO, "_vision_completion",
                    return_value="literal visible identity") as vision, \
                mock.patch.object(
                    STUDIO, "_chat_completion",
                    return_value=json.dumps(payload)) as chat, \
                mock.patch.object(
                    STUDIO, "_offload_model",
                    return_value="unloaded via Ollama keep_alive=0") as handoff, \
                mock.patch.object(
                    STUDIO, "_offload_models",
                    return_value=["test-chat: unloaded"]) as offload:
            result = node.generate(**kwargs)

        self.assertEqual(len(result["result"]), 1)
        self.assertIn("reference_images: 1", result["result"][0])
        vision.assert_called_once()
        user_prompt = chat.call_args.args[4]
        self.assertIn("identity_subject: <Subject 1>", user_prompt)
        self.assertIn("literal visible identity", user_prompt)
        handoff.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434", "test-vision")
        offload.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434",
            ["test-chat"])
        self.assertIn(
            "test-vision: unloaded via Ollama keep_alive=0 after visual analysis",
            result["result"][0],
        )

    def test_shared_vision_and_chat_model_is_not_unloaded_between_stages(self):
        class FakeImages:
            shape = (1, 64, 64, 3)

            def __getitem__(self, _index):
                return object()

        kwargs = _generate_kwargs()
        kwargs.update({
            "chat_model": "shared-model",
            "vision_model": "shared-model",
            "reference_images": FakeImages(),
        })
        node = STUDIO.MultishotAdvanceRef2VAPromptStudio()
        with mock.patch.object(STUDIO, "_tensor_to_pil", return_value=object()), \
                mock.patch.object(STUDIO, "_pil_to_b64", return_value="png64"), \
                mock.patch.object(
                    STUDIO, "_vision_completion",
                    return_value="literal visible identity"), \
                mock.patch.object(
                    STUDIO, "_chat_completion",
                    return_value=_model_response()), \
                mock.patch.object(STUDIO, "_offload_model") as handoff, \
                mock.patch.object(
                    STUDIO, "_offload_models",
                    return_value=["shared-model: unloaded"]) as offload:
            node.generate(**kwargs)

        handoff.assert_not_called()
        offload.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434",
            ["shared-model", "shared-model"],
        )

    def test_failed_vision_handoff_blocks_chat_and_finally_retries_cleanup(self):
        class FakeImages:
            shape = (1, 64, 64, 3)

            def __getitem__(self, _index):
                return object()

        kwargs = _generate_kwargs()
        kwargs.update({
            "vision_model": "test-vision",
            "reference_images": FakeImages(),
        })
        node = STUDIO.MultishotAdvanceRef2VAPromptStudio()
        with mock.patch.object(STUDIO, "_tensor_to_pil", return_value=object()), \
                mock.patch.object(STUDIO, "_pil_to_b64", return_value="png64"), \
                mock.patch.object(
                    STUDIO, "_vision_completion",
                    return_value="literal visible identity"), \
                mock.patch.object(STUDIO, "_chat_completion") as chat, \
                mock.patch.object(
                    STUDIO, "_offload_model",
                    side_effect=RuntimeError("synthetic unload failure")), \
                mock.patch.object(
                    STUDIO, "_offload_models",
                    return_value=["test-vision: unloaded on retry"]) as offload:
            with self.assertRaisesRegex(
                    STUDIO.H3PromptStudioError,
                    "could not be unloaded before prompt generation"):
                node.generate(**kwargs)

        chat.assert_not_called()
        offload.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434", ["test-vision"])

    def test_chat_failure_still_offloads_attempted_model(self):
        node = STUDIO.MultishotAdvanceRef2VAPromptStudio()
        with mock.patch.object(
                STUDIO, "_chat_completion",
                side_effect=STUDIO.H3PromptStudioError("synthetic failure")), \
                mock.patch.object(
                    STUDIO, "_offload_models",
                    return_value=["test-chat: unloaded"]) as offload:
            with self.assertRaisesRegex(
                    STUDIO.H3PromptStudioError, "synthetic failure"):
                node.generate(**_generate_kwargs())
        offload.assert_called_once_with(
            "ollama", "http://127.0.0.1:11434", ["test-chat"])

    def test_backend_specific_offload_endpoints(self):
        cases = [
            ("ollama", "/api/generate", "keep_alive", 0),
            ("lmstudio", "/api/v1/models/unload", "instance_id", "model-x"),
            ("llamacpp", "/models/unload", "model", "model-x"),
        ]
        for backend, suffix, key, expected in cases:
            with self.subTest(backend=backend), mock.patch.object(
                    STUDIO, "_request_json", return_value={}) as request:
                STUDIO._offload_model(
                    backend, "http://127.0.0.1:9999", "model-x")
                url, payload, _timeout = request.call_args.args
                self.assertTrue(url.endswith(suffix))
                self.assertEqual(payload[key], expected)


if __name__ == "__main__":
    unittest.main()
