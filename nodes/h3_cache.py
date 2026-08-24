# -*- coding: utf-8 -*-
"""Shot-cache support for H3 Multishot Advance."""

import datetime as _datetime
import hashlib as _hashlib
import json
import os
import tempfile as _tempfile

try:
    from .h3_notify import h3_info as _h3_info
except Exception:
    try:
        from h3_notify import h3_info as _h3_info
    except Exception:
        def _h3_info(*_args, **_kwargs):
            return False


_H3_SHOT_CACHE_VERSION = 2
_H3_CACHE_STATE_SCHEMA_VERSION = 1
_H3_CACHE_FORMAT = "multishot_advance_shot_cache"
_H3_CACHE_MANIFEST_NAME = "cache_manifest.json"
_H3_TIMELINE_FIELDS = (
    "frames_parts",
    "audio_parts",
    "lat_v_parts",
    "lat_a_parts",
)
_H3_OPTIONAL_TIMELINE_FIELDS = ("lat_a_parts",)


def _h3_cache_root():
    try:
        import folder_paths
        base = folder_paths.get_user_directory()
    except Exception:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # KursatAs 2026-08-19: Keep Advance caches outside legacy H3 folders.
    return os.path.abspath(os.path.join(base,
                                        "multishot_advance_shot_cache"))


def _h3_cache_tensor_bytes(tensor):
    tensor = tensor.detach().cpu().contiguous()
    try:
        return memoryview(tensor.numpy()).tobytes()
    except TypeError:
        return memoryview(tensor.float().numpy()).tobytes()


def _h3_cache_fingerprint(obj):
    h = _hashlib.sha256()

    def feed(value):
        try:
            import torch
            if torch.is_tensor(value):
                tensor = value.detach().cpu().contiguous()
                h.update(b"T")
                h.update(str(tuple(tensor.shape)).encode("utf-8"))
                h.update(str(tensor.dtype).encode("utf-8"))
                h.update(_h3_cache_tensor_bytes(tensor))
                return
        except Exception:
            pass
        if getattr(value, "is_nested", False):
            h.update(b"N")
            for item in value.unbind():
                feed(item)
        elif isinstance(value, dict):
            h.update(b"D")
            for key in sorted(value, key=lambda item: str(item)):
                h.update(str(key).encode("utf-8", "replace"))
                feed(value[key])
        elif isinstance(value, (list, tuple)):
            h.update(b"L" if isinstance(value, list) else b"U")
            h.update(str(len(value)).encode("ascii"))
            for item in value:
                feed(item)
        else:
            h.update(b"R")
            h.update(repr(value).encode("utf-8", "replace"))

    feed(obj)
    return h.hexdigest()


def _h3_cache_key(obj):
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      default=str).encode("utf-8", "replace")
    return _hashlib.sha256(blob).hexdigest()


def h3_cache_v2_prefix_key(base_key, shots, shot_index):
    idx = max(0, int(shot_index))
    return _h3_cache_key({"base": str(base_key or ""),
                          "prompts": list(shots or [])[:idx]})


