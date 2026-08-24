# -*- coding: utf-8 -*-
"""Read-only video preview for Multishot Advance project cache-v2."""

import hashlib as _hashlib
import os as _os
import subprocess as _subprocess
import tempfile as _tempfile
import wave as _wave
from bisect import bisect_right as _bisect_right

try:
    from .h3_audio import _xfade_audio
    from .h3_cache import (
        h3_cache_v2_inventory,
        h3_cache_v2_open_preview_artifact,
        h3_cache_v2_prefix_key,
        h3_cache_v2_verify_preview_artifact,
    )
    from .h3_project import h3_advance_project_active
    from .h3_video_save_player import (
        _encode_video,
        _entry_for_path,
        _resolve_ffmpeg,
        _selected_codec,
    )
except Exception:
    from h3_audio import _xfade_audio
    from h3_cache import (
        h3_cache_v2_inventory,
        h3_cache_v2_open_preview_artifact,
        h3_cache_v2_prefix_key,
        h3_cache_v2_verify_preview_artifact,
    )
    from h3_project import h3_advance_project_active
    from h3_video_save_player import (
        _encode_video,
        _entry_for_path,
        _resolve_ffmpeg,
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
        "memory: bounded streaming; one artifact is mapped and one frame is "
        "materialized at a time",
        "state: read-only; project cache was not modified",
        "note: this is the post-trim cached timeline; final scene-wide "
        "normalization may differ.",
    ])


class _H3CacheAudioWriter:
    def __init__(self, directory, crossfade_ms=40):
        self.directory = directory
        self.crossfade_ms = int(crossfade_ms)
        self.sample_rate = 0
        self.channels = 0
        self.path = None
        self.handle = None
        self.pending = None
        self.processed = set()

    @property
    def has_audio(self):
        return self.handle is not None

    def _normalize(self, waveform):
        import torch

        if not torch.is_tensor(waveform) or waveform.numel() <= 0:
            raise ValueError("cache preview audio tensor is empty")
        value = waveform.detach().to(device="cpu", dtype=torch.float32)
        if value.ndim == 3:
            value = value[0]
        elif value.ndim == 1:
            value = value.unsqueeze(0)
        if value.ndim != 2 or int(value.shape[-1]) <= 0:
            raise ValueError("cache preview audio tensor has an invalid shape")
        return value

    def _open(self, waveform, sample_rate):
        descriptor, path = _tempfile.mkstemp(
            prefix=".h3_cache_preview_audio_", suffix=".wav",
            dir=self.directory)
        _os.close(descriptor)
        self.path = path
        self.sample_rate = int(sample_rate)
        self.channels = int(waveform.shape[0])
        self.handle = _wave.open(path, "wb")
        self.handle.setnchannels(self.channels)
        self.handle.setsampwidth(2)
        self.handle.setframerate(self.sample_rate)

    def _write(self, waveform):
        if waveform is None or int(waveform.shape[-1]) <= 0:
            return
        import torch

        payload = (waveform.clamp(-1, 1).transpose(0, 1)
                   .mul(32767.0).round().to(torch.int16)
                   .contiguous().numpy().tobytes())
        self.handle.writeframesraw(payload)

    def push(self, shot_index, waveform, sample_rate):
        shot_index = int(shot_index)
        if shot_index in self.processed:
            return
        if waveform is None:
            self.processed.add(shot_index)
            return
        value = self._normalize(waveform)
        sample_rate = int(sample_rate or 0)
        if sample_rate <= 0:
            raise ValueError("cache preview audio has no sample rate")
        if self.handle is None:
            self._open(value, sample_rate)
        elif sample_rate != self.sample_rate or int(value.shape[0]) != self.channels:
            raise ValueError("cache preview audio formats disagree")

        if self.pending is None:
            merged = value
        else:
            merged = _xfade_audio(
                [self.pending, value], self.sample_rate,
                ms=self.crossfade_ms)
        keep = max(1, int(
            self.sample_rate * self.crossfade_ms / 1000.0))
        if int(merged.shape[-1]) > keep:
            self._write(merged[..., :-keep])
            self.pending = merged[..., -keep:].clone()
        else:
            self.pending = merged.clone()
        self.processed.add(shot_index)

    def finish(self):
        if self.handle is None:
            return None
        try:
            self._write(self.pending)
            self.pending = None
        finally:
            self.handle.close()
            self.handle = None
        return self.path

    def abort(self):
        try:
            if self.handle is not None:
                self.handle.close()
        except Exception:
            pass
        self.handle = None
        self.pending = None
        if self.path:
            try:
                _os.remove(self.path)
            except OSError:
                pass
        self.path = None


