# -*- coding: utf-8 -*-
"""CLIP/text encoder loading support for H3 Multishot Advance."""

try:
    from .h3_notify import h3_error as _h3_error
except Exception:
    try:
        from h3_notify import h3_error as _h3_error
    except Exception:
        def _h3_error(*_args, **_kwargs):
            return False


def _h3_fail(message, exc_type=RuntimeError,
             title="Multishot Advance Multi Model Loader", tag=None):
    msg = str(message)
    _h3_error(msg, title=title, tag=tag)
    return exc_type(msg)



def _mmproj_postprocess(gg_loader, vsd, label):
    """Normalize an explicitly loaded GGUF vision sidecar for H3."""
    import torch
    try:
        sd_map_replace = gg_loader.sd_map_replace
        CLIP_VISION_SD_MAP = gg_loader.CLIP_VISION_SD_MAP
        dequantize_tensor = gg_loader.dequantize_tensor
        is_quantized = gg_loader.is_quantized
    except AttributeError as e:
        _msg = (
            f"This ComfyUI-GGUF build does not expose the vision key map "
            f"({e}), so an explicitly chosen mmproj cannot be renamed to the "
            f"layout the encoder expects. Set mmproj_name back to (auto) and "
            f"keep the mmproj beside the encoder with a matching name.")
        raise _h3_fail(_msg, RuntimeError, "H3 mmproj incompatible",
                       tag="MultishotAdvanceMultiModelLoader")

    # KursatAs 2026-08-23: Combine split patch embeddings into H3's 5D form.
    if "v.patch_embd.weight.1" in vsd:
        w1 = dequantize_tensor(vsd.pop("v.patch_embd.weight"),
                               dtype=torch.float32)
        w2 = dequantize_tensor(vsd.pop("v.patch_embd.weight.1"),
                               dtype=torch.float32)
        vsd["v.patch_embd.weight"] = torch.stack([w1, w2], dim=2)

    # KursatAs 2026-08-23: Apply the upstream vision-tower key map.
    vsd = sd_map_replace(vsd, CLIP_VISION_SD_MAP)

    # KursatAs 2026-08-23: Fuse split attention projections for H3.
    if "visual.blocks.0.attn_q.weight" in vsd:
        attns = {}
        for k, v in vsd.items():
            if any(x in k for x in ("attn_q", "attn_k", "attn_v")):
                k_attn, k_name = k.rsplit(".attn_", 1)
                k_attn += ".attn.qkv." + k_name.split(".")[-1]
                attns.setdefault(k_attn, {})[k_name] = dequantize_tensor(
                    v, dtype=(torch.bfloat16 if is_quantized(v)
                              else torch.float16))
        for k, v in attns.items():
            sfx = k.split(".")[-1]
            vsd[k] = torch.cat([v[f"q.{sfx}"], v[f"k.{sfx}"], v[f"v.{sfx}"]],
                               dim=0)

    if not any(k.startswith("visual.") for k in vsd):
        _msg = (
            f"The mmproj '{label}' loaded but produced no visual.* tensors, so "
            f"it is not a vision sidecar for this encoder. Pick the -mmproj "
            f"file that belongs to the encoder you selected, or set "
            f"mmproj_name to (auto).")
        raise _h3_fail(_msg, RuntimeError, "H3 mmproj invalid",
                       tag="MultishotAdvanceMultiModelLoader")
    return vsd


