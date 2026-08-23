# -*- coding: utf-8 -*-
"""VRAM/model residency helpers for the H3 Multishot sampler."""


def _h3_model_device(model, model_management):
    """Return the device that will actually host the H3 DiT."""
    device = getattr(model, "load_device", None)
    if device is None:
        device = model_management.get_torch_device()
    return device


def _h3_reclaim_device(model_management, device):
    """Unload finished models from one device without disturbing other GPUs."""
    before = model_management.get_free_memory(device)
    # KursatAs 2026-08-23: An unreachable target clears this device's managed
    # models and DynamicVRAM arenas without evicting models on other GPUs.
    model_management.free_memory(1e30, device)
    model_management.soft_empty_cache()
    after = model_management.get_free_memory(device)
    return before, after


def h3_evict_dit_before_text_encoder(si, model=None):
    # KursatAs 2026-08-23: Evict the previous DiT before loading the large text
    # encoder; the DiT is reloaded for every shot anyway.
    if si <= 0:
        return
    try:
        import comfy.model_management as model_management
        device = _h3_model_device(model, model_management)
        before, after = _h3_reclaim_device(model_management, device)
        print("[Multishot-Advance] DiT evicted before the text encoder; %.1f -> %.1f "
              "GB free on %s" % (before / 2**30, after / 2**30, device),
              flush=True)
    except Exception as err:
        print("[Multishot-Advance] could not evict before the encoder (%s) - if the "
              "encoder streams from disk this is why" % err, flush=True)


def h3_prepare_sampling_memory(si, clip, model, video_vae, audio_vae,
                               model_management):
    # KursatAs 2026-08-23: Sweep only the DiT GPU when the text encoder is
    # remote, preserving the encoder while clearing first-shot leftovers.
    te_dev = getattr(clip.patcher, "load_device", None)
    dit_dev = _h3_model_device(model, model_management)
    if (te_dev is not None and dit_dev is not None
            and str(te_dev) != str(dit_dev)):
        if si == 0:
            print(f"[Multishot-Advance] TE on {te_dev}, DiT on {dit_dev} - separate "
                  f"devices, TE stays resident.", flush=True)
            try:
                before, after = _h3_reclaim_device(model_management, dit_dev)
                reclaimed = after - before
                if reclaimed > 512 * 1024**2:
                    print("[Multishot-Advance] cleared %.1f GB of leftovers "
                          "from the DiT device before its first load; the "
                          "remote TE was not touched."
                          % (reclaimed / 2**30), flush=True)
            except Exception as err:
                print("[Multishot-Advance] could not clear first-shot DiT "
                      "leftovers (%s)" % err, flush=True)
        return

    try:
        clip.patcher.model.to(model_management.text_encoder_offload_device())
    except Exception:
        pass

    # KursatAs 2026-08-23: VAEs are unnecessary between encode and decode;
    # releasing them prevents small DiT offloads from causing PCIe stalls.
    vaes_freed = 0
    for vae in (video_vae, audio_vae):
        if getattr(vae, "patcher", None) is not None:
            vaes_freed += 1

    try:
        device = dit_dev
        # KursatAs 2026-08-23: Use ComfyUI model management so DynamicVRAM
        # arenas are released; module.to(cpu) can leave their pages resident.
        try:
            _h3_reclaim_device(model_management, device)
        except Exception as unload_err:
            print("[Multishot-Advance] device-scoped model eviction failed (%s) - "
                  "falling back to module moves" % unload_err, flush=True)
            try:
                clip.patcher.model.to(
                    model_management.text_encoder_offload_device())
            except Exception:
                pass
            for vae in (video_vae, audio_vae):
                try:
                    vae.patcher.model.to(
                        model_management.vae_offload_device())
                except Exception:
                    pass
            try:
                model_management.soft_empty_cache()
            except Exception:
                pass

        # KursatAs 2026-08-23: Report significant post-eviction residents for
        # actionable VRAM diagnostics.
        try:
            import torch
            free_bytes, total_bytes = torch.cuda.mem_get_info(device)
            if (total_bytes - free_bytes) > total_bytes * 0.25:
                print("[Multishot-Advance] post-evict residents: driver %.1f GB held "
                      "| torch alloc %.1f reserved %.1f"
                      % ((total_bytes - free_bytes) / 2**30,
                         torch.cuda.memory_allocated(device) / 2**30,
                         torch.cuda.memory_reserved(device) / 2**30),
                      flush=True)
                for loaded_model in list(
                        getattr(model_management, "current_loaded_models",
                                [])):
                    try:
                        if getattr(loaded_model, "device", device) != device:
                            continue
                        size = loaded_model.model.loaded_size()
                        if size > 256 * 1024**2:
                            print("[Multishot-Advance] resident: %s  %.2f GB"
                                  % (loaded_model.model.model.__class__.__name__,
                                     size / 2**30), flush=True)
                    except Exception:
                        pass
        except Exception:
            pass

        print("[Multishot-Advance] TE%s evicted; %.1f GB free for the DiT"
              % (" + %d VAE(s)" % vaes_freed if vaes_freed else "",
                 model_management.get_free_memory(device) / (1024 ** 3)),
              flush=True)
    except Exception:
        pass