class _H3CacheFrameSequence:
    _h3_frame_sequence = True
    ndim = 4

    def __init__(self, cache_dir, artifacts, quality, audio_writer=None):
        if not artifacts:
            raise ValueError("cache preview has no frame parts")
        self.cache_dir = cache_dir
        self.artifacts = [dict(item) for item in artifacts]
        self.audio_writer = audio_writer
        self.current_part = -1
        self.current_reader = None
        self.ends = []
        total = 0
        for artifact in self.artifacts:
            count = int(artifact.get("frame_count") or 0)
            if count <= 0:
                raise ValueError("cache preview artifact has no frame count")
            total += count
            self.ends.append(total)

        try:
            first = self._load_part(0)
            shape = first.shape
            self.source_shape = shape[1:]

            source_h, source_w, channels = shape[1:]
            self.out_h = source_h
            self.out_w = source_w
            if str(quality) == "quick" and max(source_h, source_w) > 720:
                scale = 720.0 / float(max(source_h, source_w))
                self.out_h = max(2, int(round(source_h * scale / 2.0)) * 2)
                self.out_w = max(2, int(round(source_w * scale / 2.0)) * 2)
            self.shape = (total, self.out_h, self.out_w, channels)
        except Exception:
            self.release()
            raise

    def _load_part(self, part_index):
        self.release()
        artifact = self.artifacts[int(part_index)]
        reader = h3_cache_v2_open_preview_artifact(
            self.cache_dir, artifact)
        part_shape = reader.shape
        if hasattr(self, "source_shape") and part_shape[1:] != self.source_shape:
            reader.close()
            raise ValueError("cache preview frame parts have different grids")
        if self.audio_writer is not None:
            try:
                self.audio_writer.push(
                    artifact.get("shot_index"), reader.audio(),
                    reader.sample_rate)
            except Exception:
                reader.close()
                raise
        self.current_part = int(part_index)
        self.current_reader = reader
        return reader

    def release(self):
        if self.current_reader is not None:
            self.current_reader.close()
        self.current_reader = None
        self.current_part = -1

    def __getitem__(self, index):
        index = int(index)
        if index < 0:
            index += self.shape[0]
        if index < 0 or index >= self.shape[0]:
            raise IndexError(index)
        part_index = _bisect_right(self.ends, index)
        start = 0 if part_index == 0 else self.ends[part_index - 1]
        if self.current_part != part_index or self.current_reader is None:
            self._load_part(part_index)
        frame = self.current_reader.frame(index - start)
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
                         "multishot_advance_project_cache_preview")
    _os.makedirs(root, exist_ok=True)
    selected = int(info.get("selected_prefix") or 0)
    selected_artifacts = info.get("selected_artifacts") or []
    artifact_identity = ",".join(
        "%s:%s" % (item.get("shot_index") or 0, item.get("sha256") or "")
        for item in selected_artifacts)
    identity = "%s|%s|%s|%s" % (
        project.get("slug") or project.get("name") or "project",
        selected,
        info.get("view_mode") or "complete_prefix",
        artifact_identity,
    )
    digest = _hashlib.sha256(identity.encode("utf-8", "replace")).hexdigest()[:16]
    slug = str(project.get("slug") or "project")[:64]
    return _os.path.join(
        root, "%s_prefix_%03d_%s_%s.mp4"
        % (slug, selected, str(quality), digest))


