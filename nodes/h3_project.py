# -*- coding: utf-8 -*-
"""Project manifest node for H3 Multishot Advance."""

import datetime as _datetime
import hashlib as _hashlib
import json as _json
import os as _os
import re as _re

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


_MULTISHOT_ADVANCE_PROJECT_VERSION = 2
_MULTISHOT_ADVANCE_PROJECT_TYPE = "MULTISHOT_ADVANCE_PROJECT"
_H3_PROJECT_PICKER_MANUAL = "(manual / new project_name)"
_H3_PROJECT_SLUG_LIMIT = 96
_H3_PROJECT_SLUG_HASH_LENGTH = 12


def _h3_project_root():
    try:
        import folder_paths
        base = folder_paths.get_user_directory()
    except Exception:
        base = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    # KursatAs 2026-08-19: keep Advance project manifests under a
    # package-specific user folder instead of the generic legacy H3 name.
    return _os.path.abspath(_os.path.join(base,
                                          "multishot_advance_projects"))


def _h3_project_identity_name(project_name):
    name = str(project_name or "").strip()
    if not name:
        name = "Untitled_Project"
    return name


def _h3_project_slug(project_name):
    identity = _h3_project_identity_name(project_name)
    readable = _re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", identity)
    readable = _re.sub(r"\s+", "_", readable).strip(" ._")
    if not readable:
        readable = "Untitled_Project"
    digest = _hashlib.sha256(
        identity.encode("utf-8", "replace")).hexdigest()[
            :_H3_PROJECT_SLUG_HASH_LENGTH]
    readable_limit = max(
        1, _H3_PROJECT_SLUG_LIMIT - _H3_PROJECT_SLUG_HASH_LENGTH - 2)
    return "%s--%s" % (readable[:readable_limit], digest)


def _h3_project_manifest_identity_error(manifest, project_name,
                                        project_slug=None):
    if not isinstance(manifest, dict):
        return "project.json does not contain a valid project manifest"
    expected_name = _h3_project_identity_name(project_name)
    expected_slug = str(project_slug or _h3_project_slug(expected_name))
    actual_name = str(manifest.get("project_name") or "").strip()
    actual_slug = str(manifest.get("project_slug") or "").strip()
    if actual_name != expected_name:
        return (
            "project folder identity mismatch: requested %r but project.json "
            "belongs to %r" % (expected_name, actual_name or "(missing)"))
    if actual_slug != expected_slug:
        return (
            "project slug identity mismatch: expected %r but project.json "
            "declares %r" % (expected_slug, actual_slug or "(missing)"))
    return ""


def _h3_project_warn_identity(message):
    message = str(message or "project manifest identity mismatch")
    print("[Multishot-Advance] WARNING: " + message, flush=True)
    _h3_warning(
        message,
        title="Multishot Advance: project identity protected",
        tag="H3Project:manifest-identity-conflict")


def _h3_project_picker_names():
    names = []
    root = _h3_project_root()
    try:
        entries = sorted(_os.listdir(root), key=lambda x: x.casefold())
    except Exception:
        entries = []
    for entry in entries:
        path = _os.path.join(root, entry)
        if not _os.path.isdir(path):
            continue
        manifest, _read_error = _h3_project_read_manifest(
            _h3_project_manifest_path(path))
        if isinstance(manifest, dict):
            name = str(manifest.get("project_name") or "").strip()
            expected_slug = _h3_project_slug(name) if name else ""
            if (not name or entry != expected_slug or
                    _h3_project_manifest_identity_error(
                        manifest, name, expected_slug)):
                continue
        else:
            continue
        if name and name not in names:
            names.append(name)
    return [_H3_PROJECT_PICKER_MANUAL] + names


def _h3_project_picker_value(value):
    value = str(value or "").strip()
    if not value or value == _H3_PROJECT_PICKER_MANUAL:
        return ""
    return value


def _h3_project_resolve_name(project_name, project_picker,
                             project_name_override=""):
    """Resolve explicit project names without trusting a stale picker."""
    typed_name = str(project_name or "").strip()
    picked_name = _h3_project_picker_value(project_picker)
    override_name = str(project_name_override or "").strip()

    # KursatAs 2026-08-24: A connected name is explicit runtime intent and must
    # never be redirected by a picker value persisted from an earlier project.
    if override_name:
        return (override_name, "project_name_override",
                bool(picked_name and picked_name != override_name))

    # KursatAs 2026-08-24: A different typed name is the normal new-project
    # path. Preserve it and treat the persisted picker as inactive state.
    if picked_name and (not typed_name or picked_name == typed_name):
        return picked_name, "project_picker", False
    return (typed_name, "project_name",
            bool(picked_name and typed_name and picked_name != typed_name))


def _h3_project_sha256_text(text):
    return _hashlib.sha256(
        str(text or "").encode("utf-8", "replace")).hexdigest()


