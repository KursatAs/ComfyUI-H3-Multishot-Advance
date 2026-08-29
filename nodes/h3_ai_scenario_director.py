# -*- coding: utf-8 -*-
"""AI-directed scenario authoring for Multishot Advance prompt fields."""

from __future__ import annotations

import base64
import copy
import importlib
import io
import json
import pathlib
import re
import urllib.error
import urllib.request


_BACKENDS = ["ollama", "lmstudio", "llamacpp"]
_CHAT_MODEL_HINT = "gemma3:12b"
_VISION_MODEL_HINT = "qwen3.5:9b"
_IMAGE_ROLES = [
    "identity_reference",
    "first_frame_anchor",
    "storyboard_reference",
    "identity + first_frame_anchor",
    "last_frame_anchor",
]
_VIDEO_ROLES = [
    "video_structure_reference",
    "appearance_reference",
    "video_edit_source",
    "video_continuation_source",
]
_AUDIO_ROLES = [
    "voice_timbre_reference",
    "ambience_reference",
    "rhythm_reference",
    "audio_full_copy",
    "audio_partial_copy",
]
_PROMPT_OUTPUT_SECTIONS = (
    ("SUBJECT NAME", "subject_name"),
    ("SUBJECT DESCRIPTION", "subject_description"),
    ("RETENTION FOCUS", "retention_focus"),
    ("SECONDARY SUBJECTS", "secondary_subjects"),
    ("GLOBAL PROMPT", "global_prompt"),
    ("STYLE PROMPT", "style_prompt"),
    ("SOUNDSCAPE PROMPT", "soundscape_prompt"),
    ("MUSIC PROMPT", "music_prompt"),
    ("SHOT SCRIPT", "shot_script"),
    ("BUILDER SETTINGS", "builder_settings"),
    ("GENERATION REPORT", "generation_report"),
)
_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "subjects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "source_labels": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": [
                    "index", "name", "description", "source_labels"
                ],
            },
        },
        "retention_focus": {"type": "string"},
        "global_prompt": {"type": "string"},
        "style_prompt": {"type": "string"},
        "soundscape_prompt": {"type": "string"},
        "music_prompt": {"type": "string"},
        "scenes": {"type": "array", "items": {"type": "string"}},
        "generation_notes": {"type": "string"},
    },
    "required": [
        "subjects",
        "retention_focus",
        "global_prompt",
        "style_prompt",
        "soundscape_prompt",
        "music_prompt",
        "scenes",
        "generation_notes",
    ],
}


def _output_schema_for_scene_count(scene_count):
    """Constrain structured generation to the requested scene-array size."""
    count = max(1, min(30, int(scene_count)))
    schema = copy.deepcopy(_OUTPUT_SCHEMA)
    scenes = schema["properties"]["scenes"]
    scenes["minItems"] = count
    scenes["maxItems"] = count
    return schema

_SYSTEM_PROMPT = r"""
You are an expert prompt engineer for MiniMax H3 Ref2VA. Convert the user's
scenario and optional reference library into editable fields that can be pasted
directly into Multishot Advance Prompt Builder.

LANGUAGE CONTRACT - NON-NEGOTIABLE:
- The user may write the scenario, scene briefs, notes, and character details in
  ANY language. Understand them fully and translate their descriptive meaning
  internally.
- Every generated Prompt Builder field must use English prose: subject names and
  descriptions, retention, world continuity, visual style, camera direction,
  actions, soundscape, music, and every non-dialogue part of every scene.
- Spoken dialogue is the exception. DIALOGUE LANGUAGE is independent from the
  English prompt-prose rule. Never change a selected spoken language to English
  merely because the surrounding prompt is English. If Turkish is selected, use
  <d>[Turkish] ...</d>; if Japanese is selected, use <d>[Japanese] ...</d>, etc.
- Preserve user-supplied dialogue verbatim without translating it. When dialogue
  must be invented, write it in DIALOGUE LANGUAGE. If the setting requests auto
  detection, infer the spoken language from the supplied dialogue/scenario and
  preserve it. Literal on-screen text is also preserved verbatim.

This is ALWAYS Ref2VA-style authoring, even when the reference library is empty.
Every reusable visible character, creature, animal, object, or other important
entity must become a numbered <Subject N>. Subjects without media references are
fictional identities invented faithfully from the scenario. Subjects with source
labels must take their observable identity/appearance/motion from those sources.
Never omit fictional subjects merely because no Picture/Video/Audio was supplied.

Reference labels are fixed: images are <Picture N>, videos are <Video N>, audio is
<Audio N>. The supplied reference library explicitly maps identity pictures to
subject indices. Picture 1 mapped to Subject 1 locks Subject 1's identity; another
unreferenced monster is still defined as a distinct fictional Subject 2. Do not
turn source files into extra subjects. A subject may cite several source labels.

Return JSON only and follow the supplied JSON schema. Field rules:

- subjects: ordered from 1 with no gaps, maximum eight. name is a short natural
  label suitable for Prompt Builder subject_name. description is dense English,
  visible identity prose without a '<Subject N> is' prefix. For referenced people,
  preserve literal facial structure, skin, hair, body proportions, wardrobe, and
  distinctive features reported by the vision description. For fictional subjects,
  invent a stable, concrete visual identity from the scenario. source_labels lists
  only labels actually supplying that subject.
- retention_focus: label-free English prose describing what must remain consistent
  across every generated clip, suitable for Prompt Builder retention_focus.
- global_prompt: shared world, location, spatial relationships, continuity rules,
  and recurring story facts. Do not duplicate shot actions here.
- style_prompt: cinematography, medium, lens language, lighting, colour, texture,
  and motion style shared by all clips.
- soundscape_prompt: diegetic ambience and physical sounds only; no dialogue or
  audience-only music. Name relevant <Audio N> references when supplied.
- music_prompt: non-diegetic score only, or exactly 'N/A'.
- scenes: exactly the requested number of standalone H3 clip bodies. Each array
  item is one Prompt Builder shot_script block and must begin with [Shot 1]. If a
  clip contains cuts, later shots use '[Shot N] At MM:SS.mmm, the camera cuts to'
  with strictly increasing timestamps inside that clip's requested duration.
  Describe composition, exact subject positions, action, camera, lighting, sound,
  and reference-label activation in natural English. Dialogue stays verbatim inside
  <d>[DIALOGUE LANGUAGE] ...</d>; the language tag and spoken words are not forced
  to English. Each scene is independent; never put '---' inside an item.
- generation_notes: a short factual note about subject/reference binding decisions.

Do not output six-section headings, markdown fences, explanations, or a complete
monolithic H3 prompt. The JSON values must be the separate Prompt Builder fields.
All generation prose is English except dialogue and literal on-screen text.
""".strip()