def _h3_cache_preview_plan(inventory, selected_prefix, view_mode):
    mode = str(view_mode or "complete_prefix")
    if mode not in ("complete_prefix", "last_clip_only"):
        raise ValueError("cache preview view mode is invalid")
    indices = ([int(selected_prefix)] if mode == "last_clip_only"
               else list(range(1, int(selected_prefix) + 1)))
    by_index = {
        int(item.get("shot_index") or 0): dict(item)
        for item in inventory.get("artifacts") or []
        if isinstance(item, dict)
    }
    artifacts = []
    for shot_index in indices:
        artifact = by_index.get(shot_index)
        if artifact is None:
            raise ValueError("cache-v2 shot %d is unavailable" % shot_index)
        if int(artifact.get("frame_count") or 0) <= 0:
            raise ValueError(
                "cache-v2 shot %d has no preview frames" % shot_index)
        if int(artifact.get("audio_samples") or 0) > 0 and \
                int(artifact.get("sample_rate") or 0) <= 0:
            raise ValueError(
                "cache-v2 shot %d has audio without a sample rate"
                % shot_index)
        artifacts.append(artifact)
    info = {
        **inventory,
        "selected_prefix": int(selected_prefix),
        "view_mode": mode,
        "selected_indices": indices,
        "selected_artifacts": artifacts,
    }
    return artifacts, info


def _h3_cache_preview_temp(directory, suffix):
    descriptor, path = _tempfile.mkstemp(
        prefix=".h3_cache_preview_", suffix=suffix, dir=directory)
    _os.close(descriptor)
    return path


def _h3_cache_preview_publish(video_path, audio_path, target):
    if not audio_path:
        _os.replace(video_path, target)
        return
    ffmpeg = _resolve_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found for cache preview audio mux")
    mux_path = _h3_cache_preview_temp(
        _os.path.dirname(target), ".mux.mp4")
    try:
        result = _subprocess.run([
            ffmpeg, "-y", "-v", "error",
            "-i", video_path, "-i", audio_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", mux_path,
        ], capture_output=True)
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace")[-4000:].strip()
            raise RuntimeError(
                "cache preview audio mux failed%s"
                % ((": " + detail) if detail else ""))
        _os.replace(mux_path, target)
    finally:
        try:
            if _os.path.exists(mux_path):
                _os.remove(mux_path)
        except OSError:
            pass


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
            artifacts, info = _h3_cache_preview_plan(
                inventory, selected_prefix, view_mode)
            info["compatible_prefix"] = compatible_prefix

            frame_count = sum(
                int(item.get("frame_count") or 0) for item in artifacts)
            fps = 24.0
            duration = frame_count / fps
            target = _h3_cache_preview_target(project, info, preview_quality)
            meta = None
            if not _os.path.isfile(target):
                directory = _os.path.dirname(target)
                video_path = _h3_cache_preview_temp(directory, ".video.mp4")
                audio_writer = _H3CacheAudioWriter(directory)
                frames = None
                try:
                    # KursatAs 2026-08-24: The indexed source swaps one verified
                    # shot at a time; audio is drained into a rolling WAV tail.
                    frames = _H3CacheFrameSequence(
                        cache_dir, artifacts, preview_quality, audio_writer)
                    meta = _encode_video(
                        frames, None, video_path, fps, "MP4",
                        _selected_codec("MP4", "H.264"),
                        24 if preview_quality == "quick" else 18,
                        "veryfast" if preview_quality == "quick" else "medium",
                        "8-bit", "no_audio", "AAC", "160k",
                        False, False, None, None, "pad_to_even", False)
                    frames.release()
                    audio_path = audio_writer.finish()
                    _h3_cache_preview_publish(video_path, audio_path, target)
                    meta["has_audio"] = bool(audio_path)
                finally:
                    if frames is not None:
                        frames.release()
                    audio_writer.abort()
                    try:
                        if _os.path.exists(video_path):
                            _os.remove(video_path)
                    except OSError:
                        pass
            else:
                # KursatAs 2026-08-24: A derived preview is reusable only while
                # every source artifact still passes its size and SHA-256 check.
                for artifact in artifacts:
                    h3_cache_v2_verify_preview_artifact(cache_dir, artifact)
                meta = {
                    "frames": frame_count,
                    "duration": duration,
                    "has_audio": any(
                        int(item.get("audio_samples") or 0) > 0
                        for item in artifacts),
                    "codec": "h264",
                }
            if meta is None:
                raise RuntimeError("cache preview encoder returned no metadata")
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
                project, info, frame_count, duration,
                bool(meta.get("has_audio")),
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
