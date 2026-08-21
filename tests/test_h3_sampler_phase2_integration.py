"""Static integration guards for the Faz 2 sampler wiring."""

import inspect
import unittest

from nodes.h3_multishot_sampler import MultishotAdvanceSampler
from nodes.h3_prompt_contract import H3_PROMPT_CONTRACT_REVISION
from nodes.h3_sampler_cache import h3_build_sampler_cache_base
from nodes.h3_sampler_schema import h3_memory_sampler_input_types


class SamplerPhase2IntegrationTests(unittest.TestCase):
    def test_new_frame_inputs_are_append_only(self):
        optional = list(h3_memory_sampler_input_types()["optional"])
        self.assertEqual(optional[-3:], ["project", "first_frame", "last_frame"])

    def test_run_accepts_real_first_and_last_frames(self):
        parameters = inspect.signature(MultishotAdvanceSampler.run).parameters
        self.assertIn("first_frame", parameters)
        self.assertIn("last_frame", parameters)

    def test_cache_key_tracks_contract_and_real_frame_inputs(self):
        cache = h3_build_sampler_cache_base(
            width=64,
            height=64,
            frames_per_shot=24,
            seed=0,
            steps=8,
            seed_per_shot=True,
            sampler_name="sampler",
            scheduler="scheduler",
            sigmas=None,
            memory_frames=0,
            anchor_frames=0,
            bank_pinned=1,
            chain_gain_control="off",
            bank_clip_frames=22,
            continuity="cut",
            color_level="off",
            join_anchor_noise=0.0,
            join_blend=False,
            handoff_release=0.0,
            bank_ref_noise=0.0,
            end_anchor=False,
            join_fx="off",
            audio_lock=True,
            handoff_taper=0,
            handoff_depth="block",
            self_anchor_voice=False,
            reference_image_size="match",
            preview_first_shot=False,
            save_every_shot=False,
            output_scale=1.0,
            upscale_model_name="(none)",
            master_normalize="off",
            pin_frames="22",
            pin_noise=0.0,
            pin_renorm=False,
            reference_subjects="",
            audio_pin_frames=0,
            model=object(),
            clip=object(),
            video_vae=object(),
            audio_vae=object(),
            start_image=None,
            keyframe_images=None,
            first_frame="first",
            last_frame="last",
            reference_images=None,
            guide_audio=None,
            voice_ref=None,
            reference_video=None,
            reference_video_audio=None,
        )
        self.assertEqual(
            cache["prompt_contract_revision"], H3_PROMPT_CONTRACT_REVISION)
        self.assertIn("first_frame", cache["inputs"])
        self.assertIn("last_frame", cache["inputs"])


if __name__ == "__main__":
    unittest.main()