_JSON_RECOVERY_SYSTEM_PROMPT = r"""
You are a strict JSON recovery formatter. Convert the supplied malformed model
response into exactly one valid JSON object that follows the supplied schema.
Preserve the original subject identities, reference bindings, scene meaning,
dialogue language, and requested scene count. Use the original authoring request
only to restore required fields that are missing or syntactically damaged.
Return JSON only: no markdown fences, commentary, or reasoning text.
""".strip()


class H3AIScenarioDirectorError(RuntimeError):
    """Readable failure raised by the local AI authoring pipeline."""


class H3MalformedJSONError(H3AIScenarioDirectorError):
    """A prompt-model response that cannot be decoded as the required JSON."""


def _clean_url(value):
    url = str(value or "").strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise H3AIScenarioDirectorError(
            "server_url must begin with http:// or https://")
    return url


def _request_json(url, payload=None, timeout=600):
    data = None
    headers = {"Accept": "application/json"}
    method = "GET"
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    request = urllib.request.Request(
        url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=int(timeout)) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            detail = str(exc)
        raise H3AIScenarioDirectorError(
            "HTTP %s from %s: %s" % (exc.code, url, detail[:1200])) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise H3AIScenarioDirectorError(
            "Cannot reach local LLM server at %s: %s" % (url, exc)) from exc
    try:
        return json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        raise H3AIScenarioDirectorError(
            "Local LLM server returned invalid JSON from %s" % url) from exc


def _load_ai_scenario_director_defaults():
    """Read the previous authoring preferences when they are available."""
    path = pathlib.Path.home() / ".h3_ai_scenario_director_config.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _model_name(record):
    if not isinstance(record, dict):
        return ""
    return str(record.get("name") or record.get("model") or
               record.get("id") or record.get("key") or "").strip()


def _model_capabilities(record):
    if not isinstance(record, dict):
        return set()
    raw = record.get("capabilities") or []
    if isinstance(raw, dict):
        raw = [key for key, enabled in raw.items() if enabled]
    if isinstance(raw, str):
        raw = re.split(r"[,\s]+", raw)
    capabilities = {str(item).strip().lower() for item in raw if str(item).strip()}
    lowered = json.dumps(record, ensure_ascii=True).lower()
    if any(token in lowered for token in (
            '"vision": true', '"image": true', '"images": true')):
        capabilities.add("vision")
    return capabilities


def _model_size_score(record):
    if not isinstance(record, dict):
        return 0.0
    details = record.get("details")
    details = details if isinstance(details, dict) else {}
    raw = str(details.get("parameter_size") or
              record.get("parameter_size") or "").strip().upper()
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([BMTK]?)", raw)
    if match:
        value = float(match.group(1))
        scale = {"K": 1e-6, "M": 1e-3, "B": 1.0, "T": 1e3}
        return value * scale.get(match.group(2), 1.0)
    size = record.get("size")
    try:
        return float(size) / 1_000_000_000.0
    except (TypeError, ValueError):
        return 0.0


def _list_models(backend, server_url, timeout=30):
    """Return locally available model records in a backend-neutral shape."""
    if backend == "ollama":
        payload = _request_json(server_url + "/api/tags", timeout=timeout)
        records = payload.get("models") or []
    else:
        payload = _request_json(server_url + "/v1/models", timeout=timeout)
        records = payload.get("data") or payload.get("models") or []
    return [record for record in records
            if isinstance(record, dict) and _model_name(record)]


def _is_auto_model(value):
    return str(value or "").strip().casefold() in {
        "auto", "automatic", "(auto)", "auto-detect",
    }


def _looks_like_embedding(name, capabilities):
    lowered = str(name or "").casefold()
    return ("embedding" in capabilities or "embed" in lowered or
            "bge-" in lowered or "nomic-embed" in lowered)


def _looks_like_vision(name, capabilities):
    if "vision" in capabilities:
        return True
    lowered = str(name or "").casefold()
    return any(token in lowered for token in (
        "vision", "llava", "-vl", "_vl", "qwen3.5", "gemma3",
        "ministral-3", "minicpm-v",
    ))


def _preferred_available_model(records, configured_name, require_vision=False):
    by_name = {_model_name(record): record for record in records}
    configured_name = str(configured_name or "").strip()
    if configured_name in by_name:
        record = by_name[configured_name]
        capabilities = _model_capabilities(record)
        if not require_vision or _looks_like_vision(configured_name, capabilities):
            return configured_name

    candidates = []
    for record in records:
        name = _model_name(record)
        capabilities = _model_capabilities(record)
        if _looks_like_embedding(name, capabilities):
            continue
        if require_vision and not _looks_like_vision(name, capabilities):
            continue
        if not require_vision and capabilities and "completion" not in capabilities:
            continue
        # Prefer general instruction models over OCR-specialised models, then
        # use parameter count as a deterministic quality-oriented tiebreaker.
        specialised_penalty = 1 if "ocr" in name.casefold() else 0
        candidates.append((specialised_penalty, -_model_size_score(record), name))
    return min(candidates)[2] if candidates else ""


