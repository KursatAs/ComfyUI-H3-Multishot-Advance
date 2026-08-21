"""Regression tests for warnings that must not stop an executable workflow."""

import sys
import types
import unittest
from unittest import mock

from nodes.h3_multishot_sampler import _parse_script
from nodes.h3_prompt_builder import MultishotAdvancePromptBuilder
from nodes.h3_sampler_runtime import h3_apply_context_pin
from nodes.h3_sampler_setup import (
    h3_load_upscale_model,
    h3_make_stream_assembler,
)
from nodes.h3_upscale import _upscale_frames_with_fallback
from nodes.h3_video_save_player import (
    MultishotAdvanceVideoSavePlayer,
    _audio_to_wav,
    _encode_video,
    _selected_codec,
)


class RecoverableSamplerFallbackTests(unittest.TestCase):
    def test_malformed_json_like_script_falls_back_to_plain_text(self):
        source = "{ this is not valid JSON and cannot be repaired"
        with mock.patch(
                "nodes.h3_multishot_sampler._h3_warning") as warning:
            shots = _parse_script(source)
        self.assertEqual(shots, [source])
        warning.assert_called_once()

    def test_missing_optional_upscale_model_returns_none(self):
        with mock.patch(
                "nodes.h3_sampler_setup._load_up_model",
                side_effect=RuntimeError("missing model")), mock.patch(
                    "nodes.h3_sampler_setup._h3_warning") as warning:
            model = h3_load_upscale_model(
                "missing.pth", 2.0, 64, 64, 24, 1)
        self.assertIsNone(model)
        warning.assert_called_once()

    def test_runtime_upscale_failure_uses_non_model_fallback(self):
        frames = object()
        model = object()
        with mock.patch(
                "nodes.h3_upscale._upscale_frames",
                side_effect=[RuntimeError("model failed"), "fallback-frames"]
                ) as upscale, mock.patch(
                    "nodes.h3_upscale._h3_warning") as warning:
            result, surviving_model = _upscale_frames_with_fallback(
                frames, 2.0, model, "test", 1)
        self.assertEqual(result, "fallback-frames")
        self.assertIsNone(surviving_model)
        self.assertEqual(upscale.call_args_list[1].args[2], None)
        warning.assert_called_once()

    def test_missing_context_pin_dependency_skips_pin(self):
        with mock.patch(
                "nodes.h3_sampler_runtime._motion_context_class_or_fail",
                return_value=None):
            result = h3_apply_context_pin(
                cond="conditioning",
                continuity="context_pin",
                si=1,
                cp_prev={"samples": object()},
                video_vae=object(),
                latent=object(),
                two_pass_upscale=False,
                tp_tr=None,
                tp_lat_h1=None,
                tp_lat_w1=None,
                pin_frames="22",
                pin_renorm=False,
                pin_sig0=1.0,
                chain_gain_control="off",
                pin_hf0=2.0,
                cg_ref=None,
                cg_last_raw=None,
                pin_noise=0.0,
                shot_seed=0,
                audio_pin_frames=0,
            )
        self.assertEqual(result, ("conditioning", 0, 1.0, 2.0))

    def test_low_ram_dependency_failure_falls_back_before_render(self):
        folder_paths = types.ModuleType("folder_paths")
        folder_paths.get_output_directory = lambda: "unused-output"
        with mock.patch.dict(sys.modules, {"folder_paths": folder_paths}), \
                mock.patch(
                    "nodes.h3_stream_master._ffmpeg",
                    side_effect=RuntimeError("ffmpeg missing")), mock.patch(
                    "nodes.h3_sampler_setup._h3_warning") as warning:
            assembler = h3_make_stream_assembler(True, "off", "off")
        self.assertIsNone(assembler)
        warning.assert_called_once()


