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


# KursatAs 2026-08-29: Resolve the executable node's connected outputs so model,
# CLIP, and each remaining VAE are loaded only when their own output is consumed.
def _connected_output_indices(prompt, unique_id):
    """Return output slots referenced by the current executable prompt."""
    node_id = str(unique_id) if unique_id is not None else ""
    if node_id and isinstance(prompt, dict):
        connected = set()
        for node in prompt.values():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs", {})
            if not isinstance(inputs, dict):
                continue
            for value in inputs.values():
                if (isinstance(value, (list, tuple)) and len(value) == 2
                        and str(value[0]) == node_id
                        and isinstance(value[1], int)
                        and 0 <= value[1] < 4):
                    connected.add(value[1])
        return connected

    # Direct Python callers have no executable graph to inspect. Preserve the
    # historical complete-stack behavior for that non-ComfyUI path.
    return {0, 1, 2, 3}


class MultishotAdvanceMultiModelLoader:
    """Load the full MiniMax-H3 model stack from one node."""

    MODEL_SLOT_1 = "model_1"
    MODEL_SLOT_2 = "model_2"
    MODEL_SLOT_3 = "model_3"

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
            if ("minimax" in low and "h3" in low
                    and lk in low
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
        options.setdefault(
            "tooltip",
            "CLIP loader architecture. MiniMax-H3 uses the minimax type.")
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
        # KursatAs 2026-08-29: Publish the canonical video-project
        # model/video/audio/CLIP order. Output connections come from ComfyUI's
        # hidden PROMPT graph, never from a user-facing connection-mask widget.
        return {"required": {
            "model_1_name": cls._model_slot_spec(model_spec, "Model slot 1"),
            "model_2_name": cls._model_slot_spec(model_spec, "Model slot 2"),
            "model_3_name": cls._model_slot_spec(model_spec, "Model slot 3"),
            "video_vae_name": (vaes, {
                "default": cls._pick_vae(vaes, "video"),
                "tooltip": "MiniMax-H3 video VAE. Defaults to the first "
                           "minimax/h3/video VAE match when available."}),
            "audio_vae_name": (vaes, {
                "default": cls._pick_vae(vaes, "audio"),
                "tooltip": "MiniMax-H3 audio VAE. Defaults to the first "
                           "minimax/h3/audio VAE match when available."}),
            "clip_name": clip_inputs["required"]["clip_name"],
            "clip_type": cls._clip_type_default(
                clip_inputs["required"]["type"]),
            "mmproj_name": clip_inputs["optional"]["mmproj_name"],
            "active_model": ((cls.MODEL_SLOT_1, cls.MODEL_SLOT_2,
                              cls.MODEL_SLOT_3), {
                "default": cls.MODEL_SLOT_1,
                "tooltip": "Choose which MiniMax-H3 model slot is loaded. "
                           "The inactive slots are not loaded at all."}),
            "activation_reserve_gb":
                model_inputs["optional"]["activation_reserve_gb"],
        }, "hidden": {
            "prompt": "PROMPT",
            "unique_id": "UNIQUE_ID",
        }}

    # KursatAs 2026-08-29: Keep output order aligned with the video-project
    # input order and the frontend's legacy-video link migration table.
    RETURN_TYPES = ("MODEL", "VAE", "VAE", "CLIP")
    RETURN_NAMES = ("model", "video_vae", "audio_vae", "clip")
    OUTPUT_TOOLTIPS = (
        "Loads the model selected by active_model only when this output is connected.",
        "Loads video_vae_name only when this output is connected.",
        "Loads audio_vae_name only when this output is connected.",
        "Loads clip_name/mmproj_name only when this output is connected.",
    )
    FUNCTION = "load"
    CATEGORY = "loaders/minimax"
    DESCRIPTION = ("Lazy-load one selected MiniMax-H3 model, one video VAE, "
                   "one audio VAE, and CLIP. Each resource is "
                   "loaded only when its corresponding output is connected.")

    @classmethod
    def VALIDATE_INPUTS(cls, **kwargs):
        return True

    @classmethod
    def IS_CHANGED(cls, prompt=None, unique_id=None, **_kwargs):
        # KursatAs 2026-08-29: Connection changes invalidate ComfyUI's cached
        # tuple without exposing an implementation widget on the node canvas.
        connected = _connected_output_indices(prompt, unique_id)
        return "".join("1" if index in connected else "0" for index in range(4))

    def load(self, model_1_name, model_2_name, model_3_name,
             video_vae_name, audio_vae_name,
             clip_name, clip_type, mmproj_name="(auto)",
             active_model=MODEL_SLOT_1, activation_reserve_gb=-1.0,
             prompt=None, unique_id=None):
        # KursatAs 2026-08-29: Connection gating is resolved before importing
        # or invoking any heavyweight loader, so an unused output allocates
        # neither disk I/O nor VRAM.
        connected = _connected_output_indices(prompt, unique_id)

        active_model = str(active_model or self.MODEL_SLOT_1)
        model_names = {
            self.MODEL_SLOT_1: model_1_name,
            self.MODEL_SLOT_2: model_2_name,
            self.MODEL_SLOT_3: model_3_name,
        }
        if active_model not in model_names:
            active_model = self.MODEL_SLOT_1
        model_name = model_names[active_model]

        # KursatAs 2026-08-29: the three model slots are a fast switch, not a
        # three-model loader. Only the selected MiniMax-H3 checkpoint is
        # touched; inactive slots create no disk load or VRAM allocation.
        model = None
        if 0 in connected:
            model = _MultishotAdvanceModelLoaderSupport().load(
                model_name, activation_reserve_gb)[0]

        clip = None
        if 3 in connected:
            clip = _MultishotAdvanceClipLoaderSupport().load(
                clip_name, clip_type, mmproj_name)[0]

        vae_names = (video_vae_name, audio_vae_name)
        for index, vae_name in enumerate(vae_names, start=1):
            if index in connected and str(vae_name).startswith("(no VAE"):
                raise _h3_fail(
                    "No VAE files found. Install the MiniMax-H3 video and "
                    "audio VAE files, then restart ComfyUI.",
                    RuntimeError, "H3 VAE missing",
                    tag="MultishotAdvanceMultiModelLoader")

        vae_loader = None
        if connected.intersection((1, 2)):
            import nodes as core_nodes
            vae_loader = core_nodes.VAELoader()

        video_vae = None
        if 1 in connected:
            try:
                video_vae = vae_loader.load_vae(video_vae_name)[0]
            except Exception as e:
                raise _h3_fail(
                    "Video VAE could not be loaded: %s" % e,
                    RuntimeError, "H3 video VAE missing",
                    tag="MultishotAdvanceMultiModelLoader")

        audio_vae = None
        if 2 in connected:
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
                "h3_vae_slot": "video_vae",
            }),
            (audio_vae, {
                "h3_vae_name": audio_vae_name,
                "h3_vae_role": "audio",
            }),
        ):
            if obj is None:
                continue
            for key, value in attrs.items():
                try:
                    setattr(obj, key, str(value))
                except Exception:
                    pass
        labels = ("model", "video_vae", "audio_vae", "clip")
        loaded = [labels[index] for index in sorted(connected)]
        skipped = [label for index, label in enumerate(labels)
                   if index not in connected]
        print("[Multishot-Advance] active %s lazy load; loaded=%s; skipped=%s" % (
            active_model, ",".join(loaded) or "none",
            ",".join(skipped) or "none"), flush=True)
        return (model, video_vae, audio_vae, clip)


NODE_CLASS_MAPPINGS = {
    "MultishotAdvanceMultiModelLoader": MultishotAdvanceMultiModelLoader,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceMultiModelLoader":
        "Multishot Advance Multi Model Loader",
}