def _h3_project_parse_script(script):
    try:
        from .h3_multishot_sampler import _parse_script
    except Exception:
        try:
            from h3_multishot_sampler import _parse_script
        except Exception:
            _parse_script = None

    if _parse_script is not None:
        return [str(x) for x in _parse_script(script)]

    text = str(script or "").strip()
    if not text:
        return [""]
    time_first_shot = bool(_re.match(
        r'^\[\s*\d{1,2}:\d{2}(?:\.\d{1,3})?\s*[-\u2013\u2014]',
        text,
        _re.IGNORECASE,
    ))
    json_array = not time_first_shot and bool(_re.match(
        r'^\[\s*(?:["{\[]|]|-?\d|true\b|false\b|null\b)',
        text,
        _re.IGNORECASE,
    ))
    data = None
    # KursatAs 2026-08-24: Project's local fallback must distinguish H3
    # `[Shot N]`/timeline headings from real JSON arrays just like the sampler.
    if text.startswith("{") or json_array:
        try:
            data = _json.loads(text)
        except _json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            prompts = data.get("prompts")
            if isinstance(prompts, list):
                return [str(x) for x in prompts] or [text]
        if isinstance(data, list):
            return [str(x) for x in data] or [text]
    return [b.strip().replace('\\"', '"')
            for b in _re.split(r"(?m)^---\s*$", text) if b.strip()] or [text]


def _h3_project_prepare_shots(script, shot_count=0):
    shots = _h3_project_parse_script(script)
    try:
        n = int(shot_count)
    except Exception:
        n = 0
    if n <= 0:
        return shots
    if len(shots) > n:
        return shots[:n]
    # KursatAs 2026-08-19: mirror sampler shot_count semantics exactly:
    # a short script repeats the last prompt, so the project manifest must
    # track the same logical shot list that will be cached by the sampler.
    while len(shots) < n:
        shots.append(shots[-1] if shots else "")
    return shots


def _h3_project_int(value, fallback=0):
    try:
        return int(value)
    except Exception:
        return int(fallback)


def _h3_project_manifest_path(project_dir):
    return _os.path.join(project_dir, "project.json")


def _h3_project_cache_dir(project_dir):
    return _os.path.join(project_dir, "cache")


def _h3_project_read_manifest(path):
    if not _os.path.isfile(path):
        return None, None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return _json.load(fh), None
    except Exception as exc:
        return None, str(exc)


def _h3_project_write_manifest(path, manifest):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        _json.dump(manifest, fh, ensure_ascii=False, indent=2,
                   sort_keys=True)
        fh.write("\n")
    _os.replace(tmp, path)


def _h3_project_first_changed_shot(previous_hashes, current_hashes):
    prev = list(previous_hashes or [])
    curr = list(current_hashes or [])
    for idx in range(min(len(prev), len(curr))):
        if prev[idx] != curr[idx]:
            return idx + 1
    if len(prev) != len(curr):
        return min(len(prev), len(curr)) + 1
    return None


def _h3_project_shots_from_manifest(manifest):
    shots = []
    for item in (manifest or {}).get("shots", []):
        if isinstance(item, dict):
            shots.append(str(item.get("prompt", "")))
    return shots


def _h3_project_script_from_shots(shots):
    return "\n\n---\n\n".join(str(shot or "") for shot in shots)


def _h3_project_apply_shot_override(shots, shot_index, override_prompt,
                                    enabled):
    if not enabled:
        return list(shots), False, ""
    idx = _h3_project_int(shot_index, 0)
    if idx <= 0:
        return list(shots), False, "override enabled but shot index is 0"
    if idx > len(shots):
        return (
            list(shots),
            False,
            "override shot %d skipped; project has %d shot(s)"
            % (idx, len(shots)),
        )
    out = list(shots)
    out[idx - 1] = str(override_prompt or "")
    return out, True, "override applied to shot %d" % idx


def _h3_project_relpath(path, root):
    try:
        rel = _os.path.relpath(path, root)
    except Exception:
        return str(path)
    if rel.startswith(".."):
        return str(path)
    return rel.replace("\\", "/")


def _h3_project_prefix_index(item):
    try:
        return int(item.get("shot_index", 0))
    except Exception:
        return 0


def _h3_project_prefix_disk_path(item, project_dir):
    path = str(item.get("path") or "")
    if not path:
        filename = str(item.get("filename") or "")
        if filename:
            path = _os.path.join("cache", filename)
    if not path:
        return None
    if _os.path.isabs(path):
        return _os.path.abspath(path)
    return _os.path.abspath(_os.path.join(project_dir, path.replace(
        "/", _os.sep)))


def _h3_project_preserved_prefixes(previous, safe_prefix_shots,
                                  project_dir=None):
    cache = (previous or {}).get("cache") or {}
    if cache.get("kind") != "shot_artifacts_v2":
        # KursatAs 2026-08-24: Legacy pickle prefixes are intentionally not
        # carried into the safe, selectively readable cache-v2 project state.
        return [], len(cache.get("prefixes") or [])
    prefixes = cache.get("prefixes") or []
    kept = []
    missing = 0
    for item in prefixes:
        if not isinstance(item, dict):
            continue
        idx = _h3_project_prefix_index(item)
        if 0 < idx <= int(safe_prefix_shots):
            if project_dir:
                # KursatAs 2026-08-19: Project metadata must not claim a
                # prefix is available after its cache artifact was deleted.
                path = _h3_project_prefix_disk_path(item, project_dir)
                if path and not _os.path.isfile(path):
                    missing += 1
                    continue
            kept.append(dict(item))
    kept.sort(key=_h3_project_prefix_index)
    return kept, missing


def _h3_project_last_prefix(prefixes):
    return max([_h3_project_prefix_index(item) for item in prefixes] or [0])