def _resolve_models(backend, server_url, chat_model, vision_model,
                    need_vision, timeout=30):
    """Resolve explicitly requested auto models; blanks mean not selected."""
    chat_value = str(chat_model or "").strip()
    vision_value = str(vision_model or "").strip()
    if not chat_value:
        raise H3AIScenarioDirectorError(
            "chat_model is empty. Enter an installed completion model name "
            "or type 'auto' explicitly.")
    if need_vision and not vision_value:
        raise H3AIScenarioDirectorError(
            "vision_model is empty while visual reference analysis is "
            "enabled. Enter an installed vision model name, type 'auto' "
            "explicitly, or disable visual analysis.")
    chat_auto = _is_auto_model(chat_model)
    vision_auto = _is_auto_model(vision_model)
    if not chat_auto and (not need_vision or not vision_auto):
        return (chat_value, vision_value if need_vision else "", [])

    try:
        records = _list_models(
            backend, server_url, timeout=max(5, min(30, int(timeout))))
    except H3AIScenarioDirectorError:
        if chat_auto:
            raise H3AIScenarioDirectorError(
                "chat_model is auto, but installed models could not be read "
                "from %s. Start the selected backend or enter chat_model "
                "explicitly." % server_url)
        records = []

    defaults = _load_ai_scenario_director_defaults()
    same_backend = str(defaults.get("llm_backend") or "").strip().lower() in {
        "", backend,
    }
    default_chat = defaults.get("chat_model") if same_backend else ""
    default_vision = defaults.get("vision_model") if same_backend else ""

    resolved_chat = chat_value
    if chat_auto:
        resolved_chat = _preferred_available_model(records, default_chat)
    if not resolved_chat:
        raise H3AIScenarioDirectorError(
            "No completion-capable local model was found. Install one in %s "
            "or enter chat_model explicitly." % backend)

    resolved_vision = ""
    if need_vision:
        if not vision_auto:
            resolved_vision = vision_value
        else:
            resolved_vision = _preferred_available_model(
                records, default_vision, require_vision=True)
            if not resolved_vision:
                chat_record = next((record for record in records
                                    if _model_name(record) == resolved_chat), {})
                if _looks_like_vision(
                        resolved_chat, _model_capabilities(chat_record)):
                    resolved_vision = resolved_chat
    return resolved_chat, resolved_vision, [_model_name(item) for item in records]


def _resolve_thinking_mode(backend, server_url, model, requested, timeout=30):
    """Enable native thinking only when the selected backend confirms support."""
    if not bool(requested):
        return False, "disabled by user"
    if backend != "ollama":
        return False, (
            "requested, but %s does not expose Ollama's native thinking "
            "capability; safe fallback to non-thinking generation" % backend)
    try:
        record = _request_json(
            server_url + "/api/show",
            {"model": str(model or "").strip()},
            timeout=max(5, min(30, int(timeout))),
        )
    except H3AIScenarioDirectorError as exc:
        return False, (
            "requested, but model capability discovery failed; safe fallback "
            "to non-thinking generation (%s)" % exc)
    if "thinking" in _model_capabilities(record):
        return True, "enabled (advertised by the selected Ollama model)"
    return False, (
        "requested, but not advertised by the selected model; safe fallback "
        "to non-thinking generation")


def _chat_completion(backend, server_url, model, system_prompt, user_prompt,
                     temperature, num_ctx, timeout, scene_count=1,
                     thinking=False):
    model = str(model or "").strip()
    if not model:
        raise H3AIScenarioDirectorError("chat_model is required")
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    if backend == "ollama":
        options = {"temperature": float(temperature)}
        if int(num_ctx) > 0:
            options["num_ctx"] = int(num_ctx)
        response = _request_json(
            server_url + "/api/chat",
            {
                "model": model,
                "messages": messages,
                "format": _output_schema_for_scene_count(scene_count),
                "think": bool(thinking),
                "options": options,
                "stream": False,
            },
            timeout,
        )
        return str((response.get("message") or {}).get("content") or "")

    payload = {
        "model": model,
        "messages": messages,
        "temperature": float(temperature),
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    try:
        response = _request_json(
            server_url + "/v1/chat/completions", payload, timeout)
    except H3AIScenarioDirectorError as exc:
        # Older OpenAI-compatible servers may reject response_format even
        # though the same model can follow the JSON-only system instruction.
        if not re.search(r"HTTP (?:400|404|422)\b", str(exc)):
            raise
        payload.pop("response_format", None)
        response = _request_json(
            server_url + "/v1/chat/completions", payload, timeout)
    choices = response.get("choices") or []
    return str(((choices[0] if choices else {}).get("message") or {}).get(
        "content") or "")


def _vision_completion(backend, server_url, model, png_b64, instruction,
                       timeout):
    model = str(model or "").strip()
    if not model:
        raise H3AIScenarioDirectorError(
            "A vision_model (or a multimodal chat_model) is required when "
            "analyze_visual_references is enabled")
    if backend == "ollama":
        response = _request_json(
            server_url + "/api/chat",
            {
                "model": model,
                "messages": [{
                    "role": "user",
                    "content": instruction,
                    "images": [png_b64],
                }],
                "options": {"temperature": 0.1},
                "stream": False,
            },
            timeout,
        )
        return str((response.get("message") or {}).get("content") or "").strip()

    response = _request_json(
        server_url + "/v1/chat/completions",
        {
            "model": model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": instruction},
                    {"type": "image_url", "image_url": {
                        "url": "data:image/png;base64," + png_b64,
                    }},
                ],
            }],
            "temperature": 0.1,
            "stream": False,
        },
        timeout,
    )
    choices = response.get("choices") or []
    return str(((choices[0] if choices else {}).get("message") or {}).get(
        "content") or "").strip()


def _offload_model(backend, server_url, model, timeout=30):
    model = str(model or "").strip()
    if not model:
        return "skipped (empty model)"
    if backend == "ollama":
        _request_json(server_url + "/api/generate", {
            "model": model,
            "prompt": "",
            "keep_alive": 0,
            "stream": False,
        }, timeout)
        return "unloaded via Ollama keep_alive=0"
    if backend == "lmstudio":
        _request_json(server_url + "/api/v1/models/unload", {
            "instance_id": model,
        }, timeout)
        return "unloaded via LM Studio /api/v1/models/unload"
    if backend == "llamacpp":
        _request_json(server_url + "/models/unload", {"model": model}, timeout)
        return "unloaded via llama.cpp /models/unload"
    raise H3AIScenarioDirectorError("Unsupported LLM backend: %s" % backend)


def _offload_models(backend, server_url, models):
    statuses = []
    for model in dict.fromkeys(str(item or "").strip() for item in models):
        if not model:
            continue
        try:
            detail = _offload_model(backend, server_url, model)
            statuses.append("%s: %s" % (model, detail))
            print("[Multishot-Advance] AI Scenario Director offload: %s -> %s" % (
                model, detail), flush=True)
        except Exception as exc:
            detail = "%s: FAILED - %s" % (model, exc)
            statuses.append(detail)
            print("[Multishot-Advance] WARNING: AI Scenario Director offload %s" %
                  detail, flush=True)
    return statuses