def _h3_cache_sha256_file(path):
    digest = _hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(8 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _h3_cache_json_write(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    descriptor, tmp = _tempfile.mkstemp(
        prefix=".%s." % os.path.basename(path), suffix=".tmp", dir=parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = -1
            json.dump(payload, handle, ensure_ascii=False, indent=2,
                      sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise


def _h3_cache_json_read(path):
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _h3_cache_empty_manifest(base_key):
    now = _datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "format": _H3_CACHE_FORMAT,
        "version": _H3_SHOT_CACHE_VERSION,
        "state_schema_version": _H3_CACHE_STATE_SCHEMA_VERSION,
        "base_key": str(base_key or ""),
        "created_at": now,
        "updated_at": now,
        "artifacts": [],
    }


def _h3_cache_manifest_is_v2(manifest, base_key=None):
    if not isinstance(manifest, dict):
        return False
    if manifest.get("format") != _H3_CACHE_FORMAT:
        return False
    try:
        version = int(manifest.get("version", 0))
        schema_version = int(manifest.get("state_schema_version", 0))
    except Exception:
        return False
    if version != _H3_SHOT_CACHE_VERSION:
        return False
    if schema_version != _H3_CACHE_STATE_SCHEMA_VERSION:
        return False
    if base_key is not None and str(manifest.get("base_key") or "") != \
            str(base_key or ""):
        return False
    return isinstance(manifest.get("artifacts"), list)


def _h3_cache_safe_child(root, filename):
    root = os.path.abspath(root)
    name = os.path.basename(str(filename or ""))
    if not name or name != str(filename or ""):
        raise ValueError("cache artifact filename is not local")
    path = os.path.abspath(os.path.join(root, name))
    if os.path.commonpath([root, path]) != root:
        raise ValueError("cache artifact escaped its project folder")
    return path


def _h3_cache_tree_pack(roots):
    import torch

    tensors = {}
    counter = [0]
    storage_owners = {}

    def tensor_for_save(value):
        tensor = value.detach().cpu().contiguous()
        if tensor.numel() <= 0:
            return tensor
        try:
            storage = tensor.untyped_storage()
            storage_key = (int(storage.data_ptr()), int(storage.nbytes()))
        except Exception:
            return tensor
        if storage_key not in storage_owners:
            storage_owners[storage_key] = True
            return tensor
        # KursatAs 2026-08-24: Safetensors rejects two mapping entries backed
        # by one storage. Clone aliases only; unique cache tensors stay zero-copy.
        return tensor.clone(memory_format=torch.contiguous_format)

    def walk(value):
        if getattr(value, "is_nested", False):
            return {
                "type": "nested",
                "items": [walk(item) for item in value.unbind()],
            }
        if torch.is_tensor(value):
            key = "tensor_%06d" % counter[0]
            counter[0] += 1
            tensors[key] = tensor_for_save(value)
            return {"type": "tensor", "key": key}
        if isinstance(value, dict):
            return {
                "type": "dict",
                "items": [[walk(key), walk(item)]
                          for key, item in value.items()],
            }
        if isinstance(value, tuple):
            return {"type": "tuple", "items": [walk(item) for item in value]}
        if isinstance(value, list):
            return {"type": "list", "items": [walk(item) for item in value]}
        if value is None or isinstance(value, (bool, int, float, str)):
            return {"type": "value", "value": value}
        raise TypeError("unsupported cache state value: %s"
                        % type(value).__name__)

    trees = {str(name): walk(value) for name, value in roots.items()}
    return trees, tensors


def _h3_cache_tree_unpack(tree, tensor_reader):
    node_type = str((tree or {}).get("type") or "")
    if node_type == "tensor":
        return tensor_reader(str(tree.get("key") or ""))
    if node_type == "nested":
        import comfy.nested_tensor as nested_tensor
        return nested_tensor.NestedTensor([
            _h3_cache_tree_unpack(item, tensor_reader)
            for item in tree.get("items", [])
        ])
    if node_type == "dict":
        return {
            _h3_cache_tree_unpack(pair[0], tensor_reader):
                _h3_cache_tree_unpack(pair[1], tensor_reader)
            for pair in tree.get("items", [])
        }
    if node_type == "tuple":
        return tuple(_h3_cache_tree_unpack(item, tensor_reader)
                     for item in tree.get("items", []))
    if node_type == "list":
        return [_h3_cache_tree_unpack(item, tensor_reader)
                for item in tree.get("items", [])]
    if node_type == "value":
        return tree.get("value")
    raise ValueError("unknown cache tree node: %s" % node_type)


def _h3_cache_tree_unpack_fields(tree, tensor_reader, field_names):
    if str((tree or {}).get("type") or "") != "dict":
        raise ValueError("cache timeline tree is not a mapping")
    wanted = {str(name) for name in field_names}
    result = {}
    for pair in tree.get("items", []):
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("cache timeline mapping is malformed")
        key_tree = pair[0]
        if str((key_tree or {}).get("type") or "") != "value":
            continue
        key = key_tree.get("value")
        if isinstance(key, str) and key in wanted:
            result[key] = _h3_cache_tree_unpack(pair[1], tensor_reader)
    return result


def _h3_cache_artifact_index(item):
    try:
        return int((item or {}).get("shot_index", 0))
    except Exception:
        return 0


def _h3_cache_artifact_for(manifest, shot_index):
    target = int(shot_index)
    for item in (manifest or {}).get("artifacts", []):
        if isinstance(item, dict) and _h3_cache_artifact_index(item) == target:
            return item
    return None


def _h3_cache_verify_artifact(cache_dir, artifact):
    path = _h3_cache_safe_child(cache_dir, artifact.get("filename"))
    if not os.path.isfile(path):
        raise FileNotFoundError(os.path.basename(path))
    expected_size = int(artifact.get("byte_size", -1))
    actual_size = int(os.path.getsize(path))
    if expected_size < 0 or actual_size != expected_size:
        raise ValueError("cache artifact size mismatch")
    expected_hash = str(artifact.get("sha256") or "")
    if len(expected_hash) != 64 or _h3_cache_sha256_file(path) != expected_hash:
        raise ValueError("cache artifact checksum mismatch")
    return path


def _h3_cache_load_artifact(cache_dir, artifact, include_resume=True,
                            timeline_fields=None):
    from safetensors import safe_open

    path = _h3_cache_verify_artifact(cache_dir, artifact)
    trees = artifact.get("trees") or {}
    if not isinstance(trees.get("timeline"), dict):
        raise ValueError("cache artifact has no timeline tree")
    with safe_open(path, framework="pt", device="cpu") as handle:
        keys = set(handle.keys())

        def tensor_reader(key):
            if key not in keys:
                raise KeyError("missing cache tensor %s" % key)
            return handle.get_tensor(key)

        timeline = (
            _h3_cache_tree_unpack_fields(
                trees["timeline"], tensor_reader, timeline_fields)
            if timeline_fields is not None
            else _h3_cache_tree_unpack(trees["timeline"], tensor_reader)
        )
        resume = None
        if include_resume:
            if not isinstance(trees.get("resume"), dict):
                raise ValueError("cache artifact has no resume tree")
            resume = _h3_cache_tree_unpack(trees["resume"], tensor_reader)
    return timeline, resume


# KursatAs 2026-08-24: Preview callers may verify or load one immutable shot
# artifact at a time without materializing the complete cached prefix.
def h3_cache_v2_verify_preview_artifact(cache_dir, artifact):
    return _h3_cache_verify_artifact(cache_dir, artifact)


def h3_cache_v2_load_preview_artifact(cache_dir, artifact):
    timeline, _resume = _h3_cache_load_artifact(
        cache_dir, artifact, include_resume=False,
        timeline_fields=("frames_parts", "audio_parts"))
    if not isinstance(timeline, dict) or "frames_parts" not in timeline:
        raise ValueError("cache-v2 preview artifact has no frames")
    sample_rate = int((artifact or {}).get("sample_rate") or 0)
    return (timeline["frames_parts"], timeline.get("audio_parts"),
            sample_rate)


def _h3_cache_tree_field_node(tree, field_name):
    if str((tree or {}).get("type") or "") != "dict":
        raise ValueError("cache timeline tree is not a mapping")
    for pair in tree.get("items", []):
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        key_node, value_node = pair
        if str((key_node or {}).get("type") or "") == "value" and \
                key_node.get("value") == field_name:
            return value_node
    return None


class _H3CacheV2PreviewArtifact:
    def __init__(self, cache_dir, artifact):
        from safetensors import safe_open

        self.artifact = dict(artifact or {})
        self.path = _h3_cache_verify_artifact(cache_dir, self.artifact)
        timeline = (self.artifact.get("trees") or {}).get("timeline")
        frame_node = _h3_cache_tree_field_node(timeline, "frames_parts")
        if not isinstance(frame_node, dict) or \
                str(frame_node.get("type") or "") != "tensor":
            raise ValueError("cache-v2 preview frames are not sliceable")
        audio_node = _h3_cache_tree_field_node(timeline, "audio_parts")
        self.frame_key = str(frame_node.get("key") or "")
        self.audio_key = (
            str(audio_node.get("key") or "")
            if isinstance(audio_node, dict) and
            str(audio_node.get("type") or "") == "tensor"
            else ""
        )
        self.context = safe_open(self.path, framework="pt", device="cpu")
        self.handle = self.context.__enter__()
        try:
            available = set(self.handle.keys())
            if self.frame_key not in available:
                raise KeyError("cache-v2 preview frame tensor is missing")
            self.frame_slice = self.handle.get_slice(self.frame_key)
            self.shape = tuple(int(value) for value in
                               self.frame_slice.get_shape())
            expected = int(self.artifact.get("frame_count") or 0)
            if len(self.shape) != 4 or self.shape[0] != expected:
                raise ValueError("cache-v2 preview frame shape disagrees")
            if self.audio_key and self.audio_key not in available:
                raise KeyError("cache-v2 preview audio tensor is missing")
        except Exception:
            self.close()
            raise

    @property
    def sample_rate(self):
        return int(self.artifact.get("sample_rate") or 0)

    def frame(self, index):
        if self.handle is None:
            raise RuntimeError("cache-v2 preview artifact is closed")
        return self.frame_slice[int(index)]

    def audio(self):
        if self.handle is None or not self.audio_key or \
                int(self.artifact.get("audio_samples") or 0) <= 0:
            return None
        return self.handle.get_tensor(self.audio_key)

    def close(self):
        context = self.context
        self.context = None
        self.handle = None
        self.frame_slice = None
        if context is not None:
            context.__exit__(None, None, None)


def h3_cache_v2_open_preview_artifact(cache_dir, artifact):
    # KursatAs 2026-08-24: Keep Safetensors memory-mapped and materialize only
    # the requested video frame plus the comparatively small shot audio tensor.
    return _H3CacheV2PreviewArtifact(cache_dir, artifact)


def h3_cache_v2_inventory(cache_dir):
    cache_dir = os.path.abspath(str(cache_dir or ""))
    manifest_path = os.path.join(cache_dir, _H3_CACHE_MANIFEST_NAME)
    try:
        manifest = _h3_cache_json_read(manifest_path)
    except Exception as exc:
        return {
            "ok": False,
            "error": "cache-v2 manifest is unreadable: %s" % exc,
            "cache_dir": cache_dir,
            "artifacts": [],
            "latest_prefix": 0,
        }
    if not _h3_cache_manifest_is_v2(manifest):
        return {
            "ok": False,
            "error": "no compatible cache-v2 manifest was found",
            "cache_dir": cache_dir,
            "artifacts": [],
            "latest_prefix": 0,
        }

    artifacts = sorted(
        [dict(item) for item in manifest.get("artifacts", [])
         if isinstance(item, dict) and _h3_cache_artifact_index(item) > 0],
        key=_h3_cache_artifact_index,
    )
    contiguous = 0
    total_bytes = 0
    for artifact in artifacts:
        idx = _h3_cache_artifact_index(artifact)
        if idx != contiguous + 1:
            break
        try:
            path = _h3_cache_safe_child(cache_dir, artifact.get("filename"))
            if not os.path.isfile(path):
                break
            total_bytes += int(os.path.getsize(path))
        except Exception:
            break
        contiguous = idx
    return {
        "ok": True,
        "error": "",
        "cache_dir": cache_dir,
        "manifest_path": manifest_path,
        "base_key": str(manifest.get("base_key") or ""),
        "version": int(manifest.get("version", 0)),
        "state_schema_version": int(manifest.get(
            "state_schema_version", 0)),
        "artifacts": artifacts,
        "latest_prefix": contiguous,
        "total_bytes": total_bytes,
    }


def h3_cache_v2_preview_parts(cache_dir, prefix_index=0,
                              view_mode="complete_prefix"):
    inventory = h3_cache_v2_inventory(cache_dir)
    if not inventory.get("ok"):
        raise ValueError(inventory.get("error") or "cache-v2 is unavailable")
    latest = int(inventory.get("latest_prefix") or 0)
    requested = int(prefix_index or 0)
    selected = latest if requested <= 0 else requested
    if selected <= 0 or selected > latest:
        raise ValueError("requested prefix %d is unavailable; latest is %d"
                         % (selected, latest))

    indices = ([selected] if str(view_mode) == "last_clip_only"
               else list(range(1, selected + 1)))
    frames_parts = []
    audio_parts = []
    sample_rate = None
    for shot_index in indices:
        artifact = _h3_cache_artifact_for(
            {"artifacts": inventory["artifacts"]}, shot_index)
        if artifact is None:
            raise ValueError("cache-v2 shot %d is unavailable" % shot_index)
        frames, audio, artifact_sr = h3_cache_v2_load_preview_artifact(
            inventory["cache_dir"], artifact)
        frames_parts.append(frames)
        if audio is not None:
            audio_parts.append(audio)
        if artifact_sr > 0:
            if sample_rate is not None and sample_rate != artifact_sr:
                raise ValueError("cache-v2 preview audio sample rates disagree")
            sample_rate = artifact_sr
    return frames_parts, audio_parts, int(sample_rate or 0), {
        **inventory,
        "selected_prefix": selected,
        "view_mode": str(view_mode),
        "selected_indices": indices,
    }


def _h3_safe_rmtree(path, root):
    import shutil

    root = os.path.abspath(root)
    path = os.path.abspath(path)
    try:
        inside = os.path.commonpath([root, path]) == root
    except ValueError:
        inside = False
    if inside and path != root and os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


def _h3_shot_cache_mode(value):
    mode = str(value or "off").strip().lower()
    if mode == "read_write":
        return "use_cache"
    if mode == "clear":
        return "rebuild_cache"
    return mode


class _H3ShotCacheSession:
    """Versioned per-shot tensor cache for sampler resume state."""

    def __init__(self, mode, shots, total_shots, cache_dir=None,
                 restore_prefix_limit=None, cache_label="shot_cache",
                 write_allowed=True):
        self.mode = _h3_shot_cache_mode(mode)
        if not write_allowed and self.mode == "rebuild_cache":
            # KursatAs 2026-08-19: Read-only projects never clear cache state.
            self.mode = "use_cache"
        self.shots = list(shots)
        self.total_shots = int(total_shots)
        self.enabled = self.mode in ("use_cache", "rebuild_cache")
        self.write_enabled = False
        self.base_key = None
        self.override_cache_dir = (
            os.path.abspath(cache_dir) if cache_dir else None)
        self.restore_prefix_limit = (
            None if restore_prefix_limit is None
            else max(0, min(self.total_shots, int(restore_prefix_limit))))
        self.cache_label = str(cache_label or "shot_cache")
        self.write_allowed = bool(write_allowed)
        self.cache_dir = None
        self.manifest_path = None
        self.manifest = None

    def disable_for_streaming(self):
        self.enabled = False
        self.write_enabled = False
        print("[Multishot-Advance] shot_cache disabled for this run: "
              "low_ram_master is using the streaming path.", flush=True)

    def disable_due_to_error(self, exc):
        self.enabled = False
        self.write_enabled = False
        print("[Multishot-Advance] shot_cache disabled: %s" % exc, flush=True)

    def prefix_key(self, idx):
        return h3_cache_v2_prefix_key(self.base_key, self.shots, idx)

    def path(self, idx, content_hash):
        key = self.prefix_key(idx)
        return os.path.join(
            self.cache_dir, "shot_%03d_%s_%s.safetensors"
            % (idx, key[:16], str(content_hash)[:16]))

    def _write_manifest(self, manifest):
        manifest = dict(manifest)
        manifest["updated_at"] = \
            _datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        _h3_cache_json_write(self.manifest_path, manifest)
        self.manifest = manifest

    def prune_stale_prefixes(self, first_idx):
        if not self.write_enabled or not self.cache_dir:
            return 0
        try:
            first_idx = max(1, int(first_idx))
        except Exception:
            first_idx = 1

        removed = []
        kept = []
        for artifact in (self.manifest or {}).get("artifacts", []):
            if _h3_cache_artifact_index(artifact) >= first_idx:
                removed.append(artifact)
            else:
                kept.append(artifact)
        if not removed:
            return 0

        updated = dict(self.manifest)
        updated["artifacts"] = kept
        self._write_manifest(updated)
        for artifact in removed:
            try:
                path = _h3_cache_safe_child(
                    self.cache_dir, artifact.get("filename"))
                if os.path.isfile(path):
                    os.remove(path)
            except Exception:
                continue
        print("[Multishot-Advance] shot_cache: pruned %d stale shot "
              "artifact(s) from clip %d onward."
              % (len(removed), first_idx), flush=True)
        _h3_info(
            "Shot cache pruned %d stale artifact(s) from clip %d onward."
            % (len(removed), first_idx),
            topic="shot_cache", tag="MultishotAdvanceSampler",
            timeout_ms=4000)
        return len(removed)

    def configure(self, base_obj):
        # KursatAs 2026-08-24: Import here so missing ComfyUI dependencies
        # disable caching without preventing the node pack from loading.
        from safetensors.torch import save_file as _save_file
        _save_file

        self.base_key = _h3_cache_key(base_obj)
        root = _h3_cache_root()
        if self.override_cache_dir:
            self.cache_dir = self.override_cache_dir
            delete_root = os.path.dirname(self.cache_dir)
        else:
            self.cache_dir = os.path.join(root, self.base_key[:16])
            delete_root = root
        if self.mode == "rebuild_cache":
            _h3_safe_rmtree(self.cache_dir, delete_root)
            print("[Multishot-Advance] shot_cache: cleared %s"
                  % self.cache_dir, flush=True)
            _h3_info(
                "Shot cache: rebuilding cache for this configuration; "
                "existing artifacts are ignored for this run.",
                topic="shot_cache", tag="MultishotAdvanceSampler",
                timeout_ms=4000)
        os.makedirs(self.cache_dir, exist_ok=True)
        self.write_enabled = self.write_allowed
        self.manifest_path = os.path.join(
            self.cache_dir, _H3_CACHE_MANIFEST_NAME)

        try:
            loaded = _h3_cache_json_read(self.manifest_path)
        except Exception as exc:
            loaded = None
            print("[Multishot-Advance] shot_cache: ignored unreadable v2 "
                  "manifest (%s)." % exc, flush=True)
        if _h3_cache_manifest_is_v2(loaded, self.base_key):
            self.manifest = loaded
        else:
            had_manifest = loaded is not None
            self.manifest = _h3_cache_empty_manifest(self.base_key)
            if self.write_enabled:
                self._write_manifest(self.manifest)
                removed = 0
                # KursatAs 2026-08-24: Cache-v2 is a clean break. Remove only
                # known legacy/orphan artifacts inside this resolved cache dir.
                for entry in os.scandir(self.cache_dir):
                    name = entry.name
                    legacy_name = (
                        name.startswith("prefix_")
                        and (name.endswith(".pt") or name.endswith(".pt.tmp")))
                    orphan_v2 = (
                        name.startswith("shot_")
                        and (name.endswith(".safetensors")
                             or name.endswith(".safetensors.tmp")))
                    if not entry.is_file() or not (legacy_name or orphan_v2):
                        continue
                    try:
                        path = os.path.abspath(entry.path)
                        if os.path.commonpath([self.cache_dir, path]) != \
                                self.cache_dir:
                            continue
                        os.remove(path)
                        removed += 1
                    except Exception:
                        continue
                if removed:
                    print("[Multishot-Advance] shot_cache: removed %d legacy "
                          "or orphan cache artifact(s)." % removed, flush=True)
            legacy = any(
                name.endswith(".pt") or name.endswith(".pt.tmp")
                for name in os.listdir(self.cache_dir)
            )
            if had_manifest or legacy:
                print("[Multishot-Advance] shot_cache: legacy or incompatible "
                      "cache ignored; cache-v2 starts from clip 1.", flush=True)
                _h3_info(
                    "Legacy or incompatible project cache was ignored; "
                    "cache-v2 will rebuild it from clip 1.",
                    topic="shot_cache", tag="MultishotAdvanceSampler",
                    timeout_ms=5000)
        if self.override_cache_dir:
            limit = (self.total_shots if self.restore_prefix_limit is None
                     else self.restore_prefix_limit)
            print("[Multishot-Advance] project cache-v2: %s | safe prefix %d/%d"
                  % (self.cache_dir, limit, self.total_shots), flush=True)

    def _restore_candidate(self, idx):
        timeline_parts = {field: [] for field in _H3_TIMELINE_FIELDS}
        resume = None
        for shot_index in range(1, int(idx) + 1):
            artifact = _h3_cache_artifact_for(self.manifest, shot_index)
            if artifact is None:
                raise FileNotFoundError("shot %d artifact" % shot_index)
            if str(artifact.get("prefix_key") or "") != \
                    self.prefix_key(shot_index):
                raise ValueError("shot %d prefix key mismatch" % shot_index)
            timeline, candidate_resume = _h3_cache_load_artifact(
                self.cache_dir, artifact, include_resume=shot_index == int(idx))
            if not isinstance(timeline, dict):
                raise ValueError("shot %d timeline is malformed" % shot_index)
            for field in _H3_TIMELINE_FIELDS:
                if field not in timeline:
                    if field in _H3_OPTIONAL_TIMELINE_FIELDS:
                        continue
                    raise ValueError("shot %d is missing %s"
                                     % (shot_index, field))
                timeline_parts[field].append(timeline[field])
            if candidate_resume is not None:
                resume = candidate_resume
        if not isinstance(resume, dict):
            raise ValueError("cache checkpoint has no resume state")
        state = dict(resume)
        state.update(timeline_parts)
        return state

    def restore_prefix(self):
        if self.mode == "rebuild_cache":
            return 0, None

        limit = (self.total_shots if self.restore_prefix_limit is None
                 else self.restore_prefix_limit)
        for idx in range(limit, 0, -1):
            if _h3_cache_artifact_for(self.manifest, idx) is None:
                continue
            try:
                state = self._restore_candidate(idx)
                resume_msg = (
                    "no sampling needed; assembling cached clips."
                    if idx >= self.total_shots else
                    "rendering starts at clip %d." % (idx + 1))
                print("[Multishot-Advance] shot_cache HIT: restored "
                      "%d/%d completed shot(s) from cache-v2; %s"
                      % (idx, self.total_shots, resume_msg), flush=True)
                _h3_info(
                    "Shot cache restored %d/%d clip(s); %s"
                    % (idx, self.total_shots, resume_msg),
                    topic="memory_sampler", tag="MultishotAdvanceSampler",
                    timeout_ms=4000)
                return int(idx), state
            except Exception as exc:
                print("[Multishot-Advance] shot_cache: ignored invalid v2 "
                      "prefix %d (%s)" % (idx, exc), flush=True)

        print("[Multishot-Advance] shot_cache: no compatible cache-v2 prefix "
              "found; rendering from clip 1.", flush=True)
        _h3_info(
            "Shot cache: no compatible cache-v2 prefix found; rendering from "
            "clip 1.", topic="shot_cache", tag="MultishotAdvanceSampler",
            timeout_ms=4000)
        return 0, None

    def _save_prefix_v2(self, idx, state):
        if not self.write_enabled:
            return None

        from safetensors import safe_open
        from safetensors.torch import save_file

        idx = int(idx)
        timeline = {}
        for field in _H3_TIMELINE_FIELDS:
            values = list(state.get(field) or [])
            if len(values) < idx:
                if field in _H3_OPTIONAL_TIMELINE_FIELDS and not values:
                    continue
                raise ValueError("cache state is missing %s for shot %d"
                                 % (field, idx))
            timeline[field] = values[idx - 1]
        resume = {
            key: value for key, value in state.items()
            if key not in _H3_TIMELINE_FIELDS
        }
        trees, tensors = _h3_cache_tree_pack({
            "timeline": timeline,
            "resume": resume,
        })
        if not tensors:
            import torch
            tensors["__empty__"] = torch.empty(0, dtype=torch.uint8)

        path = None
        descriptor, tmp = _tempfile.mkstemp(
            prefix=".cache_v2_shot_%03d_" % idx,
            suffix=".safetensors.tmp", dir=self.cache_dir)
        os.close(descriptor)
        old_artifacts = [
            item for item in (self.manifest or {}).get("artifacts", [])
            if _h3_cache_artifact_index(item) >= idx
        ]
        kept = [
            dict(item) for item in (self.manifest or {}).get("artifacts", [])
            if _h3_cache_artifact_index(item) < idx
        ]
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            save_file(tensors, tmp, metadata={
                "format": _H3_CACHE_FORMAT,
                "version": str(_H3_SHOT_CACHE_VERSION),
                "shot_index": str(idx),
            })
            with safe_open(tmp, framework="pt", device="cpu") as handle:
                available = set(handle.keys())
                if any(key not in available for key in tensors):
                    raise ValueError("written cache artifact is incomplete")
            byte_size = int(os.path.getsize(tmp))
            sha256 = _h3_cache_sha256_file(tmp)
            # KursatAs 2026-08-24: Content-addressed artifact names preserve
            # the last committed cache if publishing the new manifest fails.
            path = self.path(idx, sha256)
            os.replace(tmp, path)

            artifact = {
                "shot_index": idx,
                "prefix_key": self.prefix_key(idx),
                "filename": os.path.basename(path),
                "byte_size": byte_size,
                "sha256": sha256,
                "frame_count": int(getattr(timeline["frames_parts"],
                                           "shape", [0])[0]),
                "audio_samples": int(getattr(timeline["audio_parts"],
                                             "shape", [0])[-1]),
                "sample_rate": int(resume.get("sr") or 0),
                "trees": trees,
                "updated_at": _datetime.datetime.now().astimezone().isoformat(
                    timespec="seconds"),
            }
            updated = dict(self.manifest)
            updated["artifacts"] = kept + [artifact]
            self._write_manifest(updated)

            for old in old_artifacts:
                try:
                    old_path = _h3_cache_safe_child(
                        self.cache_dir, old.get("filename"))
                    if old_path != path and os.path.isfile(old_path):
                        os.remove(old_path)
                except Exception:
                    continue
            print("[Multishot-Advance] shot_cache: stored cache-v2 shot "
                  "%d/%d -> %s" % (idx, self.total_shots,
                                     os.path.basename(path)), flush=True)
            return path
        except Exception as exc:
            self.write_enabled = False
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            print("[Multishot-Advance] shot_cache disabled: could not write "
                  "cache-v2 shot %d (%s)" % (idx, exc), flush=True)
            return None

    def save_prefix(self, idx, state):
        if not self.write_enabled:
            return None
        try:
            return self._save_prefix_v2(idx, state)
        except Exception as exc:
            # KursatAs 2026-08-24: Cache serialization is recoverable; a cache
            # writer problem must never discard an otherwise completed render.
            self.write_enabled = False
            print("[Multishot-Advance] shot_cache disabled: cache-v2 could not "
                  "serialize shot %s (%s)" % (idx, exc), flush=True)
            _h3_info(
                "Shot cache was disabled after a cache-v2 serialization error; "
                "the render continues normally.",
                topic="shot_cache", tag="MultishotAdvanceSampler",
                timeout_ms=5000)
            return None