def _h3_project_cache_summary(prefixes, shot_count, first_changed_shot,
                              dirty_reason=None):
    shot_count = int(shot_count or 0)
    last_prefix = min(_h3_project_last_prefix(prefixes), shot_count)
    if first_changed_shot is not None:
        render_state = "dirty"
        needs_render_from = int(first_changed_shot)
    elif shot_count <= 0:
        render_state = "empty"
        needs_render_from = None
    elif last_prefix >= shot_count:
        render_state = "complete"
        needs_render_from = None
    elif last_prefix > 0:
        render_state = "partial"
        needs_render_from = last_prefix + 1
    else:
        render_state = "empty"
        needs_render_from = 1
    return {
        "render_state": render_state,
        "cached_prefix_shots": int(last_prefix),
        "total_shots": int(shot_count),
        "needs_render_from": needs_render_from,
        "dirty_reason": (
            str(dirty_reason or "") if render_state == "dirty" else ""),
    }


def _h3_project_make_manifest(project_name, project_slug, source_script_text,
                              script_text,
                              shots, shot_hashes, script_hash,
                              requested_shot_count, safe_prefix_shots,
                              first_changed_shot, mode, dirty_reason="",
                              prefixes=None, previous=None,
                              prompt_builder_state=None):
    now = _datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    prefixes = list(prefixes or [])
    previous = previous if isinstance(previous, dict) else {}
    summary = _h3_project_cache_summary(
        prefixes, len(shots), first_changed_shot, dirty_reason)
    manifest = {
        "type": _MULTISHOT_ADVANCE_PROJECT_TYPE,
        "version": _MULTISHOT_ADVANCE_PROJECT_VERSION,
        "project_name": str(project_name or ""),
        "project_slug": str(project_slug or ""),
        # KursatAs 2026-08-19: rebuilding the editable manifest must
        # not reset project identity/history every time the node executes.
        "created_at": str(previous.get("created_at") or now),
        "updated_at": now,
        "mode": str(mode or "load_or_create"),
        # KursatAs 2026-08-19: project files store editable render
        # state only; completed mp4 outputs intentionally stay outside.
        "outputs_are_not_archived": True,
        # KursatAs 2026-08-19: project loading must not require the
        # workflow string input to still contain the old script tomorrow.
        "script_text": str(script_text or ""),
        # KursatAs 2026-08-19: keep the user's original text separately;
        # script_text is the expanded effective script that should drive the
        # sampler and exactly match shot_count_out.
        "source_script_text": str(source_script_text or ""),
        "script_hash": script_hash,
        # KursatAs 2026-08-19: store the requested sampler shot_count
        # separately from the effective shot list so a named project can be
        # reopened with an empty script input and still restore repeated shots.
        "requested_shot_count": int(requested_shot_count),
        "effective_shot_count": len(shots),
        "shot_count": len(shots),
        "shots": [
            {"index": idx + 1, "hash": shot_hashes[idx], "prompt": shots[idx]}
            for idx in range(len(shots))
        ],
        "cache": {
            "kind": "shot_artifacts_v2",
            "format_version": 2,
            "directory": "cache",
            "safe_prefix_shots": int(safe_prefix_shots),
            "first_changed_shot": first_changed_shot,
            # KursatAs 2026-08-23: Summarize reusable state without reading blobs.
            "render_state": summary["render_state"],
            # KursatAs 2026-08-23: Preserve the reason for invalidated state.
            "dirty_reason": summary["dirty_reason"],
            "cached_prefix_shots": summary["cached_prefix_shots"],
            "total_shots": summary["total_shots"],
            "needs_render_from": summary["needs_render_from"],
            "last_completed_prefix": summary["cached_prefix_shots"],
            "prefixes": prefixes,
        },
    }
    prompt_builder = _h3_project_prompt_builder_state(prompt_builder_state)
    if prompt_builder is None:
        previous_builder = previous.get("prompt_builder")
        if isinstance(previous_builder, dict):
            prompt_builder = dict(previous_builder)
    if isinstance(prompt_builder, dict):
        manifest["prompt_builder"] = prompt_builder
    sampler = previous.get("sampler")
    if isinstance(sampler, dict):
        # KursatAs 2026-08-19: Project node runs before the sampler in
        # the graph; preserving the last sampler block avoids erasing useful
        # render-config metadata simply because the project was reopened.
        manifest["sampler"] = dict(sampler)
    return manifest


def h3_advance_project_active(project):
    return (
        isinstance(project, dict)
        and project.get("type") == _MULTISHOT_ADVANCE_PROJECT_TYPE
        and project.get("project_dir")
        and not project.get("identity_error")
    )