class _MultishotAdvanceClipLoaderSupport:
    """Internal CLIP-loading support used by Multishot Advance loader."""

    @classmethod
    def input_types(cls):
        import os
        import folder_paths
        files = set(folder_paths.get_filename_list("text_encoders"))
        for d in folder_paths.get_folder_paths("text_encoders"):
            if not os.path.isdir(d):
                continue
            # KursatAs 2026-08-23: Include GGUF encoders in nested folders.
            for root, _dirs, fs in os.walk(d):
                for f in fs:
                    if f.lower().endswith(".gguf") and "mmproj" not in f.lower():
                        files.add(os.path.relpath(os.path.join(root, f), d))
        mm = ["(auto)"]
        for d in folder_paths.get_folder_paths("text_encoders"):
            if not os.path.isdir(d):
                continue
            for root, _dirs, fs in os.walk(d):
                for f in fs:
                    if f.lower().endswith(".gguf") and "mmproj" in f.lower():
                        mm.append(os.path.relpath(os.path.join(root, f), d))
        import nodes as core_nodes
        types = core_nodes.CLIPLoader.INPUT_TYPES()["required"]["type"]
        return {"required": {
            "clip_name": (sorted(files), {
                "tooltip": "safetensors or GGUF - routed automatically. GGUF "
                           "encoders auto-pair their -mmproj vision sidecar."}),
            "type": types,
        }, "optional": {
            # KursatAs 2026-08-23: Append widgets to preserve saved value order.
            "mmproj_name": (mm, {
                "default": "(auto)",
                "tooltip": "Vision sidecar for a GGUF encoder. '(auto)' uses "
                           "ComfyUI-GGUF's pairing, which matches on FILENAME "
                           "inside the encoder's own folder - rename either "
                           "file, or split them across folders, and the match "
                           "fails. If auto finds nothing and exactly one "
                           "mmproj sits beside the encoder, that one is used "
                           "anyway. Pick a file here to override entirely; "
                           "then names and folders do not matter."}),
        }}

    # KursatAs 2026-08-23: Ordered fixes prevent replacement output from
    # matching a later legacy-key rule.
    _VISION_FIXES = [
        ("visual.merger.ln_q.", "visual.merger.norm."),
        ("attn_qkv.", "attn.qkv."),
        ("mlp.up_proj.", "mlp.linear_fc1."),
        ("mlp.down_proj.", "mlp.linear_fc2."),
        (".fc1.", ".linear_fc1."),
        (".fc2.", ".linear_fc2."),
        ("v.position_embd.weight", "visual.pos_embed.weight"),
    ]

    def load(self, clip_name, type, mmproj_name="(auto)"):
        import os
        import re
        import sys
        import nodes as core_nodes
        if not clip_name.lower().endswith(".gguf"):
            return core_nodes.CLIPLoader().load_clip(clip_name, type=type)

        gg_cls = core_nodes.NODE_CLASS_MAPPINGS.get("CLIPLoaderGGUF")
        if gg_cls is None:
            _msg = "ComfyUI-GGUF not loaded - install/enable it and restart."
            raise _h3_fail(_msg, RuntimeError, "H3 GGUF missing",
                           tag="MultishotAdvanceMultiModelLoader")
        gg = sys.modules[gg_cls.__module__]
        # KursatAs 2026-08-23: Resolve the sidecar helper from its defining
        # module because the node registry does not export it.
        gg_loader = sys.modules[gg.gguf_clip_loader.__module__]

        import folder_paths
        import comfy.sd
        import comfy.model_management
        clip_path = folder_paths.get_full_path("clip", clip_name)

        # KursatAs 2026-08-23: Map text weights, then keep H3's 50-layer shape.
        sd = gg.gguf_clip_loader(clip_path)
        drop = re.compile(r"model\.layers\.(5[0-9]|6[0-9])\.")
        sd = {k: v for k, v in sd.items()
              if not drop.match(k) and k not in ("model.norm.weight",
                                                 "lm_head.weight")}

        # KursatAs 2026-08-23: Resolve and normalize the vision sidecar, failing
        # clearly when filename-based auto-pairing cannot determine one.
        vsd = None
        if mmproj_name and mmproj_name != "(auto)":
            mm_path = folder_paths.get_full_path("text_encoders", mmproj_name)
            if not mm_path:
                _msg = (
                    f"mmproj_name '{mmproj_name}' is not in the "
                    f"text_encoders folder any more.")
                raise _h3_fail(_msg, RuntimeError, "H3 mmproj missing",
                               tag="MultishotAdvanceMultiModelLoader")
            vsd, _ = gg_loader.gguf_sd_loader(mm_path, is_text_model=True)
            vsd = _mmproj_postprocess(gg_loader, vsd, mmproj_name)
            print(f"[Multishot-Advance] vision sidecar (explicit): {mmproj_name}",
                  flush=True)
        else:
            vsd = gg_loader.gguf_mmproj_loader(clip_path)
            if not vsd:
                # KursatAs 2026-08-23: A sole adjacent mmproj is unambiguous.
                _dir = os.path.dirname(clip_path)
                cands = [f for f in os.listdir(_dir)
                         if f.lower().endswith(".gguf")
                         and "mmproj" in f.lower()]
                if len(cands) == 1:
                    vsd, _ = gg_loader.gguf_sd_loader(
                        os.path.join(_dir, cands[0]), is_text_model=True)
                    print(f"[Multishot-Advance] filename pairing failed, but "
                          f"'{cands[0]}' is the only mmproj beside the "
                          f"encoder - using it. Set mmproj_name to silence "
                          f"this.", flush=True)
        if not vsd:
            _msg = (
                f"No vision sidecar (-mmproj) resolved for '{clip_name}'. "
                f"The H3 encoder NEEDS its vision tower for image "
                f"references and shot chaining. Either keep the mmproj file "
                f"beside the encoder with a matching name, or just pick it "
                f"explicitly in this node's mmproj_name widget - with that "
                f"set, names and folders do not matter.")
            raise _h3_fail(_msg, RuntimeError, "H3 mmproj missing",
                           tag="MultishotAdvanceMultiModelLoader")
        # KursatAs 2026-08-23: Map ordered merger MLP slots to H3 layers.
        idxs = sorted({m.group(1) for k in vsd
                       for m in [re.match(r"visual\.merger\.mlp\.(\d+)\.", k)]
                       if m})
        # KursatAs 2026-08-23: Convert numeric deepstack IDs to list positions.
        ds = sorted({int(m.group(1)) for k in vsd
                     for m in [re.match(r"v\.deepstack\.(\d+)\.", k)]
                     if m})
        fixed = {}
        for k, v in vsd.items():
            for i, name in zip(idxs, ("linear_fc1", "linear_fc2")):
                k = k.replace(f"visual.merger.mlp.{i}.",
                              f"visual.merger.{name}.")
            for pos, layer in enumerate(ds):
                k = k.replace(f"v.deepstack.{layer}.",
                              f"visual.deepstack_merger_list.{pos}.")
            for a, b in self._VISION_FIXES:
                k = k.replace(a, b)
            fixed[k] = v
        sd.update(fixed)

        clip = comfy.sd.load_text_encoder_state_dicts(
            clip_type=getattr(comfy.sd.CLIPType, type.upper(),
                              comfy.sd.CLIPType.STABLE_DIFFUSION),
            state_dicts=[sd],
            model_options={
                "custom_operations": gg.GGMLOps,
                "initial_device":
                    comfy.model_management.text_encoder_offload_device(),
            },
            embedding_directory=folder_paths.get_folder_paths("embeddings"),
        )
        clip.patcher = gg.GGUFModelPatcher.clone(clip.patcher)
        return (clip,)