class RecoverableVideoFallbackTests(unittest.TestCase):
    def test_incompatible_container_codec_uses_safe_default(self):
        with mock.patch(
                "nodes.h3_video_save_player._h3_warning") as warning:
            codec = _selected_codec("MP4", "VP9")
        self.assertEqual(codec, "H.264")
        warning.assert_called_once()

    def test_invalid_optional_audio_is_dropped(self):
        with mock.patch(
                "nodes.h3_video_save_player._h3_warning") as warning:
            path = _audio_to_wav({"waveform": object(), "sample_rate": "bad"})
        self.assertIsNone(path)
        warning.assert_called_once()

    def test_metadata_encode_failure_retries_without_metadata(self):
        attempts = []

        def build_command(*args):
            return args[14], args[15]

        def pipe_frames(command, *_args):
            attempts.append(command)
            if command[0] is not None:
                raise RuntimeError("metadata mux unsupported")

        with mock.patch(
                "nodes.h3_video_save_player._resolve_ffmpeg",
                return_value="ffmpeg"), mock.patch(
                    "nodes.h3_video_save_player._shape_and_dims",
                    return_value=(1, 64, 64, 64, 64, 3)), mock.patch(
                    "nodes.h3_video_save_player._audio_to_wav",
                    return_value=None), mock.patch(
                    "nodes.h3_video_save_player._write_metadata_file",
                    return_value="metadata.tmp"), mock.patch(
                    "nodes.h3_video_save_player._available_encoders",
                    return_value="h264_nvenc"), mock.patch(
                    "nodes.h3_video_save_player._build_command",
                    side_effect=build_command), mock.patch(
                    "nodes.h3_video_save_player._pipe_frames",
                    side_effect=pipe_frames), mock.patch(
                    "nodes.h3_video_save_player._h3_warning") as warning:
            result = _encode_video(
                images=object(),
                audio=None,
                output_path="output.mp4",
                fps=24.0,
                container="MP4",
                codec="H.264",
                quality=20,
                preset="medium",
                bit_depth="8-bit",
                audio_mode="no_audio",
                audio_codec="Auto",
                audio_bitrate="192k",
                crop_to_audio=False,
                save_metadata=True,
                prompt={"workflow": "test"},
                extra_pnginfo=None,
                dimension_policy="pad_to_even",
                pingpong=False,
            )
        self.assertEqual(attempts, [
            ("metadata.tmp", "h264_nvenc"),
            (None, "h264_nvenc"),
        ])
        self.assertEqual(result["encoder"], "h264_nvenc")
        warning.assert_called_once()

    def test_missing_video_path_uses_connected_images(self):
        folder_paths = types.ModuleType("folder_paths")
        folder_paths.get_output_directory = lambda: "output"
        folder_paths.get_temp_directory = lambda: "temp"
        meta = {
            "width": 64,
            "height": 64,
            "frames": 1,
            "fps": 24.0,
            "duration": 1 / 24.0,
            "codec": "H.264",
            "encoder": "libx264",
            "has_audio": False,
        }
        entry = {"frames": 1, "duration": 1 / 24.0}
        with mock.patch.dict(sys.modules, {"folder_paths": folder_paths}), \
                mock.patch(
                    "nodes.h3_video_save_player._shape_and_dims",
                    return_value=(1, 64, 64, 64, 64, 3)), mock.patch(
                    "nodes.h3_video_save_player._selected_codec",
                    return_value="H.264"), mock.patch(
                    "nodes.h3_video_save_player._target_path",
                    return_value="output.mp4"), mock.patch(
                    "nodes.h3_video_save_player._encode_video",
                    return_value=meta), mock.patch(
                    "nodes.h3_video_save_player._entry_for_path",
                    return_value=entry), mock.patch(
                    "nodes.h3_video_save_player._h3_warning") as warning:
            result = MultishotAdvanceVideoSavePlayer().save_or_preview(
                source_mode="use_video_path",
                fps=24.0,
                filename_prefix="test",
                save_output=True,
                container="MP4",
                video_codec="H.264",
                quality=20,
                preset="medium",
                bit_depth="8-bit",
                audio_mode="no_audio",
                audio_codec="Auto",
                audio_bitrate="192k",
                crop_to_audio=False,
                pingpong=False,
                dimension_policy="pad_to_even",
                save_metadata=True,
                preview_height=320,
                images=object(),
                video_path="",
            )
        self.assertEqual(result["result"][0], "output.mp4")
        warning.assert_called_once()


class RecoverableBuilderFallbackTests(unittest.TestCase):
    def test_external_import_without_execution_blocker_compiles_inline(self):
        with mock.patch(
                "nodes.h3_prompt_builder._H3ExecutionBlocker", None), mock.patch(
                    "nodes.h3_prompt_builder._h3_warning") as warning:
            result = MultishotAdvancePromptBuilder().build(
                project_name="fallback-test",
                subject_name="",
                subject_description="",
                shot_script="[Shot 1] Old action.",
                external_prompt_input="[Shot 1] Imported action.",
            )
        self.assertIsInstance(result, tuple)
        self.assertIn("Imported action", result[0])
        warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