def h3_advance_project_record_prefix(project, shot_index, total_shots,
                                     base_key, prefix_key, prefix_path):
    if not h3_advance_project_active(project):
        return False
    if str(project.get("mode") or "") == "read_only":
        return False

    manifest_path = project.get("manifest_path")
    project_dir = project.get("project_dir")
    if not manifest_path or not project_dir or not prefix_path:
        return False

    manifest, _read_error = _h3_project_read_manifest(manifest_path)
    if manifest is None:
        manifest = dict(project.get("manifest") or {})
    if not manifest:
        return False
    identity_error = _h3_project_manifest_identity_error(
        manifest, project.get("name"), project.get("slug"))
    if identity_error:
        project["identity_error"] = identity_error
        project["safe_prefix_shots"] = 0
        _h3_project_warn_identity(identity_error)
        return False

    idx = int(shot_index)
    now = _datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    cache = manifest.setdefault("cache", {})
    prefixes = [
        dict(item)
        for item in cache.get("prefixes", [])
        if isinstance(item, dict) and _h3_project_prefix_index(item) < idx
    ]
    prefixes.append({
        "shot_index": idx,
        "total_shots": int(total_shots),
        "filename": _os.path.basename(prefix_path),
        "path": _h3_project_relpath(prefix_path, project_dir),
        "base_key": str(base_key or ""),
        "prefix_key": str(prefix_key or ""),
        "updated_at": now,
    })
    prefixes.sort(key=_h3_project_prefix_index)

    cache["kind"] = "shot_artifacts_v2"
    cache["format_version"] = 2
    cache["directory"] = "cache"
    cache["prefixes"] = prefixes
    summary = _h3_project_cache_summary(prefixes, int(total_shots), None)
    cache["render_state"] = summary["render_state"]
    cache["dirty_reason"] = summary["dirty_reason"]
    cache["cached_prefix_shots"] = summary["cached_prefix_shots"]
    cache["total_shots"] = summary["total_shots"]
    cache["needs_render_from"] = summary["needs_render_from"]
    cache["safe_prefix_shots"] = summary["cached_prefix_shots"]
    cache["first_changed_shot"] = None
    cache["last_completed_prefix"] = summary["cached_prefix_shots"]
    cache["last_prefix_updated_at"] = now
    manifest["updated_at"] = now

    _h3_project_write_manifest(manifest_path, manifest)
    project["manifest"] = manifest
    project["render_state"] = cache["render_state"]
    project["cached_prefix_shots"] = cache["cached_prefix_shots"]
    project["needs_render_from"] = cache["needs_render_from"]
    # KursatAs 2026-08-24: Advance the live restore boundary with every
    # committed artifact so a repeated Run can reuse it in the same session.
    project["safe_prefix_shots"] = cache["safe_prefix_shots"]
    project["first_changed_shot"] = None
    return True


def h3_advance_project_refresh_runtime(project):
    """Refresh a cached Project node output from its current disk manifest."""
    if not h3_advance_project_active(project):
        return False

    manifest_path = str(project.get("manifest_path") or "")
    project_dir = str(project.get("project_dir") or "")
    manifest, read_error = _h3_project_read_manifest(manifest_path)
    if manifest is None or read_error:
        project["safe_prefix_shots"] = 0
        project["runtime_refresh_error"] = (
            read_error or "project manifest is unavailable")
        print("[Multishot-Advance] project runtime refresh: cache restore "
              "disabled (%s)." % project["runtime_refresh_error"], flush=True)
        return False

    identity_error = _h3_project_manifest_identity_error(
        manifest, project.get("name"), project.get("slug"))
    if identity_error:
        project["safe_prefix_shots"] = 0
        project["runtime_refresh_error"] = identity_error
        project["identity_error"] = identity_error
        _h3_project_warn_identity(identity_error)
        return False

    current_hashes = [str(value) for value in project.get("shot_hashes") or []]
    if not current_hashes:
        current_hashes = [
            _h3_project_sha256_text(prompt)
            for prompt in project.get("shot_prompts") or []
        ]
    manifest_hashes = [
        str(item.get("hash") or "")
        for item in manifest.get("shots") or []
        if isinstance(item, dict)
    ]
    first_changed = _h3_project_first_changed_shot(
        manifest_hashes, current_hashes)
    prompt_safe = (
        len(current_hashes) if first_changed is None
        else max(0, int(first_changed) - 1)
    )
    prefixes, missing = _h3_project_preserved_prefixes(
        manifest, prompt_safe, project_dir)
    restorable = min(prompt_safe, _h3_project_last_prefix(prefixes))
    summary = _h3_project_cache_summary(
        prefixes, len(current_hashes), first_changed,
        "prompt_changed" if first_changed is not None else "")
    previous_safe = int(project.get("safe_prefix_shots") or 0)

    # KursatAs 2026-08-24: Disk is the cross-run source of truth. The refresh
    # remains conservative when prompts changed or artifacts disappeared.
    project["manifest"] = manifest
    project["safe_prefix_shots"] = restorable
    project["first_changed_shot"] = first_changed
    project["cached_prefix_shots"] = summary["cached_prefix_shots"]
    project["render_state"] = summary["render_state"]
    project["needs_render_from"] = summary["needs_render_from"]
    project["missing_prefix_files"] = int(missing)
    project["runtime_refresh_error"] = ""
    project["sampler_base_key"] = str(
        ((manifest.get("sampler") or {}).get("base_key") or ""))
    if previous_safe != restorable:
        print("[Multishot-Advance] project runtime refresh: safe prefix "
              "%d -> %d/%d from project.json."
              % (previous_safe, restorable, len(current_hashes)), flush=True)
    return True


