# -*- coding: utf-8 -*-
"""Read-only video preview for Multishot Advance project cache-v2."""

import hashlib as _hashlib
import os as _os
from bisect import bisect_right as _bisect_right

try:
    from .h3_audio import _xfade_audio
    from .h3_cache import (
        h3_cache_v2_inventory,
        h3_cache_v2_prefix_key,
        h3_cache_v2_preview_parts,
    )
    from .h3_project import h3_advance_project_active
    from .h3_video_save_player import (
        _encode_video,
        _entry_for_path,
        _selected_codec,
    )
except Exception:
    from h3_audio import _xfade_audio
    from h3_cache import (
        h3_cache_v2_inventory,
        h3_cache_v2_prefix_key,
        h3_cache_v2_preview_parts,
    )
    from h3_project import h3_advance_project_active
    from h3_video_save_player import (
        _encode_video,
        _entry_for_path,
        _selected_codec,
    )


def _h3_cache_preview_report(project, info, frame_count, duration, has_audio,
                             quality):
    selected = int(info.get("selected_prefix") or 0)
    latest = int(info.get("latest_prefix") or 0)
    compatible = int(info.get("compatible_prefix") or selected)
    total = int(project.get("effective_shot_count") or latest)
    view_mode = str(info.get("view_mode") or "complete_prefix")
    size_gb = float(info.get("total_bytes") or 0) / (1024.0 ** 3)
    return "\n".join([
        "Multishot Advance Project Cache Preview",
        "project: %s" % (project.get("name") or project.get("slug") or ""),
        "cache: cache-v2 / schema %s"
        % info.get("state_schema_version", "?"),
        "compatible cached clips: %d/%d" % (compatible, total),
        "stored contiguous artifacts: %d" % latest,
        "selected prefix: %d" % selected,
        "view: %s" % view_mode,
        "preview quality: %s" % quality,
        "frames: %d" % int(frame_count),
        "duration: %.3f seconds" % float(duration),
        "audio: %s" % ("available" if has_audio else "not available"),
        "contiguous cache size: %.3f GB" % size_gb,
        "state: read-only; project cache was not modified",
        "note: this is the post-trim cached timeline; final scene-wide "
        "normalization may differ.",
    ])


class _H3CacheFrameSequence:
    _h3_frame_sequence = True
    ndim = 4

    def __init__(self, parts, quality):
        if not parts:
            raise ValueError("cache preview has no frame parts")
        shape = tuple(int(value) for value in parts[0].shape)
        if len(shape) != 4:
            raise ValueError("cache preview frames must be NHWC tensors")
        self.parts = list(parts)
        self.ends = []
        total = 0
        for part in self.parts:
            part_shape = tuple(int(value) for value in part.shape)
            if len(part_shape) != 4 or part_shape[1:] != shape[1:]:
                raise ValueError("cache preview frame parts have different grids")
            total += part_shape[0]
            self.ends.append(total)

        source_h, source_w, channels = shape[1:]
        self.out_h = source_h
        self.out_w = source_w
        if str(quality) == "quick" and max(source_h, source_w) > 720:
            scale = 720.0 / float(max(source_h, source_w))
            self.out_h = max(2, int(round(source_h * scale / 2.0)) * 2)
            self.out_w = max(2, int(round(source_w * scale / 2.0)) * 2)
        self.shape = (total, self.out_h, self.out_w, channels)

    def __getitem__(self, index):
        index = int(index)
        if index < 0:
            index += self.shape[0]
        if index < 0 or index >= self.shape[0]:
            raise IndexError(index)
        part_index = _bisect_right(self.ends, index)
        start = 0 if part_index == 0 else self.ends[part_index - 1]
        frame = self.parts[part_index][index - start]
        if int(frame.shape[0]) == self.out_h and \
                int(frame.shape[1]) == self.out_w:
            return frame

        import torch.nn.functional as functional

        # KursatAs 2026-08-24: Scale one frame at a time on CPU so a long prefix
        # never creates a second float32 master-video allocation.
        return functional.interpolate(
            frame.movedim(-1, 0).unsqueeze(0).float(),
            size=(self.out_h, self.out_w), mode="bilinear",
            align_corners=False,
        ).squeeze(0).movedim(0, -1).clamp(0, 1)


