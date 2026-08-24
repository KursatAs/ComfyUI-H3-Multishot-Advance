# -*- coding: utf-8 -*-
"""Stable video save/player output node for H3 Multishot Advance."""

from __future__ import annotations

from collections import OrderedDict
import asyncio
import json
import math
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave

try:
    from .h3_notify import h3_warning as _h3_warning
except Exception:
    try:
        from h3_notify import h3_warning as _h3_warning
    except Exception:
        def _h3_warning(*_args, **_kwargs):
            return False

try:
    from .h3_routes import (
        h3_register_route_group as _h3_register_route_group,
        h3_route_warning_once as _h3_route_warning_once,
    )
except ImportError:
    from h3_routes import (
        h3_register_route_group as _h3_register_route_group,
        h3_route_warning_once as _h3_route_warning_once,
    )

# KursatAs 2026-08-24: Browser access to external videos stays process-local,
# idle-bounded and LRU-capped; user-selected folders remain unrestricted.
_VIDEO_TOKENS = OrderedDict()
_VIDEO_TOKEN_TTL_SECONDS = 24 * 60 * 60
_VIDEO_TOKEN_LIMIT = 512
_VIDEO_TOKEN_LOCK = threading.RLock()

# KursatAs 2026-08-24: Local video paths remain unrestricted; validation is
# based only on a supported extension, matching container and real video stream.
_VIDEO_EXTENSION_FORMATS = {
    ".mp4": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
    ".m4v": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
    ".mov": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
    ".3gp": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
    ".3g2": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
    ".webm": {"matroska", "webm"},
    ".mkv": {"matroska", "webm"},
    ".avi": {"avi"},
    ".mpg": {"mpeg", "mpegvideo"},
    ".mpeg": {"mpeg", "mpegvideo"},
    ".m2v": {"mpeg", "mpegvideo"},
    ".vob": {"mpeg"},
    ".ts": {"mpegts"},
    ".mts": {"mpegts"},
    ".m2ts": {"mpegts"},
    ".wmv": {"asf"},
    ".asf": {"asf"},
    ".flv": {"flv"},
    ".f4v": {"flv", "mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
    ".ogv": {"ogg"},
    ".mxf": {"mxf"},
    ".dv": {"dv"},
}
_VIDEO_EXTENSION_MIME = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".3gp": "video/3gpp", ".3g2": "video/3gpp2", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
    ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".m2v": "video/mpeg",
    ".vob": "video/mpeg", ".ts": "video/mp2t", ".mts": "video/mp2t",
    ".m2ts": "video/mp2t", ".wmv": "video/x-ms-wmv",
    ".asf": "video/x-ms-asf", ".flv": "video/x-flv",
    ".f4v": "video/mp4", ".ogv": "video/ogg", ".mxf": "application/mxf",
    ".dv": "video/dv",
}
_VIDEO_PROBE_CACHE = OrderedDict()
_VIDEO_PROBE_CACHE_LIMIT = 128
_VIDEO_PROBE_LOCK = threading.RLock()

_CONTAINERS = ["MP4", "MOV", "WebM", "MKV"]
_VIDEO_CODECS = [
    "Auto", "H.264", "H.265 (HEVC)", "AV1", "VP9",
    "ProRes 422", "ProRes 422 HQ",
]
_AUDIO_MODES = ["include_if_connected", "no_audio"]
_AUDIO_CODECS = ["Auto", "AAC", "Opus", "MP3"]
_AUDIO_BITRATES = ["64k", "96k", "128k", "160k", "192k", "256k", "320k"]
_DIMENSION_POLICIES = ["pad_to_even", "crop_to_even", "error"]
_SOURCE_MODES = ["auto", "encode_images", "use_video_path"]
_PRESETS = ["ultrafast", "veryfast", "faster", "fast", "medium", "slow"]
_ENCODE_LOAD_MODES = ["normal", "gentle"]

_EXT = {"MP4": "mp4", "MOV": "mov", "WebM": "webm", "MKV": "mkv"}
_MIME = {
    "MP4": "video/mp4",
    "MOV": "video/quicktime",
    "WebM": "video/webm",
    "MKV": "video/x-matroska",
}

_ENCODERS = {
    "H.264": ("h264_nvenc", "h264_qsv", "h264_amf", "libx264"),
    "H.265 (HEVC)": ("hevc_nvenc", "hevc_qsv", "hevc_amf", "libx265"),
    "AV1": ("av1_nvenc", "libsvtav1", "libaom-av1"),
    "VP9": ("libvpx-vp9",),
    "ProRes 422": ("prores_ks",),
    "ProRes 422 HQ": ("prores_ks",),
}
_PRORES_PROFILES = {"ProRes 422": "2", "ProRes 422 HQ": "3"}

_AUDIO_ENCODER = {"AAC": "aac", "Opus": "libopus", "MP3": "libmp3lame"}


def _resolve_ffmpeg():
    # KursatAs 2026-08-20: prefer imageio-ffmpeg because portable
    # ComfyUI installs often have no system ffmpeg on PATH.
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


def _resolve_ffprobe():
    ffmpeg = _resolve_ffmpeg()
    if ffmpeg:
        suffix = ".exe" if os.name == "nt" else ""
        sibling = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + suffix)
        if os.path.isfile(sibling):
            return sibling
    return shutil.which("ffprobe")


def _video_fraction(value):
    raw = str(value or "").strip()
    try:
        if "/" in raw:
            numerator, denominator = raw.split("/", 1)
            denominator = float(denominator)
            return float(numerator) / denominator if denominator else 0.0
        return float(raw)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _video_probe_store(stamp, result):
    cached = dict(result)
    cached["_stamp"] = stamp
    with _VIDEO_PROBE_LOCK:
        stale = [key for key in _VIDEO_PROBE_CACHE if key[0] == stamp[0]
                 and key != stamp]
        for key in stale:
            _VIDEO_PROBE_CACHE.pop(key, None)
        _VIDEO_PROBE_CACHE[stamp] = cached
        _VIDEO_PROBE_CACHE.move_to_end(stamp)
        while len(_VIDEO_PROBE_CACHE) > _VIDEO_PROBE_CACHE_LIMIT:
            _VIDEO_PROBE_CACHE.popitem(last=False)
    return dict(cached)