def _h3_project_runtime_revision(project_name):
    project_name = _h3_project_identity_name(project_name)
    slug = _h3_project_slug(project_name)
    project_dir = _os.path.join(_h3_project_root(), slug)
    manifest, read_error = _h3_project_read_manifest(
        _h3_project_manifest_path(project_dir))
    if manifest is None:
        return _h3_project_sha256_text(
            "%s:%s" % (slug, read_error or "missing"))
    identity_error = _h3_project_manifest_identity_error(
        manifest, project_name, slug)
    if identity_error:
        return _h3_project_sha256_text(
            "%s:identity:%s" % (slug, identity_error))
    cache = manifest.get("cache") or {}
    sampler = manifest.get("sampler") or {}
    semantic_state = {
        "version": manifest.get("version"),
        "project_slug": manifest.get("project_slug", slug),
        "script_hash": manifest.get("script_hash", ""),
        "shot_hashes": [
            str(item.get("hash") or "")
            for item in manifest.get("shots") or []
            if isinstance(item, dict)
        ],
        "cache": {
            "kind": cache.get("kind"),
            "format_version": cache.get("format_version"),
            "safe_prefix_shots": cache.get("safe_prefix_shots", 0),
            "cached_prefix_shots": cache.get("cached_prefix_shots", 0),
            "needs_render_from": cache.get("needs_render_from"),
            "prefixes": [
                {
                    "shot_index": item.get("shot_index"),
                    "prefix_key": item.get("prefix_key"),
                    "filename": item.get("filename"),
                    "base_key": item.get("base_key"),
                }
                for item in cache.get("prefixes") or []
                if isinstance(item, dict)
            ],
        },
        "sampler_base_key": sampler.get("base_key", ""),
    }
    return _h3_project_sha256_text(_json.dumps(
        semantic_state, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")))


def _h3_project_jsonable(value):
    if isinstance(value, dict):
        return {str(k): _h3_project_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_h3_project_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _h3_project_prompt_builder_state(value):
    if not isinstance(value, dict):
        return None
    state = _h3_project_jsonable(value)
    if not isinstance(state, dict):
        return None
    state.setdefault("type", "MULTISHOT_ADVANCE_PROMPT_BUILDER_STATE")
    state.setdefault("version", 1)
    return state


def h3_advance_project_record_sampler_config(project, base_key, cache_base):
    if not h3_advance_project_active(project):
        return False
    if str(project.get("mode") or "") == "read_only":
        return False

    manifest_path = project.get("manifest_path")
    if not manifest_path:
        return False
    manifest, _read_error = _h3_project_read_manifest(manifest_path)
    if manifest is None:
        manifest = dict(project.get("manifest") or {})
    if not manifest:
        return False
    identity_error = _h3_project_manifest_identity_error(
        manifest, project.get("name"), project.get("slug"))
    if identity_error:
        project["identity_error"] = identity_error
        project["safe_prefix_shots"] = 0
        _h3_project_warn_identity(identity_error)
        return False

    now = _datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    previous_base_key = str(
        ((manifest.get("sampler") or {}).get("base_key") or ""))
    base_key = str(base_key or "")
    base_changed = bool(previous_base_key and previous_base_key != base_key)
    if base_changed:
        # KursatAs 2026-08-23: Drop metadata for incompatible render prefixes.
        cache = manifest.setdefault("cache", {})
        cache["prefixes"] = []
        cache["last_completed_prefix"] = 0
        cache["cached_prefix_shots"] = 0
        cache["first_changed_shot"] = 1
        cache["safe_prefix_shots"] = 0
        cache["render_state"] = "dirty"
        cache["dirty_reason"] = "sampler_base_changed"
        cache["needs_render_from"] = 1
        cache["invalidated_by_sampler_base_change"] = {
            "previous_base_key": previous_base_key,
            "new_base_key": base_key,
            "updated_at": now,
        }
    # KursatAs 2026-08-24: Record the exact sampler identity while cache-v2's
    # verified artifact manifest remains the render-state source of truth.
    manifest["sampler"] = {
        "base_key": base_key,
        "configured_at": now,
        "cache_base": _h3_project_jsonable(cache_base),
    }
    manifest["updated_at"] = now
    _h3_project_write_manifest(manifest_path, manifest)
    project["manifest"] = manifest
    project["sampler_base_key"] = base_key
    project["sampler_base_changed"] = base_changed
    if base_changed:
        project["cached_prefix_shots"] = 0
        project["safe_prefix_shots"] = 0
    return True


class MultishotAdvanceProject:
    """Create or load a reusable Multishot Advance project manifest."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "project_name": ("STRING", {
                "default": "My_MultiShot_Advance_Project",
                "tooltip": "Project folder name under ComfyUI/user/"
                           "multishot_advance_projects. The name is "
                           "sanitized and receives a stable identity suffix."
            }),
            "project_picker": (_h3_project_picker_names(), {
                "default": _H3_PROJECT_PICKER_MANUAL,
                "tooltip": "Existing project folders under ComfyUI/user/"
                           "multishot_advance_projects. Select one to load "
                           "it without typing the project name. Leave manual "
                           "to create/use the project_name text field."
            }),
            "mode": (["load_or_create", "read_only", "rebuild_project"], {
                "default": "load_or_create",
                "tooltip": "load_or_create writes project.json; read_only "
                           "only reports; rebuild_project marks all current "
                           "shots dirty for the future project-aware sampler."
            }),
            "shot_count": ("INT", {
                "default": 0, "min": 0, "max": 100, "step": 1,
                "tooltip": "Match the sampler's shot_count. 0 = use script "
                           "shot count. If greater than the script, the last "
                           "prompt is repeated exactly like the sampler."
            }),
            "apply_shot_override": ("BOOLEAN", {
                "default": False,
                "tooltip": "Enable replacing one effective shot prompt before "
                           "the project computes hashes/cache invalidation."
            }),
            "override_shot_index": ("INT", {
                "default": 0, "min": 0, "max": 100, "step": 1,
                "tooltip": "1-based shot number to replace when "
                           "apply_shot_override is enabled. 0 = disabled."
            }),
            # KursatAs 2026-08-22: keep all Project setup widgets above the
            # multiline script, with the override editor as the final widget.
            "script": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Shot script. Plain text shots can be separated "
                           "with --- lines; JSON prompt lists are also "
                           "accepted like the sampler."
            }),
            "override_prompt": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Replacement prompt for override_shot_index. "
                           "The edited effective script becomes the project "
                           "script so it can be reopened later."
            }),
        }, "optional": {
            "prompt_builder_state": ("MULTISHOT_ADVANCE_PROMPT_BUILDER_STATE", {
                "tooltip": "Optional structured state from Multishot Advance "
                           "Prompt Builder. Stored in project.json so "
                           "reopening the project can restore the builder's "
                           "editable fields."
            }),
            "project_name_override": ("STRING", {
                "forceInput": True,
                "tooltip": "Optional STRING project name from Multishot "
                           "Advance Prompt Builder.project_name_out. If "
                           "connected, it overrides the project_name widget."
            }),
        }}

    RETURN_TYPES = ("MULTISHOT_ADVANCE_PROJECT", "STRING", "INT", "STRING")
    RETURN_NAMES = ("project", "script_out", "shot_count_out", "report")
    FUNCTION = "build"
    CATEGORY = "conditioning/minimax"

    @classmethod
    def VALIDATE_INPUTS(cls, project_picker):
        return True

    @classmethod
    def IS_CHANGED(cls, project_name, project_picker=_H3_PROJECT_PICKER_MANUAL,
                   project_name_override="", **_kwargs):
        effective_name, _source, _picker_was_ignored = (
            _h3_project_resolve_name(
                project_name, project_picker, project_name_override))
        # KursatAs 2026-08-24: Re-execute only when reusable project state
        # changes; timestamps alone must not invalidate an unchanged project.
        return _h3_project_runtime_revision(effective_name)

    def build(self, project_name, script, mode="load_or_create",
              shot_count=0, apply_shot_override=False,
              override_shot_index=0, override_prompt="",
              prompt_builder_state=None, project_name_override="",
              project_picker=_H3_PROJECT_PICKER_MANUAL):
        mode = str(mode or "load_or_create")
        if mode not in ("load_or_create", "read_only", "rebuild_project"):
            mode = "load_or_create"
        picked_project = _h3_project_picker_value(project_picker)
        project_name, project_name_source, project_picker_was_ignored = (
            _h3_project_resolve_name(
                project_name, project_picker, project_name_override))
        project_name = _h3_project_identity_name(project_name)

        slug = _h3_project_slug(project_name)
        root = _h3_project_root()
        project_dir = _os.path.join(root, slug)
        manifest_path = _h3_project_manifest_path(project_dir)
        cache_dir = _h3_project_cache_dir(project_dir)

        previous, read_error = _h3_project_read_manifest(manifest_path)
        identity_error = ""
        if previous is not None and read_error is None:
            identity_error = _h3_project_manifest_identity_error(
                previous, project_name, slug)
            if identity_error:
                _h3_project_warn_identity(
                    identity_error + "; project persistence and cache reuse "
                    "were disabled for this run")
                previous = None
        input_script = str(script or "")
        input_has_script = bool(input_script.strip())
        requested_shot_count = max(0, _h3_project_int(shot_count, 0))
        loaded_shot_count_from_manifest = False
        loaded_script_from_manifest = False

        if (not input_has_script and previous is not None
                and read_error is None):
            shots = _h3_project_shots_from_manifest(previous)
            if shots:
                # KursatAs 2026-08-19: empty script input means "load
                # this named project", not "overwrite the project with one
                # blank shot". This is the actual reopen-next-day path.
                input_script = str(previous.get("script_text")
                                   or previous.get("source_script_text")
                                   or _h3_project_script_from_shots(shots))
                if requested_shot_count <= 0:
                    requested_shot_count = max(
                        0, _h3_project_int(
                            previous.get("requested_shot_count",
                                         previous.get("shot_count", 0)), 0))
                    loaded_shot_count_from_manifest = (
                        requested_shot_count > 0)
                loaded_script_from_manifest = True

        parsed_shots = _h3_project_parse_script(input_script)
        count_truncated = bool(
            requested_shot_count
            and len(parsed_shots) > requested_shot_count)
        shots = _h3_project_prepare_shots(input_script, requested_shot_count)
        if count_truncated:
            msg = (
                "Project '%s' received %d non-empty clip blocks while "
                "shot_count is %d. Only the first %d clips will render; the "
                "remaining prompt blocks stay in project source state."
                % (project_name, len(parsed_shots), requested_shot_count,
                   len(shots)))
            print("[Multishot-Advance] WARNING: " + msg, flush=True)
            _h3_warning(
                msg, title="H3 Project shot count limit",
                tag="H3Project:shot-count-limit")
        # KursatAs 2026-08-19: apply shot override before hashes are
        # computed. Otherwise a separate editor node could change the script
        # after Project has already decided which prefix cache is safe.
        shots, override_applied, override_report = (
            _h3_project_apply_shot_override(
                shots, override_shot_index, override_prompt,
                bool(apply_shot_override)))
        shot_hashes = [_h3_project_sha256_text(shot) for shot in shots]
        source_script_text = str(input_script or "")
        script_text = _h3_project_script_from_shots(shots)
        if override_applied:
            # KursatAs 2026-08-23: Persist the edited effective script so shot
            # overrides survive project reopen.
            source_script_text = script_text
        script_hash = _h3_project_sha256_text(script_text)
        effective_shot_count = len(shots)

        previous_hashes = [
            str(item.get("hash", ""))
            for item in (previous or {}).get("shots", [])
            if isinstance(item, dict)
        ]
        previous_requested_shot_count = _h3_project_int(
            (previous or {}).get("requested_shot_count",
                                 (previous or {}).get("shot_count", 0)), 0)

        first_changed = _h3_project_first_changed_shot(
            previous_hashes, shot_hashes)
        dirty_reason = ""
        if previous is None and read_error is None:
            first_changed = 1 if shot_hashes else None
            dirty_reason = "new_project" if shot_hashes else ""
        elif first_changed is not None:
            if previous_requested_shot_count != requested_shot_count:
                dirty_reason = "shot_count_changed"
            elif override_applied:
                dirty_reason = "shot_override"
            else:
                dirty_reason = "prompt_changed"
        if mode == "rebuild_project" and shot_hashes:
            first_changed = 1
            dirty_reason = "rebuild_project"

        safe_prefix = len(shot_hashes) if first_changed is None else max(
            0, int(first_changed) - 1)

        preserved_prefixes, missing_prefixes = _h3_project_preserved_prefixes(
            previous, safe_prefix, project_dir)
        prompt_builder_state = _h3_project_prompt_builder_state(
            prompt_builder_state)
        if prompt_builder_state is not None:
            prompt_builder_state["project_name"] = str(project_name or "")
            prompt_builder_state["project_slug"] = slug

        manifest = _h3_project_make_manifest(
            project_name, slug, source_script_text, script_text, shots,
            shot_hashes, script_hash,
            requested_shot_count, safe_prefix, first_changed, mode,
            dirty_reason,
            preserved_prefixes, previous, prompt_builder_state)

        wrote_manifest = False
        write_error = None
        if mode != "read_only":
            if identity_error:
                write_error = identity_error
            elif read_error and mode != "rebuild_project":
                write_error = ("Existing project.json is unreadable; choose "
                               "rebuild_project to replace it. Error: "
                               + read_error)
            else:
                try:
                    _os.makedirs(cache_dir, exist_ok=True)
                    _h3_project_write_manifest(manifest_path, manifest)
                    wrote_manifest = True
                except Exception as exc:
                    write_error = str(exc)

        report_lines = [
            "Multishot Advance Project",
            f"project: {project_name} ({slug})",
            f"project source: {project_name_source}",
            f"mode: {mode}",
            f"shots: {effective_shot_count}",
            f"folder: {project_dir}",
        ]
        # KursatAs 2026-08-24: Keep this normal transition in the report for
        # diagnostics, but never raise a console or UI warning for it.
        if project_picker_was_ignored:
            report_lines.append(
                "project selection: explicit name used; prior picker %r "
                "was ignored"
                % picked_project)
        if identity_error:
            report_lines.append("project identity conflict: " + identity_error)
            report_lines.append(
                "project persistence/cache: disabled for this run")
        elif read_error:
            report_lines.append(f"manifest read error: {read_error}")
        elif previous is None:
            report_lines.append("previous manifest: none")
        else:
            report_lines.append("previous manifest: loaded")
        report_lines.append(
            "script source: %s"
            % ("loaded from project.json" if loaded_script_from_manifest
               else "input"))
        report_lines.append(
            "shot_count source: %s"
            % ("loaded from project.json" if loaded_shot_count_from_manifest
               else "input/default"))
        if count_truncated:
            report_lines.append(
                "shot_count: limited rendering to the first %d of %d clips"
                % (effective_shot_count, len(parsed_shots)))
        if override_report:
            report_lines.append("shot override: " + override_report)

        if first_changed is None:
            report_lines.append(
                f"script unchanged; safe prefix: {safe_prefix}/{len(shots)}")
        else:
            report_lines.append(
                "first changed shot: %d; safe prefix: %d/%d; rerender %d..%d"
                % (first_changed, safe_prefix, len(shots), first_changed,
                   len(shots)))
        if preserved_prefixes:
            report_lines.append(
                "cached prefix metadata: %d/%d"
                % (_h3_project_last_prefix(preserved_prefixes), len(shots)))
        if missing_prefixes:
            report_lines.append(
                "cached prefix metadata: dropped %d missing file(s)"
                % missing_prefixes)
        cache_summary = manifest.get("cache") or {}
        report_lines.append(
            "render state: %s%s" % (
                cache_summary.get("render_state", "unknown"),
                "" if cache_summary.get("needs_render_from") is None
                else "; next render from shot %s"
                % cache_summary.get("needs_render_from")))
        if cache_summary.get("dirty_reason"):
            report_lines.append(
                "dirty reason: %s" % cache_summary.get("dirty_reason"))
        if isinstance((previous or {}).get("sampler"), dict):
            report_lines.append("sampler config: preserved")
        if prompt_builder_state is not None:
            report_lines.append("prompt builder: captured")
        elif isinstance(manifest.get("prompt_builder"), dict):
            report_lines.append("prompt builder: loaded from project.json")

        if wrote_manifest:
            report_lines.append("manifest: written")
        elif mode == "read_only":
            report_lines.append("manifest: read-only, not written")
        elif write_error:
            report_lines.append("manifest write skipped: " + write_error)

        project = {
            "type": _MULTISHOT_ADVANCE_PROJECT_TYPE,
            "version": _MULTISHOT_ADVANCE_PROJECT_VERSION,
            "name": str(project_name or ""),
            "slug": slug,
            "project_name_source": project_name_source,
            "project_picker": (
                str(project_name or "") if project_picker_was_ignored
                else str(project_picker or "")),
            "mode": mode,
            "project_root": root,
            "project_dir": "" if identity_error else project_dir,
            "manifest_path": "" if identity_error else manifest_path,
            "cache_dir": "" if identity_error else cache_dir,
            "requested_project_dir": project_dir,
            "identity_error": identity_error,
            "script_hash": script_hash,
            "script_text": script_text,
            "script_loaded_from_manifest": loaded_script_from_manifest,
            "requested_shot_count": requested_shot_count,
            "shot_count_loaded_from_manifest":
                loaded_shot_count_from_manifest,
            "shot_override_applied": override_applied,
            "shot_override_report": override_report,
            # KursatAs 2026-08-19: expose the effective shot_count so
            # project and sampler cannot silently disagree about repeated or
            # truncated shots.
            "effective_shot_count": effective_shot_count,
            "shot_prompts": list(shots),
            "shot_hashes": list(shot_hashes),
            "previous_shot_hashes": previous_hashes,
            "first_changed_shot": first_changed,
            "safe_prefix_shots": safe_prefix,
            "render_state": (manifest.get("cache") or {}).get(
                "render_state", "unknown"),
            "dirty_reason": (manifest.get("cache") or {}).get(
                "dirty_reason", ""),
            "cached_prefix_shots": (manifest.get("cache") or {}).get(
                "cached_prefix_shots", 0),
            "needs_render_from": (manifest.get("cache") or {}).get(
                "needs_render_from"),
            "missing_prefix_files": int(missing_prefixes),
            "manifest": manifest,
            "prompt_builder_state": (
                manifest.get("prompt_builder")
                if isinstance(manifest.get("prompt_builder"), dict)
                else None),
            "sampler_base_key": str(
                ((manifest.get("sampler") or {}).get("base_key") or "")),
            "manifest_written": wrote_manifest,
            "manifest_error": write_error or read_error or identity_error,
        }
        return {
            "ui": {"h3_project_state": [{
                "project_name": str(project_name or ""),
                "project_slug": slug,
                "project_picker_names": _h3_project_picker_names(),
                "project_name_source": project_name_source,
                "manifest_written": wrote_manifest,
                "identity_conflict": bool(identity_error),
                "project_available": bool(
                    wrote_manifest or (previous is not None and not read_error)),
            }]},
            "result": (project, script_text, effective_shot_count,
                       "\n".join(report_lines)),
        }


NODE_CLASS_MAPPINGS = {"MultishotAdvanceProject": MultishotAdvanceProject}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceProject": "Multishot Advance Project",
}


try:
    from aiohttp import web as _h3_web

    async def _h3_project_manifest_api(request):
        name = str(request.query.get("name") or "").strip()
        if not name:
            return _h3_web.json_response(
                {"ok": False, "error": "missing project name"}, status=400)

        slug = _h3_project_slug(name)
        project_dir = _os.path.join(_h3_project_root(), slug)
        manifest_path = _h3_project_manifest_path(project_dir)
        manifest, read_error = _h3_project_read_manifest(manifest_path)
        if read_error:
            return _h3_web.json_response({
                "ok": False,
                "project_name": name,
                "project_slug": slug,
                "error": read_error,
            }, status=500)
        if manifest is None:
            return _h3_web.json_response({
                "ok": False,
                "project_name": name,
                "project_slug": slug,
                "error": "project not found",
            }, status=404)

        identity_error = _h3_project_manifest_identity_error(
            manifest, name, slug)
        if identity_error:
            return _h3_web.json_response({
                "ok": False,
                "project_name": name,
                "project_slug": slug,
                "identity_conflict": True,
                "error": identity_error,
            }, status=409)

        builder = manifest.get("prompt_builder")
        if not isinstance(builder, dict):
            builder = None
        return _h3_web.json_response({
            "ok": True,
            "project_name": manifest.get("project_name", name),
            "project_slug": manifest.get("project_slug", slug),
            "script_text": manifest.get("script_text", ""),
            "source_script_text": manifest.get("source_script_text", ""),
            "requested_shot_count": manifest.get("requested_shot_count", 0),
            "effective_shot_count": manifest.get("effective_shot_count",
                                                  manifest.get("shot_count", 0)),
            "prompt_builder": builder,
        })

    # KursatAs 2026-08-24: Preflight route ownership before ComfyUI binds the
    # shared table; a duplicate import must not become a late server crash.
    _h3_register_route_group("Project", [
        ("GET", "/h3_multishot_advance/project",
         _h3_project_manifest_api),
    ])
except Exception as _h3_project_route_error:
    _h3_route_warning_once("Project", _h3_project_route_error)