def _tensor_to_pil(frame, max_side=1024):
    try:
        image_module = importlib.import_module("PIL.Image")
    except Exception as exc:  # pragma: no cover - ComfyUI always supplies PIL
        raise H3AIScenarioDirectorError("PIL is required for reference analysis") from exc
    try:
        array = frame.detach().cpu().float().clamp(0, 1).numpy()
        array = (array * 255.0 + 0.5).astype("uint8")
    except Exception as exc:
        raise H3AIScenarioDirectorError(
            "Reference image must be a ComfyUI IMAGE tensor") from exc
    if array.ndim != 3 or array.shape[-1] not in (1, 3, 4):
        raise H3AIScenarioDirectorError(
            "Reference image frame must have shape [H,W,C]")
    if array.shape[-1] == 1:
        image = image_module.fromarray(array[..., 0], mode="L").convert("RGB")
    elif array.shape[-1] == 4:
        image = image_module.fromarray(array, mode="RGBA").convert("RGB")
    else:
        image = image_module.fromarray(array, mode="RGB")
    if max(image.size) > int(max_side):
        image.thumbnail(
            (int(max_side), int(max_side)),
            image_module.Resampling.LANCZOS,
        )
    return image


def _pil_to_b64(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _video_contact_sheet(video):
    if hasattr(video, "get_components"):
        components = video.get_components()
        frames = components.images
        rate = float(components.frame_rate)
    elif hasattr(video, "shape"):
        frames = video
        rate = 0.0
    elif isinstance(video, dict) and video.get("images") is not None:
        frames = video["images"]
        rate = float(video.get("frame_rate") or 0.0)
    else:
        raise H3AIScenarioDirectorError(
            "reference_video must be a ComfyUI VIDEO or IMAGE-frame batch")
    count = int(frames.shape[0])
    if count < 1:
        raise H3AIScenarioDirectorError("reference_video contains no frames")
    indices = sorted({0, count // 2, count - 1})
    images = [_tensor_to_pil(frames[index], max_side=720) for index in indices]
    image_module = importlib.import_module("PIL.Image")
    height = max(image.height for image in images)
    width = sum(image.width for image in images)
    sheet = image_module.new("RGB", (width, height), (18, 18, 18))
    x = 0
    for image in images:
        sheet.paste(image, (x, 0))
        x += image.width
    duration = (count / rate) if rate > 0 else 0.0
    metadata = "%d frames" % count
    if rate > 0:
        metadata += ", %.3f fps, %.2f seconds" % (rate, duration)
    return _pil_to_b64(sheet), metadata


def _audio_metadata(audio):
    if not isinstance(audio, dict):
        raise H3AIScenarioDirectorError("reference_audio must be a ComfyUI AUDIO")
    waveform = audio.get("waveform")
    sample_rate = int(audio.get("sample_rate") or 0)
    if waveform is None or sample_rate <= 0:
        raise H3AIScenarioDirectorError("reference_audio is missing waveform/sample_rate")
    shape = tuple(int(value) for value in waveform.shape)
    samples = shape[-1] if shape else 0
    channels = shape[-2] if len(shape) >= 2 else 1
    duration = samples / sample_rate
    return "%.2f seconds, %d Hz, %d channel(s)" % (
        duration, sample_rate, channels)


def _labeled_notes(text, kind, count):
    notes = [""] * count
    sequential = 0
    label_re = re.compile(
        r"^\s*<?%s\s+(\d+)>?\s*[:=-]\s*(.*)$" % re.escape(kind),
        re.IGNORECASE,
    )
    for raw in str(text or "").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        match = label_re.match(line)
        if match:
            index = int(match.group(1)) - 1
            if 0 <= index < count:
                notes[index] = match.group(2).strip()
            continue
        while sequential < count and notes[sequential]:
            sequential += 1
        if sequential < count:
            notes[sequential] = line
            sequential += 1
    return notes


def _image_subject_map(spec, image_count):
    if image_count <= 0:
        return [], ""
    text = str(spec or "").strip()
    if not text:
        return [1] * image_count, ""
    try:
        groups = [int(item.strip()) for item in text.split(",") if item.strip()]
    except ValueError as exc:
        raise H3AIScenarioDirectorError(
            "reference_image_groups must contain comma-separated integers") from exc
    if not groups or any(value <= 0 for value in groups):
        raise H3AIScenarioDirectorError(
            "reference_image_groups must contain positive group sizes")
    if sum(groups) != image_count:
        raise H3AIScenarioDirectorError(
            "reference_image_groups sums to %d, but the IMAGE batch contains %d"
            % (sum(groups), image_count))
    mapping = []
    for subject_index, group_size in enumerate(groups, 1):
        mapping.extend([subject_index] * group_size)
    return mapping, ",".join(str(value) for value in groups)


def _split_scene_briefs(text):
    return [
        item.strip() for item in re.split(r"(?m)^---\s*$", str(text or ""))
        if item.strip()
    ]


def _build_user_prompt(scenario, scene_count, scene_briefs, duration,
                       visual_style, camera_notes, dialogue_notes,
                       soundscape_notes, music_notes, dialogue_language,
                       reference_library):
    briefs = _split_scene_briefs(scene_briefs)
    lines = [
        "TARGET SCENARIO:\n" + str(scenario or "").strip(),
        "",
        "REQUESTED STANDALONE SCENES: %d" % int(scene_count),
        "TARGET DURATION PER SCENE: %d seconds" % int(duration),
        "DIALOGUE LANGUAGE RULE: %s" % str(dialogue_language or "preserve"),
        "VISUAL STYLE NOTES: %s" % (str(visual_style or "").strip() or "invent appropriately"),
        "CAMERA NOTES: %s" % (str(camera_notes or "").strip() or "invent appropriately"),
        "DIALOGUE NOTES: %s" % (str(dialogue_notes or "").strip() or "none supplied"),
        "SOUNDSCAPE NOTES: %s" % (str(soundscape_notes or "").strip() or "invent appropriately"),
        "MUSIC NOTES: %s" % (str(music_notes or "").strip() or "N/A unless the scenario clearly requires score"),
        "",
        "REFERENCE LIBRARY:\n" + reference_library,
    ]
    if briefs:
        lines.extend(["", "PER-SCENE BRIEFS (same order as output scenes):"])
        for index, brief in enumerate(briefs, 1):
            lines.append("Scene %d: %s" % (index, brief))
    else:
        lines.extend([
            "",
            "No separate scene briefs were supplied. Divide the target scenario "
            "into exactly %d coherent standalone clips." % int(scene_count),
        ])
    return "\n".join(lines).strip()


def _strip_subject_prefix(text):
    return re.sub(
        r"^\s*<Subject\s+\d+>\s+(?:is\s+)?", "", str(text or ""),
        flags=re.IGNORECASE,
    ).strip()


def _selected_dialogue_language(value):
    text = str(value or "").strip()
    folded = text.casefold()
    automatic_markers = (
        "auto", "detect", "preserve", "scenario", "supplied", "original"
    )
    if not text or any(marker in folded for marker in automatic_markers):
        return ""
    text = re.sub(r"^[<\[]|[>\]]$", "", text).strip()
    return text


def _enforce_dialogue_language(scene, dialogue_language):
    selected = _selected_dialogue_language(dialogue_language)
    if not selected:
        return scene
    return re.sub(
        r"(<d>\s*)\[[^\]\r\n]+]",
        lambda match: match.group(1) + "[%s]" % selected,
        str(scene or ""),
        flags=re.IGNORECASE,
    )


def _extract_json_object(text):
    cleaned = str(text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise H3MalformedJSONError(
            "Prompt model did not return the required JSON object")
    try:
        return json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise H3MalformedJSONError(
            "Prompt model returned malformed JSON: %s" % exc) from exc


def _normalise_generation(raw_text, scene_count, dialogue_language=""):
    data = _extract_json_object(raw_text)
    subjects = data.get("subjects")
    if not isinstance(subjects, list) or not subjects:
        raise H3AIScenarioDirectorError("Prompt model returned no subjects")
    ordered = []
    for fallback_index, item in enumerate(subjects, 1):
        if not isinstance(item, dict):
            continue
        index = int(item.get("index") or fallback_index)
        name = _strip_subject_prefix(item.get("name"))
        description = _strip_subject_prefix(item.get("description"))
        if not name:
            name = "visible subject %d" % index
        if not description:
            raise H3AIScenarioDirectorError(
                "Prompt model left Subject %d description empty" % index)
        sources = item.get("source_labels") or []
        if isinstance(sources, str):
            sources = re.findall(r"<(?:Picture|Video|Audio)\s+\d+>", sources)
        ordered.append({
            "index": index,
            "name": name,
            "description": description,
            "source_labels": [str(value) for value in sources],
        })
    ordered.sort(key=lambda item: item["index"])
    if [item["index"] for item in ordered] != list(range(1, len(ordered) + 1)):
        raise H3AIScenarioDirectorError(
            "Prompt model returned non-contiguous Subject indices")
    if len(ordered) > 8:
        raise H3AIScenarioDirectorError(
            "Prompt model returned more than Prompt Builder's eight subjects")

    scenes = data.get("scenes") or []
    if isinstance(scenes, str):
        scenes = _split_scene_briefs(scenes)
    scenes = [str(value or "").strip() for value in scenes if str(value or "").strip()]
    if len(scenes) != int(scene_count):
        raise H3AIScenarioDirectorError(
            "Prompt model returned %d scene(s); exactly %d were requested" %
            (len(scenes), int(scene_count)))
    normalised_scenes = []
    for scene in scenes:
        scene = re.sub(r"(?m)^---\s*$", "", scene).strip()
        if not re.match(r"^\s*\[Shot\s+1]", scene, re.IGNORECASE):
            scene = "[Shot 1] " + scene
        scene = _enforce_dialogue_language(scene, dialogue_language)
        normalised_scenes.append(scene)

    primary = ordered[0]
    secondary = "\n".join(
        "%s, %s" % (item["name"], item["description"])
        for item in ordered[1:]
    )
    return {
        "subject_name": primary["name"],
        "subject_description": primary["description"],
        "retention_focus": str(data.get("retention_focus") or "").strip(),
        "secondary_subjects": secondary,
        "global_prompt": str(data.get("global_prompt") or "").strip(),
        "style_prompt": str(data.get("style_prompt") or "").strip(),
        "soundscape_prompt": str(data.get("soundscape_prompt") or "").strip(),
        "music_prompt": str(data.get("music_prompt") or "N/A").strip() or "N/A",
        "shot_script": "\n\n---\n\n".join(normalised_scenes),
        "subjects": ordered,
        "generation_notes": str(data.get("generation_notes") or "").strip(),
    }


def _build_json_recovery_prompt(user_prompt, malformed_text, scene_count):
    schema = json.dumps(
        _output_schema_for_scene_count(scene_count),
        ensure_ascii=False,
        indent=2,
    )
    return "\n\n".join((
        "ORIGINAL AUTHORING REQUEST:\n" + str(user_prompt or "").strip(),
        "MALFORMED MODEL RESPONSE:\n" + str(malformed_text or "").strip(),
        "REQUIRED JSON SCHEMA:\n" + schema,
    ))


def _generate_structured_prompt(backend, server_url, model, user_prompt,
                                temperature, num_ctx, timeout, scene_count,
                                dialogue_language, thinking=False):
    """Generate once, retrying only malformed thinking output without thinking."""
    raw_text = _chat_completion(
        backend, server_url, model, _SYSTEM_PROMPT, user_prompt,
        temperature, num_ctx, timeout, scene_count=scene_count,
        thinking=thinking)
    try:
        return (
            _normalise_generation(raw_text, scene_count, dialogue_language),
            False,
        )
    except H3MalformedJSONError as primary_error:
        if not thinking:
            raise
        print(
            "[Multishot-Advance] WARNING: AI Scenario Director received "
            "malformed structured output with Thinking enabled; retrying once "
            "with Thinking disabled.",
            flush=True,
        )
        recovery_prompt = _build_json_recovery_prompt(
            user_prompt, raw_text, scene_count)
        recovered_text = _chat_completion(
            backend, server_url, model, _JSON_RECOVERY_SYSTEM_PROMPT,
            recovery_prompt, 0.0, num_ctx, timeout,
            scene_count=scene_count, thinking=False)
        try:
            generated = _normalise_generation(
                recovered_text, scene_count, dialogue_language)
        except H3AIScenarioDirectorError as recovery_error:
            raise H3AIScenarioDirectorError(
                "%s; automatic non-thinking JSON recovery also failed: %s" %
                (primary_error, recovery_error)) from recovery_error
        print(
            "[Multishot-Advance] AI Scenario Director: malformed Thinking "
            "output recovered with one non-thinking structured pass.",
            flush=True,
        )
        return generated, True


def _compose_prompt_output(generated):
    """Render every Prompt Builder segment inside one copyable text block."""
    blocks = []
    for title, field in _PROMPT_OUTPUT_SECTIONS:
        value = str(generated.get(field) or "").strip() or "N/A"
        blocks.append("===== %s =====\n%s" % (title, value))
    return "\n\n".join(blocks)


class MultishotAdvanceAIScenarioDirector:
    """Direct a user scenario into copy-ready Prompt Builder segments."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "backend": (_BACKENDS, {"default": "ollama"}),
                "server_url": ("STRING", {
                    "default": "http://127.0.0.1:11434",
                    "tooltip": "Ollama, LM Studio, or llama.cpp server root URL.",
                }),
                "chat_model": ("STRING", {
                    "default": "",
                    "placeholder": _CHAT_MODEL_HINT,
                    "tooltip": "Exact local instruction-model name. The "
                               "example text is only a hint and is never "
                               "submitted as a default. Type 'auto' explicitly "
                               "to request installed-model discovery.",
                }),
                "thinking": ("BOOLEAN", {
                    "default": False,
                    "tooltip": "Enable native Thinking only when the selected "
                               "Ollama chat model advertises support. Unsupported "
                               "or unverified models safely generate without it; "
                               "malformed Thinking JSON gets one non-thinking retry.",
                }),
                "vision_model": ("STRING", {
                    "default": "",
                    "placeholder": _VISION_MODEL_HINT,
                    "tooltip": "Exact multimodal model name used for Picture/"
                               "Video analysis. The example text is a hint, "
                               "not a default. It may stay blank only when "
                               "visual analysis is not needed or is disabled; "
                               "type 'auto' explicitly for discovery.",
                }),
                "analyze_visual_references": ("BOOLEAN", {
                    "default": True,
                    "tooltip": "Describe Picture/Video content with vision_model before prompt authoring.",
                }),
                "temperature": ("FLOAT", {
                    "default": 0.55, "min": 0.0, "max": 2.0, "step": 0.05,
                }),
                "num_ctx": ("INT", {
                    "default": 16384, "min": 0, "max": 131072, "step": 1024,
                    "tooltip": "Ollama context length. 0 leaves the backend default unchanged.",
                }),
                "timeout_seconds": ("INT", {
                    "default": 60, "min": 30, "max": 3600, "step": 30,
                }),
                "scene_count": ("INT", {
                    "default": 1, "min": 1, "max": 30, "step": 1,
                }),
                "duration_per_scene": ("INT", {
                    "default": 10, "min": 4, "max": 15, "step": 1,
                }),
                "dialogue_language": ("STRING", {
                    "default": "auto-detect and preserve spoken language",
                    "tooltip": "Spoken language only. Prompt prose is always "
                               "English. A value such as Turkish forces "
                               "<d>[Turkish] ...</d> without translating the words.",
                }),
                "reference_image_groups": ("STRING", {
                    "default": "",
                    "tooltip": "Prompt Builder grouping: blank maps all Pictures to Subject 1; "
                               "'2,1' maps Pictures 1-2 to Subject 1 and Picture 3 to Subject 2.",
                }),
                "reference_image_role": (_IMAGE_ROLES, {
                    "default": "identity_reference",
                }),
                "reference_video_role": (_VIDEO_ROLES, {
                    "default": "video_structure_reference",
                }),
                "reference_audio_role": (_AUDIO_ROLES, {
                    "default": "voice_timbre_reference",
                }),
                "scene_briefs": ("STRING", {
                    "multiline": True,
                    "default": "",
                    "dynamicPrompts": False,
                    "tooltip": "Optional one standalone scene brief per --- block.",
                }),
                "visual_style": ("STRING", {"multiline": True, "default": ""}),
                "camera_notes": ("STRING", {"multiline": True, "default": ""}),
                "dialogue_notes": ("STRING", {"multiline": True, "default": ""}),
                "soundscape_notes": ("STRING", {"multiline": True, "default": ""}),
                "music_notes": ("STRING", {"multiline": True, "default": ""}),
                "reference_image_notes": ("STRING", {
                    "multiline": True,
                    "default": "",
                    "tooltip": "One note per Picture, or labeled lines such as '<Picture 2>: ...'.",
                }),
                "reference_video_notes": ("STRING", {
                    "multiline": True,
                    "default": "",
                    "tooltip": "One note per Video, or labeled lines such as '<Video 1>: ...'.",
                }),
                "reference_audio_notes": ("STRING", {
                    "multiline": True,
                    "default": "",
                    "tooltip": "One note per Audio, or labeled lines such as '<Audio 1>: ...'.",
                }),
                "scenario": ("STRING", {
                    "multiline": True,
                    "default": "",
                    "dynamicPrompts": False,
                    "tooltip": "PRIMARY INPUT: describe the story, subjects, "
                               "actions, positions, environment, and desired result.",
                }),
            },
            "optional": {
                "reference_images": ("IMAGE", {
                    "tooltip": "Optional Picture batch; maximum nine images.",
                }),
                "reference_video_1": ("VIDEO", {"tooltip": "Optional <Video 1>."}),
                "reference_video_2": ("VIDEO", {"tooltip": "Optional <Video 2>."}),
                "reference_video_3": ("VIDEO", {"tooltip": "Optional <Video 3>."}),
                "reference_audio_1": ("AUDIO", {"tooltip": "Optional <Audio 1>."}),
                "reference_audio_2": ("AUDIO", {"tooltip": "Optional <Audio 2>."}),
                "reference_audio_3": ("AUDIO", {"tooltip": "Optional <Audio 3>."}),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt_output",)
    FUNCTION = "generate"
    CATEGORY = "conditioning/minimax"
    OUTPUT_NODE = True

    def generate(self, backend, server_url, chat_model, thinking, vision_model,
                 analyze_visual_references, temperature, num_ctx,
                 timeout_seconds, scenario, scene_count, scene_briefs,
                 duration_per_scene, visual_style, camera_notes,
                 dialogue_notes, dialogue_language, soundscape_notes,
                 music_notes, reference_image_groups, reference_image_role,
                 reference_video_role, reference_audio_role,
                 reference_image_notes, reference_video_notes,
                 reference_audio_notes,
                 reference_images=None, reference_video_1=None,
                 reference_video_2=None, reference_video_3=None,
                 reference_audio_1=None, reference_audio_2=None,
                 reference_audio_3=None):
        backend = str(backend or "ollama").strip().lower()
        if backend not in _BACKENDS:
            raise H3AIScenarioDirectorError("Unsupported LLM backend: %s" % backend)
        server_url = _clean_url(server_url)
        if not str(scenario or "").strip() and not str(scene_briefs or "").strip():
            raise H3AIScenarioDirectorError(
                "scenario or scene_briefs must describe the requested result")
        scene_count = max(1, min(30, int(scene_count)))
        supplied_briefs = _split_scene_briefs(scene_briefs)
        if supplied_briefs and len(supplied_briefs) != scene_count:
            raise H3AIScenarioDirectorError(
                "scene_briefs contains %d --- block(s), but scene_count is %d" %
                (len(supplied_briefs), scene_count))

        image_count = int(reference_images.shape[0]) if reference_images is not None else 0
        if image_count > 9:
            raise H3AIScenarioDirectorError(
                "Ref2VA accepts at most nine Picture references; received %d" %
                image_count)
        videos = [item for item in (
            reference_video_1, reference_video_2, reference_video_3)
            if item is not None]
        audios = [item for item in (
            reference_audio_1, reference_audio_2, reference_audio_3)
            if item is not None]
        if image_count + len(videos) + len(audios) > 12:
            raise H3AIScenarioDirectorError(
                "Ref2VA accepts at most twelve total reference assets")
        image_subjects, normalised_groups = _image_subject_map(
            reference_image_groups, image_count)
        picture_notes = _labeled_notes(
            reference_image_notes, "Picture", image_count)
        video_notes = _labeled_notes(
            reference_video_notes, "Video", len(videos))
        audio_notes = _labeled_notes(
            reference_audio_notes, "Audio", len(audios))

        need_vision = bool(
            analyze_visual_references and (image_count or len(videos)))
        resolved_chat, resolved_vision, discovered_models = _resolve_models(
            backend, server_url, chat_model, vision_model, need_vision,
            timeout_seconds)
        thinking_requested = bool(thinking)
        thinking_effective, thinking_status = _resolve_thinking_mode(
            backend, server_url, resolved_chat, thinking_requested,
            timeout_seconds)
        if not analyze_visual_references:
            visual_analysis_status = "disabled by user"
        elif not (image_count or len(videos)):
            visual_analysis_status = "not required (no visual references)"
        elif resolved_vision:
            visual_analysis_status = "enabled with %s" % resolved_vision
        else:
            visual_analysis_status = (
                "skipped (no vision-capable model was found; Picture identity "
                "bindings and user notes remain active)")

        print("[Multishot-Advance] AI Scenario Director models: chat=%s; "
              "vision=%s; visual analysis=%s; Thinking requested=%s, "
              "effective=%s (%s)." % (
                  resolved_chat, resolved_vision or "none",
                  visual_analysis_status,
                  "on" if thinking_requested else "off",
                  "on" if thinking_effective else "off",
                  thinking_status), flush=True)
        if discovered_models:
            print("[Multishot-Advance] AI Scenario Director: discovered %d local "
                  "model(s)." % len(discovered_models), flush=True)

        used_models = []
        offload_statuses = []
        primary_error = None
        generated = None
        json_recovery_used = False
        library_lines = []
        vision_was_used = False
        print("[Multishot-Advance] AI Scenario Director: Ref2VA authoring "
              "started "
              "(%d Picture, %d Video, %d Audio, %d scene)." % (
                  image_count, len(videos), len(audios), scene_count), flush=True)
        try:
            for index in range(image_count):
                observation = visual_analysis_status
                if analyze_visual_references and resolved_vision:
                    used_models.append(resolved_vision)
                    vision_was_used = True
                    observation = _vision_completion(
                        backend, server_url, resolved_vision,
                        _pil_to_b64(_tensor_to_pil(reference_images[index])),
                        "Describe only the visible identity and appearance in this "
                        "reference image for character-consistent H3 generation: "
                        "face, skin, hair, body proportions, wardrobe, pose, "
                        "distinctive features, composition, environment, lighting, "
                        "and style. Dense literal English; no invented story.",
                        timeout_seconds,
                    )
                library_lines.extend([
                    "<Picture %d>" % (index + 1),
                    "  role: %s" % reference_image_role,
                    "  identity_subject: <Subject %d>" % image_subjects[index],
                    "  user_notes: %s" % (picture_notes[index] or "none"),
                    "  visual_observation: %s" % observation,
                ])

            for index, video in enumerate(videos, 1):
                contact_sheet, metadata = _video_contact_sheet(video)
                observation = visual_analysis_status
                if analyze_visual_references and resolved_vision:
                    used_models.append(resolved_vision)
                    vision_was_used = True
                    observation = _vision_completion(
                        backend, server_url, resolved_vision, contact_sheet,
                        "These are chronological start/middle/end frames from one "
                        "video reference, arranged left-to-right. Describe recurring "
                        "subjects, appearance, action progression, camera movement, "
                        "composition, environment, lighting, and style in dense "
                        "literal English for H3 reference use.",
                        timeout_seconds,
                    )
                library_lines.extend([
                    "<Video %d>" % index,
                    "  role: %s" % reference_video_role,
                    "  media_metadata: %s" % metadata,
                    "  user_notes: %s" % (video_notes[index - 1] or "none"),
                    "  visual_observation: %s" % observation,
                ])

            if vision_was_used:
                if resolved_vision == resolved_chat:
                    print(
                        "[Multishot-Advance] AI Scenario Director handoff: visual "
                        "analysis complete; keeping %s loaded because it is "
                        "also the prompt model." % resolved_vision,
                        flush=True,
                    )
                else:
                    print(
                        "[Multishot-Advance] AI Scenario Director handoff: visual "
                        "analysis complete; unloading %s before loading %s." % (
                            resolved_vision, resolved_chat),
                        flush=True,
                    )
                    try:
                        detail = _offload_model(
                            backend, server_url, resolved_vision)
                    except Exception as exc:
                        status = "%s: FAILED during vision-to-prompt handoff - %s" % (
                            resolved_vision, exc)
                        offload_statuses.append(status)
                        print(
                            "[Multishot-Advance] ERROR: AI Scenario Director "
                            "handoff "
                            "%s" % status,
                            flush=True,
                        )
                        raise H3AIScenarioDirectorError(
                            "Visual analysis completed, but the vision model "
                            "could not be unloaded before prompt generation: %s" %
                            exc) from exc
                    status = "%s: %s after visual analysis" % (
                        resolved_vision, detail)
                    offload_statuses.append(status)
                    used_models = [
                        model for model in used_models
                        if model != resolved_vision
                    ]
                    print(
                        "[Multishot-Advance] AI Scenario Director handoff: "
                        "%s -> %s; "
                        "VRAM released for %s." % (
                            resolved_vision, detail, resolved_chat),
                        flush=True,
                    )

            for index, audio in enumerate(audios, 1):
                library_lines.extend([
                    "<Audio %d>" % index,
                    "  role: %s" % reference_audio_role,
                    "  media_metadata: %s" % _audio_metadata(audio),
                    "  user_notes: %s" % (audio_notes[index - 1] or "none"),
                    "  note: waveform content is not transcribed; obey user_notes "
                    "and use this label for the declared audio relationship.",
                ])
            if not library_lines:
                library_lines.append(
                    "(no media references supplied; create every Subject identity "
                    "fictionally from the scenario while retaining Ref2VA-style "
                    "subject and retention fields)")

            user_prompt = _build_user_prompt(
                scenario, scene_count, scene_briefs, duration_per_scene,
                visual_style, camera_notes, dialogue_notes, soundscape_notes,
                music_notes, dialogue_language, "\n".join(library_lines))
            used_models.append(resolved_chat)
            print("[Multishot-Advance] AI Scenario Director: generating "
                  "structured "
                  "Prompt Builder fields with %s." % resolved_chat, flush=True)
            generated, json_recovery_used = _generate_structured_prompt(
                backend, server_url, resolved_chat, user_prompt,
                temperature, num_ctx, timeout_seconds, scene_count,
                dialogue_language, thinking=thinking_effective)
        except Exception as exc:
            primary_error = exc
        finally:
            offload_statuses.extend(_offload_models(
                backend, server_url, used_models))

        if primary_error is not None:
            suffix = ""
            if offload_statuses:
                suffix = "\nOffload: " + " | ".join(offload_statuses)
            if isinstance(primary_error, H3AIScenarioDirectorError):
                raise H3AIScenarioDirectorError(str(primary_error) + suffix) from primary_error
            raise H3AIScenarioDirectorError(
                "AI Scenario Director failed: %s%s" %
                (primary_error, suffix)) from primary_error
        if not isinstance(generated, dict):
            raise H3AIScenarioDirectorError(
                "AI Scenario Director completed without a generated field "
                "payload")

        settings_lines = [
            "identity_mode: subject_definitions + retention_analysis",
            "prompt_contract: full_reference",
            "task_mode: auto",
            "reference_images: %d" % image_count,
            "reference_image_groups: %s" % (normalised_groups or "(blank)"),
            "reference_image_role: %s" % reference_image_role,
            "reference_videos: %d" % len(videos),
            "reference_video_role: %s" % reference_video_role,
            "reference_audios: %d" % len(audios),
            "reference_video_audio_role: %s" % reference_audio_role,
            "shot_count: %d" % scene_count,
            "thinking_requested: %s" % (
                "on" if thinking_requested else "off"),
            "thinking_effective: %s" % (
                "on" if thinking_effective else "off"),
            "thinking_status: %s" % thinking_status,
            "json_recovery: %s" % (
                "used" if json_recovery_used else "not needed"),
        ]
        bindings = []
        for item in generated["subjects"]:
            sources = ", ".join(item["source_labels"]) or "fictional from scenario"
            bindings.append("<Subject %d> %s <- %s" % (
                item["index"], item["name"], sources))
        report_lines = [
            "AI Scenario Director Ref2VA generation complete.",
            "Scenes: %d; Pictures: %d; Videos: %d; Audios: %d." % (
                scene_count, image_count, len(videos), len(audios)),
            "Language: all prompt prose is English; spoken dialogue is %s." % (
                _selected_dialogue_language(dialogue_language)
                or "auto-detected and preserved"),
            "Models: chat=%s; vision=%s." % (
                resolved_chat, resolved_vision or "none"),
            "Visual analysis: %s." % visual_analysis_status,
            "Thinking: requested=%s; effective=%s; %s; JSON recovery=%s." % (
                "on" if thinking_requested else "off",
                "on" if thinking_effective else "off",
                thinking_status,
                "used" if json_recovery_used else "not needed"),
            "Bindings: " + " | ".join(bindings),
        ]
        if generated.get("generation_notes"):
            report_lines.append("Model notes: " + generated["generation_notes"])
        report_lines.append("Offload: " + (
            " | ".join(offload_statuses) if offload_statuses else
            "no model request was issued"))
        generated["builder_settings"] = "\n".join(settings_lines)
        generated["generation_report"] = "\n".join(report_lines)
        prompt_output = _compose_prompt_output(generated)
        state = {"prompt_output": prompt_output}
        print("[Multishot-Advance] AI Scenario Director: %d Prompt Builder "
              "scene "
              "block(s) ready." % scene_count, flush=True)
        return {
            "ui": {"h3_ai_scenario_director_state": [state]},
            "result": (prompt_output,),
        }


NODE_CLASS_MAPPINGS = {
    "MultishotAdvanceAIScenarioDirector":
        MultishotAdvanceAIScenarioDirector,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceAIScenarioDirector":
        "Multishot Advance AI Scenario Director",
}