def _video_probe_with_ffmpeg(ffmpeg, path):
    try:
        result = subprocess.run([
            ffmpeg, "-hide_banner", "-v", "error", "-i", path,
            "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "video format validation timed out"}
    except Exception as exc:
        return {"ok": False, "error": "video format validation failed: %s" % exc}
    if result.returncode != 0:
        return {
            "ok": False,
            "error": "FFmpeg could not decode a real video stream",
        }
    return {"ok": True}


def _probe_video_path(path):
    raw_path = str(path or "").strip().strip('"')
    # KursatAs 2026-08-24: realpath("") resolves to the working directory;
    # preserve an empty widget as empty so auto mode does not warn needlessly.
    real = os.path.realpath(raw_path) if raw_path else ""
    if not real or not os.path.isfile(real):
        return {"ok": False, "error": "video file was not found", "path": real}
    try:
        stat = os.stat(real)
    except OSError as exc:
        return {"ok": False, "error": "video file is unreadable: %s" % exc,
                "path": real}
    stamp = (real, int(stat.st_size), int(stat.st_mtime_ns))
    with _VIDEO_PROBE_LOCK:
        cached = _VIDEO_PROBE_CACHE.get(stamp)
        if cached is not None:
            _VIDEO_PROBE_CACHE.move_to_end(stamp)
            return dict(cached)

    extension = os.path.splitext(real)[1].lower()
    base = {
        "path": real,
        "extension": extension,
        "mime": _VIDEO_EXTENSION_MIME.get(extension, "video/mp4"),
        "size": int(stat.st_size),
    }
    if extension not in _VIDEO_EXTENSION_FORMATS:
        return _video_probe_store(stamp, {
            **base, "ok": False,
            "error": "unsupported video extension '%s'" % (extension or "(none)"),
        })
    if stat.st_size <= 0:
        return _video_probe_store(stamp, {
            **base, "ok": False, "error": "video file is empty",
        })

    ffprobe = _resolve_ffprobe()
    if not ffprobe:
        ffmpeg = _resolve_ffmpeg()
        if not ffmpeg:
            return _video_probe_store(stamp, {
                **base, "ok": False,
                "error": "FFprobe/FFmpeg is unavailable for video validation",
            })
        fallback = _video_probe_with_ffmpeg(ffmpeg, real)
        return _video_probe_store(stamp, {**base, **fallback})

    try:
        result = subprocess.run([
            ffprobe, "-v", "error", "-print_format", "json",
            "-show_entries",
            "format=format_name,duration:"
            "stream=codec_type,codec_name,width,height,avg_frame_rate,"
            "r_frame_rate,duration,nb_frames:"
            "stream_disposition=attached_pic",
            real,
        ], capture_output=True, text=True, encoding="utf-8",
           errors="replace", timeout=20)
    except subprocess.TimeoutExpired:
        return _video_probe_store(stamp, {
            **base, "ok": False, "error": "video format validation timed out",
        })
    except Exception as exc:
        return _video_probe_store(stamp, {
            **base, "ok": False,
            "error": "video format validation failed: %s" % exc,
        })
    if result.returncode != 0:
        return _video_probe_store(stamp, {
            **base, "ok": False,
            "error": "FFprobe rejected the file as an unreadable video",
        })
    try:
        payload = json.loads(result.stdout or "{}")
    except (TypeError, ValueError):
        return _video_probe_store(stamp, {
            **base, "ok": False,
            "error": "FFprobe returned invalid video metadata",
        })
    format_names = {
        item.strip().lower()
        for item in str((payload.get("format") or {}).get(
            "format_name") or "").split(",") if item.strip()
    }
    if not format_names.intersection(_VIDEO_EXTENSION_FORMATS[extension]):
        return _video_probe_store(stamp, {
            **base, "ok": False,
            "error": "video container does not match the '%s' extension"
                     % extension,
        })
    streams = [item for item in payload.get("streams") or []
               if isinstance(item, dict)]
    video = next((item for item in streams
                  if item.get("codec_type") == "video" and not int(
                      (item.get("disposition") or {}).get("attached_pic") or 0)),
                 None)
    if video is None:
        return _video_probe_store(stamp, {
            **base, "ok": False, "error": "file contains no video stream",
        })
    fps = _video_fraction(video.get("avg_frame_rate") or
                          video.get("r_frame_rate"))
    duration = _video_fraction(video.get("duration")) or _video_fraction(
        (payload.get("format") or {}).get("duration"))
    try:
        frame_count = int(video.get("nb_frames") or 0)
    except (TypeError, ValueError):
        frame_count = 0
    if frame_count <= 0 and fps > 0 and duration > 0:
        frame_count = max(1, int(round(fps * duration)))
    return _video_probe_store(stamp, {
        **base,
        "ok": True,
        "format": ",".join(sorted(format_names)),
        "codec": str(video.get("codec_name") or ""),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": float(fps),
        "frames": int(frame_count),
        "duration": float(duration),
        "has_audio": any(item.get("codec_type") == "audio" for item in streams),
    })


def _prune_video_tokens_locked(now):
    expired = []
    for token, record in _VIDEO_TOKENS.items():
        last_access = record.get("last_access", 0.0) \
            if isinstance(record, dict) else 0.0
        if now - float(last_access or 0.0) >= _VIDEO_TOKEN_TTL_SECONDS:
            expired.append(token)
    for token in expired:
        _VIDEO_TOKENS.pop(token, None)
    while len(_VIDEO_TOKENS) > _VIDEO_TOKEN_LIMIT:
        _VIDEO_TOKENS.popitem(last=False)


def _register_video_path(path, media_info=None):
    real = os.path.realpath(str(path or ""))
    info = dict(media_info or _probe_video_path(real))
    if not info.get("ok"):
        raise ValueError(info.get("error") or "video format validation failed")
    stamp = info.get("_stamp")
    now = time.monotonic()
    with _VIDEO_TOKEN_LOCK:
        _prune_video_tokens_locked(now)
        for token, record in list(_VIDEO_TOKENS.items()):
            if not isinstance(record, dict) or record.get("path") != real:
                continue
            if record.get("stamp") == stamp:
                record["last_access"] = now
                _VIDEO_TOKENS.move_to_end(token)
                return token
            _VIDEO_TOKENS.pop(token, None)

        token = uuid.uuid4().hex
        _VIDEO_TOKENS[token] = {
            "path": real,
            "stamp": stamp,
            "last_access": now,
        }
        _prune_video_tokens_locked(now)
        return token


def _guess_mime(path, fallback="video/mp4"):
    extension = os.path.splitext(str(path or ""))[1].lower()
    guessed = _VIDEO_EXTENSION_MIME.get(extension) or \
        mimetypes.guess_type(str(path or ""))[0]
    return guessed or fallback


def _token_path(token):
    key = str(token or "")
    now = time.monotonic()
    with _VIDEO_TOKEN_LOCK:
        _prune_video_tokens_locked(now)
        record = _VIDEO_TOKENS.get(key)
        if not isinstance(record, dict):
            _VIDEO_TOKENS.pop(key, None)
            return None
        record["last_access"] = now
        _VIDEO_TOKENS.move_to_end(key)
        record = dict(record)
    path = str(record.get("path") or "")
    if not path:
        with _VIDEO_TOKEN_LOCK:
            _VIDEO_TOKENS.pop(key, None)
        return None
    real = os.path.realpath(path)
    info = _probe_video_path(real)
    expected_stamp = record.get("stamp")
    if not info.get("ok") or (expected_stamp and
                              expected_stamp != info.get("_stamp")):
        with _VIDEO_TOKEN_LOCK:
            _VIDEO_TOKENS.pop(key, None)
        return None
    return real


# KursatAs 2026-08-23: persisted players may outlive process-local tokens, so
# re-resolve only files that remain inside ComfyUI's known media roots.
def _rooted_video_path(filename, subfolder, output_type):
    """Resolve a ComfyUI-rooted video without accepting arbitrary paths."""
    import folder_paths

    roots = {
        "output": folder_paths.get_output_directory,
        "temp": folder_paths.get_temp_directory,
    }
    get_input = getattr(folder_paths, "get_input_directory", None)
    if callable(get_input):
        roots["input"] = get_input
    root_getter = roots.get(str(output_type or ""))
    safe_filename = os.path.basename(str(filename or ""))
    if root_getter is None or not safe_filename:
        return None

    raw_subfolder = str(subfolder or "").replace("\\", "/")
    parts = [part for part in raw_subfolder.split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        return None
    root = os.path.realpath(root_getter())
    candidate = os.path.realpath(os.path.join(root, *parts, safe_filename))
    try:
        if os.path.commonpath([root, candidate]) != root:
            return None
    except (ValueError, OSError):
        return None
    return candidate if os.path.isfile(candidate) else None


def _frame_source(payload):
    path = _token_path(payload.get("token", ""))
    if path:
        return path
    candidate = _rooted_video_path(
        payload.get("filename", ""),
        payload.get("subfolder", ""),
        payload.get("type", ""),
    )
    if candidate and _probe_video_path(candidate).get("ok"):
        return candidate
    return None


try:
    from aiohttp import web

    # KursatAs 2026-08-20: /view cannot serve arbitrary external
    # master_path files. This route serves only registered token paths.
    async def _h3_video_file(request):
        path = _token_path(request.rel_url.query.get("token", ""))
        if not path:
            return web.Response(status=404, text="Video not found")
        headers = {"Cache-Control": "no-store"}
        return web.FileResponse(path=path, headers=headers)

    # KursatAs 2026-08-20: unsupported preview codecs are streamed as
    # fragmented H.264 MP4 for browser compatibility without creating sidecars.
    async def _h3_video_preview(request):
        # KursatAs 2026-08-24: A persisted ComfyUI-rooted entry may rebuild its
        # preview after restart; external files still require a fresh token.
        path = _frame_source(request.rel_url.query)
        ffmpeg = _resolve_ffmpeg()
        if not path:
            return web.Response(status=404, text="Video not found")
        if not ffmpeg:
            return web.Response(status=503, text="FFmpeg unavailable")

        proc = await asyncio.create_subprocess_exec(
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "24",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "frag_keyframe+empty_moov+default_base_moof",
            "-f",
            "mp4",
            "pipe:1",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        response = web.StreamResponse(
            headers={
                "Content-Type": "video/mp4",
                "Cache-Control": "no-store",
            }
        )
        await response.prepare(request)
        try:
            while True:
                chunk = await proc.stdout.read(256 * 1024)
                if not chunk:
                    break
                await response.write(chunk)
        except Exception:
            if proc.returncode is None:
                proc.kill()
        finally:
            await proc.wait()
        return response

    async def _h3_video_frame(request):
        # KursatAs 2026-08-23: export the exact paused source-video frame on
        # the server so browser preview scaling never reduces PNG resolution.
        try:
            payload = await request.json()
        except Exception:
            return web.json_response(
                {"ok": False, "error": "Invalid frame export request."},
                status=400,
            )
        if not isinstance(payload, dict):
            return web.json_response(
                {"ok": False, "error": "Invalid frame export request."},
                status=400,
            )

        path = _frame_source(payload)
        ffmpeg = _resolve_ffmpeg()
        if not path:
            return web.json_response(
                {"ok": False, "error": "The source video is no longer available."},
                status=404,
            )
        if not ffmpeg:
            return web.json_response(
                {"ok": False, "error": "FFmpeg is unavailable."},
                status=503,
            )

        try:
            timestamp = float(payload.get("timestamp", 0.0))
            frame_number = int(payload.get("frame_number", 1))
        except (TypeError, ValueError):
            timestamp = -1.0
            frame_number = 0
        if not math.isfinite(timestamp) or timestamp < 0.0 or frame_number < 1:
            return web.json_response(
                {"ok": False, "error": "Invalid frame time or frame number."},
                status=400,
            )

        stem = os.path.splitext(os.path.basename(path))[0]
        filename = "%s_frame_%06d.png" % (stem, frame_number)
        target = os.path.join(os.path.dirname(path), filename)
        temp_target = os.path.join(
            os.path.dirname(path),
            ".%s.%s.tmp.png" % (filename, uuid.uuid4().hex),
        )
        proc = await asyncio.create_subprocess_exec(
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            path,
            "-ss",
            "%.9f" % timestamp,
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-an",
            "-y",
            temp_target,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await proc.communicate()
        if proc.returncode != 0 or not os.path.isfile(temp_target):
            try:
                if os.path.exists(temp_target):
                    os.remove(temp_target)
            except OSError:
                pass
            detail = (stderr or b"").decode("utf-8", errors="replace").strip()
            return web.json_response(
                {
                    "ok": False,
                    "error": detail[-600:] or "FFmpeg could not export the frame.",
                },
                status=500,
            )
        try:
            os.replace(temp_target, target)
        except OSError as exc:
            try:
                os.remove(temp_target)
            except OSError:
                pass
            return web.json_response(
                {"ok": False, "error": "The frame could not be saved: %s" % exc},
                status=500,
            )
        return web.json_response(
            {"ok": True, "filename": filename, "path": target},
        )

    # KursatAs 2026-08-24: Keep player routes optional, but verify ownership
    # before ComfyUI binds them so a duplicate cannot break server startup.
    _h3_register_route_group("Video Save/Player", [
        ("GET", "/h3_multishot_advance/video_file", _h3_video_file),
        ("GET", "/h3_multishot_advance/video_preview", _h3_video_preview),
        ("POST", "/h3_multishot_advance/video_frame", _h3_video_frame),
    ])
except Exception as _h3_video_route_error:
    _h3_route_warning_once("Video Save/Player", _h3_video_route_error)


def _date_format(fmt):
    replacements = [
        ("yyyy", "%Y"),
        ("YYYY", "%Y"),
        ("yy", "%y"),
        ("YY", "%y"),
        ("MM", "%m"),
        ("dd", "%d"),
        ("DD", "%d"),
        ("HH", "%H"),
        ("hh", "%H"),
        ("mm", "%M"),
        ("ss", "%S"),
    ]
    out = str(fmt or "yyyyMMdd")
    for src, dst in replacements:
        out = out.replace(src, dst)
    return time.strftime(out)


def _safe_prefix(prefix):
    # KursatAs 2026-08-20: filename_prefix is user text; keep folders but
    # strip absolute paths, parent traversals and Windows-invalid characters.
    raw = str(prefix or "video/multishot_advance").replace("\\", "/")
    raw = re.sub(r"%date(?::([^%]+))?%", lambda m: _date_format(m.group(1)), raw)
    raw = raw.lstrip("/").replace(":", "_")
    parts = []
    for part in raw.split("/"):
        if not part or part == "." or part == "..":
            continue
        part = re.sub(r'[<>:"|?*\x00-\x1f]', "_", part).strip()
        if part:
            parts.append(part)
    return "/".join(parts) or "video/multishot_advance"


def _expand_known_tokens(prefix, width, height, fps, frames):
    duration = frames / float(fps) if fps else 0.0
    value = _safe_prefix(prefix)
    return (
        value.replace("%width%", str(int(width)))
        .replace("%height%", str(int(height)))
        .replace("%fps%", ("%g" % float(fps)))
        .replace("%frames%", str(int(frames)))
        .replace("%duration%", ("%.2f" % duration).rstrip("0").rstrip("."))
    )


def _selected_codec(container, codec):
    # KursatAs 2026-08-20: fail early on combinations that ffmpeg may
    # technically mux but browsers or common players handle badly.
    container = str(container or "MP4")
    codec = str(codec or "Auto")
    if codec == "Auto":
        if container == "MOV":
            return "ProRes 422 HQ"
        return "VP9" if container == "WebM" else "H.264"
    fallback = None
    if codec.startswith("ProRes") and container != "MOV":
        fallback = "VP9" if container == "WebM" else "H.264"
    elif container == "WebM" and codec not in {"VP9", "AV1"}:
        fallback = "VP9"
    elif container == "MP4" and codec == "VP9":
        fallback = "H.264"
    if fallback is not None:
        msg = (
            "%s + %s is not a browser-safe container/codec combination; "
            "%s was selected automatically for this run."
            % (container, codec, fallback)
        )
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, title="H3 video codec auto-correction",
                    tag="H3VideoSavePlayer:codec-fallback")
        codec = fallback
    return codec


def _selected_audio_encoder(container, audio_codec):
    codec = str(audio_codec or "Auto")
    if codec == "Auto":
        codec = "Opus" if container == "WebM" else "AAC"
    if container == "WebM" and codec not in {"Opus"}:
        codec = "Opus"
    return _AUDIO_ENCODER[codec]


def _pixel_format(codec, bit_depth):
    # KursatAs 2026-08-20: ProRes is a 10-bit 4:2:2 production format;
    # do not force it through yuv420p browser-delivery pixels.
    if str(codec or "").startswith("ProRes"):
        return "yuv422p10le"
    ten_bit = str(bit_depth or "8-bit") == "10-bit"
    if codec in {"H.265 (HEVC)", "AV1", "VP9"} and ten_bit:
        return "yuv420p10le"
    return "yuv420p"


def _encoder_args(encoder, codec, quality, preset, pix_fmt, container):
    # KursatAs 2026-08-20: one visible quality dial drives CPU/GPU
    # encoders through their closest CRF/CQ equivalent.
    q = max(0, min(51, int(quality)))
    preset = str(preset or "medium")
    args = ["-c:v", encoder]
    if codec.startswith("ProRes"):
        prores_q = max(1, min(31, int(round(1 + q / 51.0 * 30))))
        return [
            "-c:v", "prores_ks",
            "-profile:v", _PRORES_PROFILES[codec],
            "-qscale:v", str(prores_q),
            "-pix_fmt", pix_fmt,
        ]
    if encoder.endswith("_nvenc"):
        args += ["-preset", "p5", "-cq", str(q)]
    elif encoder.endswith("_qsv"):
        args += ["-global_quality", str(q)]
    elif encoder.endswith("_amf"):
        args += ["-quality", "quality", "-qp_i", str(q), "-qp_p", str(q)]
    elif encoder == "libsvtav1":
        args += ["-crf", str(q), "-preset", "6"]
    elif encoder == "libaom-av1":
        args += ["-crf", str(q), "-b:v", "0", "-cpu-used", "6"]
    elif encoder == "libvpx-vp9":
        args += ["-crf", str(q), "-b:v", "0", "-deadline", "good"]
    else:
        args += ["-preset", preset, "-crf", str(q)]
    args += ["-pix_fmt", pix_fmt]
    if container == "MP4" and codec == "H.265 (HEVC)":
        args += ["-tag:v", "hvc1"]
    return args


def _metadata_entries(prompt, extra_pnginfo):
    # KursatAs 2026-08-22: ComfyUI's video readers do not unpack a JSON object
    # stored in the generic comment tag. They read dedicated prompt/workflow
    # container tags, so serialize every metadata value under its own key.
    payload = {}
    if isinstance(extra_pnginfo, dict):
        for key, value in extra_pnginfo.items():
            payload[str(key)] = json.dumps(
                value, ensure_ascii=False, allow_nan=True, default=str
            )
    if prompt is not None:
        payload["prompt"] = json.dumps(
            prompt, ensure_ascii=False, allow_nan=True, default=str
        )
    return payload


def _escape_ffmetadata(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace("#", "\\#")
        .replace("=", "\\=")
        .replace("\n", "\\\n")
    )


def _write_metadata_file(entries):
    if not entries:
        return None
    # KursatAs 2026-08-20: ffmpeg's FFMETADATA input keeps quoting rules
    # explicit and avoids shell escaping problems with large workflow JSON.
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".ffmetadata", delete=False
    )
    try:
        handle.write(";FFMETADATA1\n")
        for key, value in entries.items():
            handle.write(
                _escape_ffmetadata(key)
                + "="
                + _escape_ffmetadata(value)
                + "\n"
            )
        return handle.name
    finally:
        handle.close()


def _audio_to_wav(audio):
    # KursatAs 2026-08-20: mux audio through a temporary PCM WAV using
    # stdlib wave; this avoids depending on torchaudio backend availability.
    if audio is None:
        return None
    if not isinstance(audio, dict):
        _h3_warning(
            "The optional AUDIO input is not a ComfyUI audio payload and was "
            "ignored; the video will be saved without audio.",
            title="H3 video audio fallback",
            tag="H3VideoSavePlayer:audio-fallback",
        )
        return None
    waveform = audio.get("waveform")
    try:
        sample_rate = int(audio.get("sample_rate") or 0)
    except (TypeError, ValueError):
        sample_rate = 0
    if waveform is None:
        return None
    if sample_rate <= 0:
        _h3_warning(
            "The optional AUDIO input has no valid sample rate and was "
            "ignored; the video will be saved without audio.",
            title="H3 video audio fallback",
            tag="H3VideoSavePlayer:audio-fallback",
        )
        return None

    import numpy as np
    import torch

    if not torch.is_tensor(waveform) or waveform.numel() <= 0:
        _h3_warning(
            "The optional AUDIO waveform is empty or invalid and was ignored; "
            "the video will be saved without audio.",
            title="H3 video audio fallback",
            tag="H3VideoSavePlayer:audio-fallback",
        )
        return None
    wav = waveform.detach().to(device="cpu", dtype=torch.float32)
    if wav.ndim == 3:
        wav = wav[0]
    elif wav.ndim == 1:
        wav = wav.unsqueeze(0)
    if wav.ndim != 2:
        _h3_warning(
            "The optional AUDIO waveform has an unsupported shape and was "
            "ignored; the video will be saved without audio.",
            title="H3 video audio fallback",
            tag="H3VideoSavePlayer:audio-fallback",
        )
        return None
    channels = int(wav.shape[0])
    if channels <= 0 or int(wav.shape[1]) <= 0:
        return None

    pcm = (
        wav.clamp(-1, 1)
        .transpose(0, 1)
        .mul(32767.0)
        .round()
        .to(torch.int16)
        .contiguous()
        .numpy()
    )
    path = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
    with wave.open(path, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(np.dtype(np.int16).itemsize)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return path


def _shape_and_dims(images, dimension_policy):
    # KursatAs 2026-08-20: H3 can emit dimensions that are not encoder-safe.
    # Make the policy explicit instead of letting ffmpeg fail with vague errors.
    if images is None:
        raise ValueError("No IMAGE input received. Connect master_frames or use source_mode=use_video_path.")

    import torch

    # KursatAs 2026-08-24: Cache Preview exposes an indexed frame sequence so
    # long prefixes can stream to FFmpeg without one full-timeline allocation.
    is_frame_sequence = bool(getattr(images, "_h3_frame_sequence", False))
    if not torch.is_tensor(images) and not is_frame_sequence:
        raise ValueError("images must be a ComfyUI IMAGE tensor.")
    if images.ndim != 4:
        raise ValueError("images must have shape [frames, height, width, channels].")
    frames, height, width, channels = [int(x) for x in images.shape]
    if frames <= 0:
        raise ValueError("images batch is empty.")
    if channels < 1:
        raise ValueError("images must have at least one channel.")

    out_w, out_h = width, height
    if width % 2 or height % 2:
        if dimension_policy == "error":
            raise ValueError("Video encoders require even width/height. Use pad_to_even or crop_to_even.")
        if dimension_policy == "crop_to_even":
            out_w = width - (width % 2)
            out_h = height - (height % 2)
            if out_w <= 0 or out_h <= 0:
                raise ValueError("Cannot crop this frame size to even dimensions.")
        else:
            out_w = width + (width % 2)
            out_h = height + (height % 2)
    return frames, width, height, out_w, out_h, channels


def _frame_indices(count, pingpong):
    if not pingpong or count <= 2:
        return list(range(count))
    return list(range(count)) + list(range(count - 2, 0, -1))


def _frame_bytes(frame, out_w, out_h):
    import torch

    # KursatAs 2026-08-20: pad_to_even duplicates edge pixels rather than
    # resizing; the generated image content stays spatially stable.
    if frame.shape[-1] == 1:
        frame = frame.repeat(1, 1, 3)
    elif frame.shape[-1] >= 3:
        frame = frame[..., :3]
    else:
        raise ValueError("IMAGE frame must have 1, 3 or 4 channels.")

    h, w = int(frame.shape[0]), int(frame.shape[1])
    if h != out_h or w != out_w:
        out = torch.zeros((out_h, out_w, 3), dtype=frame.dtype, device=frame.device)
        copy_h = min(h, out_h)
        copy_w = min(w, out_w)
        out[:copy_h, :copy_w, :] = frame[:copy_h, :copy_w, :]
        if copy_w < out_w:
            out[:copy_h, copy_w:, :] = out[:copy_h, copy_w - 1 : copy_w, :]
        if copy_h < out_h:
            out[copy_h:, :, :] = out[copy_h - 1 : copy_h, :, :]
        frame = out

    arr = (
        frame.clamp(0, 1)
        .mul(255.0)
        .round()
        .to(torch.uint8)
        .contiguous()
        .numpy()
    )
    return arr.tobytes()


def _encode_load_mode(value):
    value = str(value or "normal").strip().lower()
    return value if value in _ENCODE_LOAD_MODES else "normal"


def _gentle_process_launch(command):
    command = list(command)
    popen_options = {}
    if os.name == "nt":
        below_normal = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        if below_normal:
            popen_options["creationflags"] = below_normal
            return command, popen_options
    elif os.name == "posix":
        nice = shutil.which("nice")
        if nice:
            # KursatAs 2026-08-24: Use the POSIX launcher instead of preexec_fn;
            # ComfyUI is threaded and preexec callbacks are unsafe before exec.
            return [nice, "-n", "10", *command], popen_options

    return command, popen_options


def _pipe_frames(command, images, indices, out_w, out_h, encode_load):
    import torch

    # KursatAs 2026-08-20: stream frames one by one to ffmpeg. Do not copy
    # the whole H3 master video to float32 CPU RAM at once.
    command = list(command)
    popen_options = {
        "stdin": subprocess.PIPE,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.PIPE,
    }
    if _encode_load_mode(encode_load) == "gentle":
        # KursatAs 2026-08-24: Gentle mode changes only process scheduling;
        # codec quality, pixel format, audio settings and metadata stay intact.
        command, priority_options = _gentle_process_launch(command)
        popen_options.update(priority_options)
    proc = subprocess.Popen(command, **popen_options)
    stderr = b""
    try:
        for idx in indices:
            frame = images[idx].detach().to(device="cpu", dtype=torch.float32)
            proc.stdin.write(_frame_bytes(frame, out_w, out_h))
        proc.stdin.close()
        stderr = proc.stderr.read()
        return_code = proc.wait()
    except BrokenPipeError:
        stderr = proc.stderr.read()
        return_code = proc.wait()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    if return_code != 0:
        message = stderr.decode("utf-8", "replace")[-4000:]
        raise RuntimeError(message.strip() or f"ffmpeg failed with exit code {return_code}")


def _available_encoders(ffmpeg):
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if res.returncode == 0:
            return res.stdout
    except Exception:
        pass
    return ""


def _build_command(
    ffmpeg,
    out_path,
    out_w,
    out_h,
    fps,
    container,
    codec,
    quality,
    preset,
    bit_depth,
    audio_path,
    audio_codec,
    audio_bitrate,
    crop_to_audio,
    metadata_path,
    encoder,
    encode_load,
):
    # KursatAs 2026-08-20: keep the ffmpeg command list-based. No shell
    # invocation, so filename/user tokens cannot become shell syntax.
    pix_fmt = _pixel_format(codec, bit_depth)
    cmd = [
        ffmpeg,
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{out_w}x{out_h}",
        "-r",
        ("%g" % float(fps)),
        "-i",
        "-",
    ]
    if audio_path:
        cmd += ["-i", audio_path]
    if metadata_path:
        cmd += ["-i", metadata_path]

    cmd += ["-map", "0:v:0"]
    if audio_path:
        cmd += ["-map", "1:a:0"]
    cmd += _encoder_args(encoder, codec, quality, preset, pix_fmt, container)
    if _encode_load_mode(encode_load) == "gentle":
        cmd += ["-threads:v", "4"]

    if audio_path:
        cmd += ["-c:a", _selected_audio_encoder(container, audio_codec), "-b:a", str(audio_bitrate)]
        if crop_to_audio:
            cmd += ["-shortest"]
    if metadata_path:
        meta_index = 1 + (1 if audio_path else 0)
        cmd += ["-map_metadata", str(meta_index), "-metadata", "creation_time=now"]
    if container == "MP4":
                # KursatAs 2026-08-23: Emit custom mdta keys where ComfyUI's
                # drag-drop parser expects prompt and workflow metadata.
        cmd += ["-movflags", "use_metadata_tags+faststart"]
    elif container == "MOV":
        cmd += ["-movflags", "use_metadata_tags"]
    cmd += [out_path]
    return cmd


def _encode_video(
    images,
    audio,
    output_path,
    fps,
    container,
    codec,
    quality,
    preset,
    bit_depth,
    audio_mode,
    audio_codec,
    audio_bitrate,
    crop_to_audio,
    save_metadata,
    prompt,
    extra_pnginfo,
    dimension_policy,
    pingpong,
    encode_load,
):
    ffmpeg = _resolve_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg or imageio-ffmpeg.")

    frame_count, in_w, in_h, out_w, out_h, _channels = _shape_and_dims(images, dimension_policy)
    indices = _frame_indices(frame_count, pingpong)
    selected_codec = _selected_codec(container, codec)
    encode_load = _encode_load_mode(encode_load)
    if encode_load == "gentle":
        print("[Multishot-Advance] video encode load: gentle "
              "(4 video threads; reduced process priority where supported).",
              flush=True)
    audio_path = None
    metadata_path = None
    try:
        if audio_mode != "no_audio":
            audio_path = _audio_to_wav(audio)
        try:
            metadata_path = _write_metadata_file(
                _metadata_entries(prompt, extra_pnginfo)
                if save_metadata else None
            )
        except Exception as exc:
            msg = ("Workflow metadata could not be prepared (%s); the video "
                   "will still be encoded without embedded metadata." % exc)
            print("[Multishot-Advance] WARNING: " + msg, flush=True)
            _h3_warning(msg, title="H3 video metadata fallback",
                        tag="H3VideoSavePlayer:metadata-fallback")
            metadata_path = None
        encoders_text = _available_encoders(ffmpeg)
        # KursatAs 2026-08-20: try GPU encoders first, then CPU fallback.
        # A missing encoder should not kill the node when another valid encoder
        # is installed.
        candidates = [
            enc
            for enc in _ENCODERS[selected_codec]
            if not encoders_text or enc in encoders_text
        ]
        if not candidates:
            candidates = list(_ENCODERS[selected_codec])
        errors = []
        selected_encoder = None
        metadata_attempts = (
            (metadata_path, None) if metadata_path is not None else (None,)
        )
        for attempt_index, active_metadata in enumerate(metadata_attempts):
            if attempt_index:
                msg = (
                    "Encoding with workflow metadata failed for every codec "
                    "candidate; retrying without metadata so the video is not lost."
                )
                print("[Multishot-Advance] WARNING: " + msg, flush=True)
                _h3_warning(msg, title="H3 video metadata fallback",
                            tag="H3VideoSavePlayer:metadata-encode-fallback")
            for encoder in candidates:
                command = _build_command(
                    ffmpeg,
                    output_path,
                    out_w,
                    out_h,
                    fps,
                    container,
                    selected_codec,
                    quality,
                    preset,
                    bit_depth,
                    audio_path,
                    audio_codec,
                    audio_bitrate,
                    crop_to_audio,
                    active_metadata,
                    encoder,
                    encode_load,
                )
                try:
                    _pipe_frames(
                        command, images, indices, out_w, out_h, encode_load)
                    selected_encoder = encoder
                    break
                except Exception as exc:
                    errors.append(f"{encoder}: {exc}")
                    try:
                        if os.path.exists(output_path):
                            os.remove(output_path)
                    except Exception:
                        pass
            if selected_encoder:
                break
        if not selected_encoder:
            raise RuntimeError("All encoder attempts failed:\n" + "\n".join(errors[-5:]))
        return {
            "width": out_w,
            "height": out_h,
            "frames": len(indices),
            "fps": float(fps),
            "duration": len(indices) / float(fps),
            "codec": selected_codec,
            "encoder": selected_encoder,
            "has_audio": bool(audio_path),
        }
    finally:
        for temp_path in (audio_path, metadata_path):
            if temp_path:
                try:
                    os.remove(temp_path)
                except Exception:
                    pass


def _entry_for_path(path, output_type_hint=None, meta=None, mime=None,
                    media_info=None):
    import folder_paths

    # KursatAs 2026-08-20: produce a normal /view-compatible entry for
    # ComfyUI roots, but also attach a token for external or transcoded preview.
    real = os.path.realpath(path)
    probe = dict(media_info or _probe_video_path(real))
    if not probe.get("ok"):
        raise ValueError(
            probe.get("error") or "video format validation failed")
    filename = os.path.basename(real)
    roots = [
        ("output", folder_paths.get_output_directory()),
        ("temp", folder_paths.get_temp_directory()),
    ]
    get_input = getattr(folder_paths, "get_input_directory", None)
    if callable(get_input):
        roots.append(("input", get_input()))

    entry = {
        "filename": filename,
        "subfolder": "",
        "type": output_type_hint or "external",
        "format": mime or probe.get("mime") or _guess_mime(real),
    }
    for key in ("width", "height", "frames", "fps", "duration", "codec",
                "has_audio"):
        if key in probe:
            entry[key] = probe[key]
    for kind, root in roots:
        try:
            root_real = os.path.realpath(root)
            if os.path.commonpath([root_real, real]) == root_real:
                rel_dir = os.path.relpath(os.path.dirname(real), root_real)
                entry["type"] = kind
                entry["subfolder"] = "" if rel_dir == "." else rel_dir.replace("\\", "/")
                break
        except Exception:
            continue

    token = _register_video_path(real, probe)
    entry["token"] = token
    if meta:
        entry.update(meta)
    if entry.get("preview_transcode"):
        entry["preview_token"] = token
    return entry


def _target_path(filename_prefix, output_dir, width, height, fps, frames, container):
    import folder_paths

    prefix = _expand_known_tokens(filename_prefix, width, height, fps, frames)
    full_output_folder, filename, counter, _subfolder, _prefix = folder_paths.get_save_image_path(
        prefix, output_dir, width, height
    )
    os.makedirs(full_output_folder, exist_ok=True)
    ext = _EXT[container]
    return os.path.join(full_output_folder, f"{filename}_{counter:05}.{ext}")


def _needs_preview_transcode(container, codec):
    # KursatAs 2026-08-20: H.264 MP4 and VP9/AV1 WebM can usually preview
    # natively; HEVC/MKV often need the local preview transcode route.
    if container == "MOV" or str(codec or "").startswith("ProRes"):
        return True
    if container == "MP4" and codec == "H.264":
        return False
    if container == "WebM" and codec in {"VP9", "AV1"}:
        return False
    return True


def _source_preview_transcode(media_info):
    mime = str((media_info or {}).get("mime") or "")
    codec = str((media_info or {}).get("codec") or "").lower()
    if mime == "video/mp4" and codec in {"h264", "av1"}:
        return False
    if mime == "video/webm" and codec in {"vp8", "vp9", "av1"}:
        return False
    return True


def _video_source_warning(message, preview_height, has_image_fallback):
    print("[Multishot-Advance] WARNING: " + message, flush=True)
    _h3_warning(message, title="H3 video source fallback",
                tag="H3VideoSavePlayer:source-fallback")
    if has_image_fallback:
        return None
    return {
        "ui": {"h3_video_save_player": [{
            "error": message,
            "preview_height": int(preview_height),
        }]},
        "result": ("", 0, 0.0),
    }


class MultishotAdvanceVideoSavePlayer:
    """Save and preview H3 output without autoplay or aspect-ratio UI growth."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "source_mode": (_SOURCE_MODES, {
                    "default": "auto",
                    "tooltip": "auto uses video_path when it points to an existing file; otherwise it encodes images."
                }),
                "fps": ("FLOAT", {"default": 24.0, "min": 0.1, "max": 240.0, "step": 0.01}),
                "filename_prefix": ("STRING", {
                    "default": "video/multishot_advance_%date:yyyyMMdd_hhmmss%",
                    "tooltip": "Supports subfolders and tokens: %date:yyyyMMdd_hhmmss%, %width%, %height%, %fps%, %frames%, %duration%."
                }),
                "save_output": ("BOOLEAN", {"default": True}),
                "container": (_CONTAINERS, {"default": "MP4"}),
                "video_codec": (_VIDEO_CODECS, {"default": "H.264"}),
                "quality": ("INT", {
                    "default": 19,
                    "min": 0,
                    "max": 51,
                    "step": 1,
                    "tooltip": "CRF/CQ style quality. Lower is larger/better; 18-23 is normal for H.264."
                }),
                "preset": (_PRESETS, {"default": "medium"}),
                "bit_depth": (["8-bit", "10-bit"], {"default": "8-bit"}),
                "audio_mode": (_AUDIO_MODES, {"default": "include_if_connected"}),
                "audio_codec": (_AUDIO_CODECS, {"default": "Auto"}),
                "audio_bitrate": (_AUDIO_BITRATES, {"default": "192k"}),
                "crop_to_audio": ("BOOLEAN", {"default": False}),
                "pingpong": ("BOOLEAN", {"default": False}),
                "dimension_policy": (_DIMENSION_POLICIES, {"default": "pad_to_even"}),
                "save_metadata": ("BOOLEAN", {
                    "default": True,
                    "tooltip": (
                        "Embed prompt/workflow tags for ComfyUI drag-and-drop "
                        "in MP4, MOV, and WebM outputs. Current ComfyUI "
                        "frontends do not import workflow metadata from MKV."
                    ),
                }),
                "preview_height": ("INT", {"default": 320, "min": 160, "max": 900, "step": 10}),
                # KursatAs 2026-08-24: Append after preview_height to preserve
                # positional widget values in workflows saved by older builds.
                "encode_load": (_ENCODE_LOAD_MODES, {
                    "default": "normal",
                    "tooltip": (
                        "normal keeps current encoding behavior; gentle requests "
                        "4 FFmpeg video threads and reduced process priority "
                        "(Below Normal on Windows, nice +10 on Linux/macOS) "
                        "without changing codec quality settings."
                    ),
                }),
            },
            "optional": {
                "images": ("IMAGE", {"tooltip": "Connect H3 master_frames here."}),
                "audio": ("AUDIO", {"tooltip": "Connect H3 master_audio here."}),
                "video_path": ("STRING", {
                    "forceInput": True,
                    "default": "",
                    "tooltip": "Connect H3 master_path here for low_ram_master or existing videos."
                }),
            },
            "hidden": {
                "prompt": "PROMPT",
                "extra_pnginfo": "EXTRA_PNGINFO",
                "unique_id": "UNIQUE_ID",
            },
        }

    RETURN_TYPES = ("STRING", "INT", "FLOAT")
    RETURN_NAMES = ("video_path", "frame_count", "duration")
    FUNCTION = "save_or_preview"
    OUTPUT_NODE = True
    CATEGORY = "image/video"

    def save_or_preview(
        self,
        source_mode,
        fps,
        filename_prefix,
        save_output,
        container,
        video_codec,
        quality,
        preset,
        bit_depth,
        audio_mode,
        audio_codec,
        audio_bitrate,
        crop_to_audio,
        pingpong,
        dimension_policy,
        save_metadata,
        preview_height,
        encode_load="normal",
        images=None,
        audio=None,
        video_path="",
        prompt=None,
        extra_pnginfo=None,
        unique_id=None,
    ):
        import folder_paths

        fps = max(0.1, float(fps))
        source_mode = str(source_mode or "auto")
        raw_video_path = str(video_path or "").strip().strip('"')
        # KursatAs 2026-08-24: Blank video_path means no path source; Windows
        # must not reinterpret it as ComfyUI's current working directory.
        existing = os.path.realpath(raw_video_path) if raw_video_path else ""
        source_warning = ""

        # KursatAs 2026-08-20: low_ram_master already saved the master
        # video; auto mode should display that file instead of re-encoding the
        # one-frame placeholder from master_frames.
        if source_mode in {"auto", "use_video_path"} and existing and os.path.isfile(existing):
            media_info = _probe_video_path(existing)
            if media_info.get("ok"):
                entry = _entry_for_path(
                    existing,
                    meta={
                        "source": "video_path",
                        "fps": float(media_info.get("fps") or fps),
                        "preview_height": int(preview_height),
                        "autoplay": False,
                        "muted": True,
                        "volume": 0,
                        "preview_transcode": _source_preview_transcode(
                            media_info),
                    },
                    mime=media_info.get("mime"),
                    media_info=media_info,
                )
                return {
                    # KursatAs 2026-08-20: do not return ui.images here.
                    # The custom player owns preview; ui.images makes ComfyUI add
                    # an unrelated image/video frame under the node.
                    "ui": {"h3_video_save_player": [entry]},
                    "result": (
                        existing,
                        int(entry.get("frames") or 0),
                        float(entry.get("duration") or 0.0),
                    ),
                }
            source_warning = (
                "video_path was ignored because it is not a supported video: %s"
                % (media_info.get("error") or "format validation failed"))
        elif source_mode == "use_video_path":
            source_warning = (
                "source_mode=use_video_path could not find the selected video")
        elif source_mode == "auto" and existing and not os.path.isfile(existing):
            source_warning = "video_path was ignored because the file was not found"

        if source_warning:
            warning_result = _video_source_warning(
                source_warning, preview_height, images is not None)
            if warning_result is not None:
                return warning_result
        elif source_mode == "use_video_path" and not existing:
            warning_result = _video_source_warning(
                "source_mode=use_video_path has no selected video",
                preview_height, images is not None)
            if warning_result is not None:
                return warning_result
        elif source_mode == "auto" and images is None:
            warning_result = _video_source_warning(
                "No valid video_path or connected IMAGE input is available",
                preview_height, False)
            if warning_result is not None:
                return warning_result

        frame_count, _in_w, _in_h, out_w, out_h, _channels = _shape_and_dims(
            images, dimension_policy
        )
        total_frames = len(_frame_indices(frame_count, pingpong))
        output_root = (
            folder_paths.get_output_directory()
            if bool(save_output)
            else folder_paths.get_temp_directory()
        )
        output_type = "output" if bool(save_output) else "temp"
        selected_codec = _selected_codec(container, video_codec)
        target = _target_path(
            filename_prefix, output_root, out_w, out_h, fps, total_frames, container
        )

        # KursatAs 2026-08-20: the saved UI payload repeats mute/autoplay
        # intent so the frontend can restore safe player state after reloads.
        meta = _encode_video(
            images,
            audio,
            target,
            fps,
            container,
            selected_codec,
            quality,
            preset,
            bit_depth,
            audio_mode,
            audio_codec,
            audio_bitrate,
            crop_to_audio,
            save_metadata,
            prompt,
            extra_pnginfo,
            dimension_policy,
            pingpong,
            encode_load,
        )
        entry = _entry_for_path(
            target,
            output_type_hint=output_type,
            mime=_MIME[container],
            meta={
                **meta,
                "source": "encoded_images",
                "container": container,
                "quality": int(quality),
                "bit_depth": bit_depth,
                "audio_codec": audio_codec,
                "audio_bitrate": audio_bitrate,
                "encode_load": _encode_load_mode(encode_load),
                "preview_height": int(preview_height),
                "autoplay": False,
                "muted": True,
                "volume": 0,
                "preview_transcode": _needs_preview_transcode(container, meta["codec"]),
            },
        )
        print(
            "[Multishot-Advance] saved %s (%dx%d, %d frames @ %.3gfps, %s/%s%s)"
            % (
                target,
                int(meta["width"]),
                int(meta["height"]),
                int(meta["frames"]),
                fps,
                str(meta["codec"]),
                str(meta["encoder"]),
                ", audio" if meta.get("has_audio") else "",
            ),
            flush=True,
        )
        return {
            # KursatAs 2026-08-20: keep the UI payload private to this
            # node so no default ComfyUI image-frame preview is created.
            "ui": {"h3_video_save_player": [entry]},
            "result": (target, int(meta["frames"]), float(meta["duration"])),
        }


NODE_CLASS_MAPPINGS = {
    "MultishotAdvanceVideoSavePlayer": MultishotAdvanceVideoSavePlayer,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceVideoSavePlayer": "Multishot Advance Video Save/Player",
}
