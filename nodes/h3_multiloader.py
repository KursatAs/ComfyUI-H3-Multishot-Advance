# -*- coding: utf-8 -*-
"""Complete MiniMax-H3 stack loader node for H3 Multishot Advance."""

try:
    from .h3_notify import h3_error as _h3_error
except Exception:
    try:
        from h3_notify import h3_error as _h3_error
    except Exception:
        def _h3_error(*_args, **_kwargs):
            return False

try:
    from .h3_model_runtime import _MultishotAdvanceModelLoaderSupport
except Exception:
    from h3_model_runtime import _MultishotAdvanceModelLoaderSupport

try:
    from .h3_clip_runtime import _MultishotAdvanceClipLoaderSupport
except Exception:
    from h3_clip_runtime import _MultishotAdvanceClipLoaderSupport


def _h3_fail(message, exc_type=RuntimeError,
             title="Multishot Advance Multi Model Loader", tag=None):
    msg = str(message)
    _h3_error(msg, title=title, tag=tag)
    return exc_type(msg)


class MultishotAdvanceMultiModelLoader:
    """Load the full MiniMax-H3 model stack from one node."""

    MODEL_SLOT_1 = "model_1"
    MODEL_SLOT_2 = "model_2"

    @staticmethod
    def _vae_names():
        import folder_paths
        try:
            names = list(folder_paths.get_filename_list("vae"))
        except Exception:
            names = []
        return sorted(set(names)) or ["(no VAE files found)"]

    @staticmethod
    def _pick_vae(names, kind):
        lk = str(kind).lower()
        for name in names:
            low = str(name).lower()
            if ("minimax" in low and "h3" in low and lk in low
                    and "vae" in low):
                return name
        for name in names:
            low = str(name).lower()
            if lk in low and "vae" in low:
                return name
        for name in names:
            if lk in str(name).lower():
                return name
        return names[0]

    @staticmethod
    def _clip_type_default(spec):
        if not isinstance(spec, tuple) or not spec:
            return spec
        values = spec[0]
        options = dict(spec[1]) if len(spec) > 1 and isinstance(spec[1], dict) else {}
        try:
            if "minimax" in values:
                options["default"] = "minimax"
        except TypeError:
            pass
        return (values, options, *spec[2:])

    @staticmethod
    def _model_slot_spec(spec, label):
        if not isinstance(spec, tuple) or not spec:
            return spec
        values = spec[0]
        options = dict(spec[1]) if len(spec) > 1 and isinstance(spec[1], dict) else {}
        options["tooltip"] = (
            f"{label}. Pick a MiniMax-H3 diffusion model. Only the slot chosen "
            "by active_model is loaded.")
        return (values, options, *spec[2:])

    @classmethod
    def INPUT_TYPES(cls):
        model_inputs = _MultishotAdvanceModelLoaderSupport.input_types()
        clip_inputs = _MultishotAdvanceClipLoaderSupport.input_types()
        vaes = cls._vae_names()
        # KursatAs 2026-08-18: One H3 stack loader keeps the canvas
        # clean while preserving the exact proven model/CLIP/VAE loaders.
        model_spec = model_inputs["required"]["model_name"]
        return {"required": {
            "model_1_name": cls._model_slot_spec(model_spec, "Model slot 1"),
            "model_2_name": cls._model_slot_spec(model_spec, "Model slot 2"),
            "clip_name": clip_inputs["required"]["clip_name"],
            "clip_type": cls._clip_type_default(
                clip_inputs["required"]["type"]),
            "video_vae_name": (vaes, {
                "default": cls._pick_vae(vaes, "video"),
                "tooltip": "MiniMax-H3 video VAE. Defaults to the first "
                           "minimax/h3/video VAE match when available."}),
            "audio_vae_name": (vaes, {
                "default": cls._pick_vae(vaes, "audio"),
                "tooltip": "MiniMax-H3 audio VAE. Defaults to the first "
                           "minimax/h3/audio VAE match when available."}),
        }, "optional": {
            "activation_reserve_gb":
                model_inputs["optional"]["activation_reserve_gb"],
            "mmproj_name": clip_inputs["optional"]["mmproj_name"],
            "active_model": ((cls.MODEL_SLOT_1, cls.MODEL_SLOT_2), {
                "default": cls.MODEL_SLOT_1,
                "tooltip": "Choose which MiniMax-H3 model slot is loaded. "
                           "The inactive slot is not loaded at all."}),
        }}

    RETURN_TYPES = ("MODEL", "CLIP", "VAE", "VAE")
    RETURN_NAMES = ("model", "clip", "video_vae", "audio_vae")
    FUNCTION = "load"
    CATEGORY = "loaders/minimax"
    DESCRIPTION = ("Load the complete MiniMax-H3 stack: diffusion model, "
                   "text encoder, video VAE, and audio VAE.")

    @classmethod
    def VALIDATE_INPUTS(cls, **kwargs):
        return True

    def load(self, model_1_name, model_2_name, clip_name, clip_type, video_vae_name,
             audio_vae_name, activation_reserve_gb=-1.0,
             mmproj_name="(auto)", active_model=MODEL_SLOT_1):
        import nodes as core_nodes
        if str(video_vae_name).startswith("(no VAE"):
            raise _h3_fail("No VAE files found. Install the MiniMax-H3 video "
                           "and audio VAE files, then restart ComfyUI.",
                           RuntimeError, "H3 VAE missing",
                           tag="MultishotAdvanceMultiModelLoader")
        if str(audio_vae_name).startswith("(no VAE"):
            raise _h3_fail("No VAE files found. Install the MiniMax-H3 video "
                           "and audio VAE files, then restart ComfyUI.",
                           RuntimeError, "H3 VAE missing",
                           tag="MultishotAdvanceMultiModelLoader")

        active_model = str(active_model or self.MODEL_SLOT_1)
        if active_model not in (self.MODEL_SLOT_1, self.MODEL_SLOT_2):
            active_model = self.MODEL_SLOT_1
        model_name = model_2_name if active_model == self.MODEL_SLOT_2 else model_1_name

        # KursatAs 2026-08-20: dual model slots are a fast switch, not a
        # two-model loader. Only the selected MiniMax-H3 checkpoint is touched;
        # the inactive slot creates no disk load and no VRAM allocation.
        model = _MultishotAdvanceModelLoaderSupport().load(
            model_name, activation_reserve_gb)[0]
        clip = _MultishotAdvanceClipLoaderSupport().load(
            clip_name, clip_type, mmproj_name)[0]
        vae_loader = core_nodes.VAELoader()
        try:
            video_vae = vae_loader.load_vae(video_vae_name)[0]
        except Exception as e:
            raise _h3_fail("Video VAE could not be loaded: %s" % e,
                           RuntimeError, "H3 video VAE missing",
                           tag="MultishotAdvanceMultiModelLoader")
        try:
            audio_vae = vae_loader.load_vae(audio_vae_name)[0]
        except Exception as e:
            raise _h3_fail("Audio VAE could not be loaded: %s" % e,
                           RuntimeError, "H3 audio VAE missing",
                           tag="MultishotAdvanceMultiModelLoader")
        # KursatAs 2026-08-19: project cache must identify the model
        # stack by stable names after a ComfyUI restart; runtime object ids are
        # deliberately not usable for long-lived projects.
        for obj, attrs in (
            (clip, {
                "h3_clip_name": clip_name,
                "h3_clip_type": clip_type,
                "h3_mmproj_name": mmproj_name,
            }),
            (video_vae, {
                "h3_vae_name": video_vae_name,
                "h3_vae_role": "video",
            }),
            (audio_vae, {
                "h3_vae_name": audio_vae_name,
                "h3_vae_role": "audio",
            }),
        ):
            for key, value in attrs.items():
                try:
                    setattr(obj, key, str(value))
                except Exception:
                    pass
        print("[Multishot-Advance] active %s loaded model=%r, clip=%r, "
              "video_vae=%r, audio_vae=%r" % (
                  active_model, model_name, clip_name, video_vae_name,
                  audio_vae_name), flush=True)
        return (model, clip, video_vae, audio_vae)


NODE_CLASS_MAPPINGS = {
    "MultishotAdvanceMultiModelLoader": MultishotAdvanceMultiModelLoader,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceMultiModelLoader":
        "Multishot Advance Multi Model Loader",
}