def _h3_cache_preview_target(project, info, quality):
    import folder_paths

    root = _os.path.join(folder_paths.get_temp_directory(),
                         "h3_project_cache_preview")
    _os.makedirs(root, exist_ok=True)
    selected = int(info.get("selected_prefix") or 0)
    artifacts = info.get("artifacts") or []
    selected_artifact = next(
        (item for item in artifacts
         if int(item.get("shot_index") or 0) == selected), {})
    identity = "%s|%s|%s|%s" % (
        project.get("slug") or project.get("name") or "project",
        selected,
        info.get("view_mode") or "complete_prefix",
        selected_artifact.get("sha256") or "",
    )
    digest = _hashlib.sha256(identity.encode("utf-8", "replace")).hexdigest()[:16]
    slug = str(project.get("slug") or "project")[:64]
    return _os.path.join(
        root, "%s_prefix_%03d_%s_%s.mp4"
        % (slug, selected, str(quality), digest))


class MultishotAdvanceProjectCachePreview:
    """Inspect and play verified project cache without sampling or VAE decode."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "project": ("MULTISHOT_ADVANCE_PROJECT", {
                "tooltip": "Connect Multishot Advance Project. Cache Preview "
                           "never rewrites or invalidates the project."
            }),
            "prefix_index": ("INT", {
                "default": 0, "min": 0, "max": 100, "step": 1,
                "tooltip": "0 selects the latest prefix compatible with the "
                           "current project prompts and sampler identity."
            }),
            "view_mode": (["complete_prefix", "last_clip_only"], {
                "default": "complete_prefix",
                "tooltip": "Preview every cached clip through the selected "
                           "prefix, or only its final clip."
            }),
            "preview_quality": (["quick", "full"], {
                "default": "quick",
                "tooltip": "quick limits the temporary player copy to 720p; "
                           "full keeps cached resolution. Neither changes cache."
            }),
            "preview_height": ("INT", {
                "default": 320, "min": 160, "max": 900, "step": 10
            }),
        }}

    RETURN_TYPES = ("STRING", "INT", "FLOAT", "STRING")
    RETURN_NAMES = ("video_path", "frame_count", "duration", "report")
    FUNCTION = "preview"
    OUTPUT_NODE = True
    CATEGORY = "image/video"

    @classmethod
    def IS_CHANGED(cls, project, prefix_index=0, view_mode="complete_prefix",
                   preview_quality="quick", preview_height=320):
        cache_dir = str((project or {}).get("cache_dir") or "")
        manifest = _os.path.join(cache_dir, "cache_manifest.json")
        try:
            stat = _os.stat(manifest)
            stamp = "%s:%s" % (stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = "missing"
        project_stamp = "%s:%s:%s" % (
            (project or {}).get("sampler_base_key") or "",
            (project or {}).get("safe_prefix_shots") or 0,
            ",".join(str(value) for value in
                     ((project or {}).get("shot_hashes") or [])),
        )
        return "%s|%s|%s|%s|%s|%s" % (
            stamp, project_stamp, prefix_index, view_mode, preview_quality,
            preview_height)

    def preview(self, project, prefix_index=0, view_mode="complete_prefix",
                preview_quality="quick", preview_height=320):
        try:
            if not h3_advance_project_active(project):
                raise ValueError("a valid Multishot Advance Project is required")
            project_dir = _os.path.abspath(str(project.get("project_dir") or ""))
            cache_dir = _os.path.abspath(str(project.get("cache_dir") or ""))
            expected_cache_dir = _os.path.abspath(
                _os.path.join(project_dir, "cache"))
            if cache_dir != expected_cache_dir:
                raise ValueError("project cache folder is outside its project")
            inventory = h3_cache_v2_inventory(cache_dir)
            if not inventory.get("ok"):
                raise ValueError(inventory.get("error") or "cache-v2 unavailable")
            expected_base = str(project.get("sampler_base_key") or "")
            if expected_base and expected_base != str(
                    inventory.get("base_key") or ""):
                raise ValueError("project and cache-v2 sampler identities disagree")
            shots = list(project.get("shot_prompts") or [])
            compatible_prefix = 0
            for shot_index in range(1, int(inventory.get("latest_prefix") or 0) + 1):
                artifact = next(
                    (item for item in inventory.get("artifacts") or []
                     if int(item.get("shot_index") or 0) == int(shot_index)),
                    None)
                expected_prefix = h3_cache_v2_prefix_key(
                    inventory.get("base_key"), shots, shot_index)
                if artifact is None or str(artifact.get("prefix_key") or "") != \
                        expected_prefix:
                    break
                compatible_prefix = shot_index
            selected_prefix = int(prefix_index or 0)
            if selected_prefix <= 0:
                selected_prefix = compatible_prefix
            if selected_prefix <= 0 or selected_prefix > compatible_prefix:
                raise ValueError(
                    "requested prefix is not compatible with the current "
                    "project; latest compatible prefix is %d"
                    % compatible_prefix)
            frames_parts, audio_parts, sample_rate, info = \
                h3_cache_v2_preview_parts(
                    cache_dir, prefix_index=selected_prefix,
                    view_mode=view_mode)
            info["compatible_prefix"] = compatible_prefix

            frames = _H3CacheFrameSequence(frames_parts, preview_quality)
            frame_count = int(frames.shape[0])
            fps = 24.0
            duration = frame_count / fps
            audio = None
            if audio_parts and sample_rate > 0:
                waveform = _xfade_audio(list(audio_parts), sample_rate, ms=40)
                audio = {"waveform": waveform, "sample_rate": sample_rate}

            target = _h3_cache_preview_target(project, info, preview_quality)
            if not _os.path.isfile(target):
                meta = _encode_video(
                    frames, audio, target, fps, "MP4",
                    _selected_codec("MP4", "H.264"),
                    24 if preview_quality == "quick" else 18,
                    "veryfast" if preview_quality == "quick" else "medium",
                    "8-bit", "include_if_connected", "AAC", "160k",
                    False, False, None, None, "pad_to_even", False)
            else:
                meta = {
                    "frames": frame_count,
                    "duration": duration,
                    "has_audio": audio is not None,
                    "codec": "h264",
                }
            entry = _entry_for_path(
                target, output_type_hint="temp", mime="video/mp4",
                meta={
                    **meta,
                    "source": "project_cache_v2",
                    "fps": fps,
                    "frames": frame_count,
                    "duration": duration,
                    "preview_height": int(preview_height),
                    "autoplay": False,
                    "muted": True,
                    "volume": 0,
                    "preview_transcode": False,
                })
            report = _h3_cache_preview_report(
                project, info, frame_count, duration, audio is not None,
                preview_quality)
            print("[Multishot-Advance] project cache preview: %s"
                  % report.replace("\n", " | "), flush=True)
            return {
                "ui": {"h3_video_save_player": [entry]},
                "result": (target, frame_count, duration, report),
            }
        except Exception as exc:
            report = "Project Cache Preview unavailable: %s" % exc
            print("[Multishot-Advance] WARNING: %s" % report, flush=True)
            return {
                "ui": {"h3_video_save_player": [{
                    "error": report,
                    "preview_height": int(preview_height),
                }]},
                "result": ("", 0, 0.0, report),
            }


NODE_CLASS_MAPPINGS = {
    "MultishotAdvanceProjectCachePreview":
        MultishotAdvanceProjectCachePreview,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceProjectCachePreview":
        "Multishot Advance Project Cache Preview",
}
