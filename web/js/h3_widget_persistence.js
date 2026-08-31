// KursatAs 2026-08-23: Persist widgets by name and repair the historical
// seed_per_shot positional shift when older workflows are loaded.

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { H3_FLAT_THEME } from "./h3_flat_theme.js";

const PROP = "h3_advance_widget_values";
const PERSISTED_NODES = new Set([
    "MultishotAdvanceSampler",
    "MultishotAdvanceControls",
    "MultishotAdvancePromptBuilder",
    "MultishotAdvanceProject",
    "MultishotAdvanceMultiModelLoader",
]);
const SAMPLER_NODES = new Set(["MultishotAdvanceSampler"]);
const H3_CONTROL_NODES = new Set(["MultishotAdvanceControls"]);
const PROMPT_BUILDER_NODES = new Set(["MultishotAdvancePromptBuilder"]);
const PROJECT_NODES = new Set(["MultishotAdvanceProject"]);
const MULTILOADER_NODES = new Set(["MultishotAdvanceMultiModelLoader"]);
// KursatAs 2026-08-29: Define the canonical three-model, video/audio VAE, and
// CLIP widget order used by persistence and legacy video workflow repair.
const MULTILOADER_MODEL_SLOTS = ["model_1", "model_2", "model_3"];
const MULTILOADER_WIDGET_ORDER = [
    "model_1_name",
    "model_2_name",
    "model_3_name",
    "video_vae_name",
    "audio_vae_name",
    "clip_name",
    "clip_type",
    "mmproj_name",
    "active_model",
    "activation_reserve_gb",
];
const MULTILOADER_LEGACY_WIDGET_ORDER = [
    "model_1_name",
    "model_2_name",
    "clip_name",
    "clip_type",
    "video_vae_name",
    "audio_vae_name",
    "activation_reserve_gb",
    "mmproj_name",
    "active_model",
];
const PROJECT_PICKER_MANUAL = "(manual / new project_name)";
const PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET = "external_prompt_import_hash";
const PROMPT_BUILDER_EXTERNAL_IMPORT_PAYLOAD_WIDGET = "external_prompt_import_payload";
const MULTISHOT_ADVANCE_ALERT_EVENT = "h3multishotadvance.alert";

const PROMPT_BUILDER_WIDGET_ORDER = [
    "project_name",
    "project_picker",
    "subject_name",
    "identity_mode",
    "prompt_contract",
    "task_mode",
    "reference_images",
    "reference_image_groups",
    "reference_image_role",
    "reference_videos",
    "reference_video_role",
    "reference_video_audio_role",
    "reference_audios",
    "global_placement",
    "style_preset",
    "shot_template",
    "camera_preset",
    "shot_count",
    "speech_policy",
    "subject_description",
    "retention_focus",
    "secondary_subjects",
    "global_prompt",
    "style_prompt",
    "soundscape_prompt",
    "music_prompt",
    "shot_script",
    "external_prompt_import_hash",
    "external_prompt_import_payload",
];
const PROMPT_BUILDER_LEGACY_WIDGET_ORDER = [
    "project_name",
    "project_picker",
    "subject_name",
    "identity_mode",
    "reference_images",
    "reference_image_groups",
    "reference_image_role",
    "reference_videos",
    "reference_audios",
    "global_placement",
    "style_preset",
    "shot_template",
    "camera_preset",
    "shot_count",
    "speech_policy",
    "subject_description",
    "retention_focus",
    "secondary_subjects",
    "global_prompt",
    "style_prompt",
    "soundscape_prompt",
    "music_prompt",
    "shot_script",
    "external_prompt_import_hash",
    "prompt_contract",
    "task_mode",
    "reference_video_role",
    "external_prompt_import_payload",
    "reference_video_audio_role",
];
const PROMPT_BUILDER_PRE_COMPLIANCE_WIDGET_ORDER =
    PROMPT_BUILDER_LEGACY_WIDGET_ORDER.slice(0, 24);
const PROMPT_BUILDER_KNOWN_WIDGETS = new Set([
    ...PROMPT_BUILDER_WIDGET_ORDER,
    ...PROMPT_BUILDER_LEGACY_WIDGET_ORDER,
]);
const PROMPT_BUILDER_WIDGET_DEFAULTS = {
    prompt_contract: "auto",
    task_mode: "auto",
    reference_video_role: "video_structure_reference",
    reference_video_audio_role: "voice_timbre_reference",
    external_prompt_import_hash: "",
    external_prompt_import_payload: "",
};
const PROMPT_BUILDER_PANEL_SERIAL_SLOT = "__h3_prompt_builder_text_panel__";
const PROMPT_BUILDER_FIELDS = PROMPT_BUILDER_WIDGET_ORDER.filter((name) =>
    name !== PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET);
const PROMPT_BUILDER_PRESET_FIELDS = PROMPT_BUILDER_FIELDS.filter((name) =>
    name !== "project_name" && name !== "project_picker");
const PROMPT_BUILDER_PRESET_UI_PROP = "h3_prompt_preset_ui";
const PROMPT_BUILDER_PRESET_UNCATEGORIZED = "Uncategorized";

const PROJECT_WIDGET_ORDER = [
    "project_name",
    "project_picker",
    "mode",
    "shot_count",
    "apply_shot_override",
    "override_shot_index",
    "script",
    "override_prompt",
];
const PROJECT_LEGACY_WIDGET_ORDER = [
    "project_name",
    "script",
    "mode",
    "shot_count",
    "apply_shot_override",
    "override_shot_index",
    "override_prompt",
    "project_picker",
];
const PROJECT_KNOWN_WIDGETS = new Set([
    ...PROJECT_WIDGET_ORDER,
    ...PROJECT_LEGACY_WIDGET_ORDER,
]);
const PROJECT_WIDGET_DEFAULTS = {
    project_name: "My_MultiShot_Advance_Project",
    project_picker: PROJECT_PICKER_MANUAL,
    mode: "load_or_create",
    shot_count: 0,
    apply_shot_override: false,
    override_shot_index: 0,
    script: "",
    override_prompt: "",
};

const PROMPT_BUILDER_DEFAULT_SIZE = [700, 420];
const PROMPT_BUILDER_TEXT_FIELD_ORDER = [
    "subject_description",
    "retention_focus",
    "secondary_subjects",
    "global_prompt",
    "style_prompt",
    "soundscape_prompt",
    "music_prompt",
    "shot_script",
];
// KursatAs 2026-08-24: Keep serialized keys stable while presenting only
// official MiniMax H3 section names in the prompt editor.
const PROMPT_BUILDER_TEXT_FIELD_LABELS = Object.freeze({
    subject_description: "subject_definitions — <Subject 1>",
    retention_focus: "retention_analysis — <Subject 1>",
    secondary_subjects: "subject_definitions — additional <Subject N>",
    global_prompt: "integrated_multimodal_description / detailed_description — context",
    style_prompt: "integrated_multimodal_description / detailed_description — style",
    soundscape_prompt: "overall_soundscape",
    music_prompt: "non_diegetic_music",
    shot_script: "integrated_multimodal_description / detailed_description — shots",
});
const PROMPT_BUILDER_TEXT_LAYOUT = {
    subject_description: { minRows: 3 },
    shot_script: { minRows: 5 },
    global_prompt: { minRows: 3 },
    style_prompt: { minRows: 3 },
    soundscape_prompt: { minRows: 3 },
    music_prompt: { minRows: 3 },
    retention_focus: { minRows: 3 },
    secondary_subjects: { minRows: 3 },
};
const PROMPT_BUILDER_STATUS_WIDGETS = [
    ["contract", "prompt_contract"],
    ["task", "task_mode"],
    ["img", "reference_images"],
    ["vid", "reference_videos"],
    ["aud", "reference_audios"],
    ["clips", "shot_count"],
];
const PROMPT_BUILDER_SECTION_FIELDS = {
    identity: ["subject_description", "retention_focus", "secondary_subjects"],
    scene: ["global_prompt", "style_prompt", "soundscape_prompt", "music_prompt"],
    shot: ["shot_script"],
};
const PROMPT_BUILDER_STYLE_ID = "h3-prompt-builder-textarea-style";
const PROMPT_BUILDER_PANEL_WIDGET_NAME = "h3_prompt_builder_text_panel";
const PROMPT_BUILDER_NODE_TITLE_HEIGHT = 32;
const PROMPT_BUILDER_NODE_TOP_PADDING = 6;
const PROMPT_BUILDER_WIDGET_GAP = 4;
const PROMPT_BUILDER_WIDGET_FALLBACK_HEIGHT = 20;
const PROMPT_BUILDER_BOTTOM_PADDING = 10;
const PROMPT_BUILDER_MIN_NODE_HEIGHT = 160;
const MULTISHOT_ADVANCE_CONSOLE_PREFIX = "[Multishot-Advance]";
const MULTISHOT_ADVANCE_CONSOLE_PREFIX_STYLE = "color: cyan; font-weight: 700;";
const MULTISHOT_ADVANCE_LEGACY_PREFIX_RE = /^\s*\[(?:H3[^\]]*|MiniMax-H3[^\]]*)\]\s*/i;
let promptBuilderDomObserver = null;
let promptBuilderDomObserverTimer = null;

const STUDIO_ASPECT_RATIOS = {
    "1:1 (Square)": [1, 1],
    "2:3 (Portrait Photo)": [2, 3],
    "3:2 (Photo)": [3, 2],
    "3:4 (Portrait Standard)": [3, 4],
    "4:3 (Standard)": [4, 3],
    "9:16 (Portrait Widescreen)": [9, 16],
    "16:9 (Widescreen)": [16, 9],
    "21:9 (Ultrawide)": [21, 9],
};

// KursatAs 2026-08-23: seed_per_shot was inserted at index 8 in v1.2.
const SEED_PER_SHOT_INDEX = 8;

function h3Console(method, message, ...args) {
    const text = String(message ?? "").replace(MULTISHOT_ADVANCE_LEGACY_PREFIX_RE, "");
    const fn = console?.[method] || console?.log;
    fn?.call(console,
        `%c${MULTISHOT_ADVANCE_CONSOLE_PREFIX}%c ${text}`,
        MULTISHOT_ADVANCE_CONSOLE_PREFIX_STYLE,
        "",
        ...args);
}

function repairLegacyLayout(node) {
    const wv = node?.widgets_values;
    if (!Array.isArray(wv) || wv.length <= SEED_PER_SHOT_INDEX) return false;
    if (typeof wv[SEED_PER_SHOT_INDEX] === "boolean") return false;
    // KursatAs 2026-08-23: Restore the missing boolean before old memory values.
    wv.splice(SEED_PER_SHOT_INDEX, 0, true);
    return true;
}

function closestStudioAspect(width, height) {
    const target = Number(width) / Math.max(Number(height), 1);
    let best = "3:4 (Portrait Standard)";
    let bestDelta = Infinity;
    for (const [name, [w, h]] of Object.entries(STUDIO_ASPECT_RATIOS)) {
        const delta = Math.abs(Math.log(target / (w / h)));
        if (delta < bestDelta) {
            best = name;
            bestDelta = delta;
        }
    }
    return best;
}

function repairMultishotAdvanceControlsLayout(node) {
    const wv = node?.widgets_values;
    if (!Array.isArray(wv)) return false;
    let changed = false;
    if (typeof wv[0] === "string") {
        const named = node?.widgets_values_named ?? {};
        const legacyMultiple = Number(wv[2]);
        const hasLegacyMultiple = Object.prototype.hasOwnProperty.call(
            named, "multiple") || (
            Number.isInteger(legacyMultiple)
            && legacyMultiple >= 32
            && legacyMultiple <= 256
            && legacyMultiple % 32 === 0
            && ((wv[5] === "fixed"
                    && typeof wv[7] === "string"
                    && typeof wv[8] === "string")
                || (typeof wv[5] === "string"
                    && wv[5] !== "fixed"
                    && typeof wv[6] === "string"))
        );
        if (hasLegacyMultiple) {
            // H3 now owns a fixed 32-pixel grid; remove the retired widget.
            wv.splice(2, 1);
            delete named.multiple;
            delete node?.properties?.h3_advance_widget_values?.multiple;
            delete node?.properties?.ue_properties
                ?.widget_ue_connectable?.multiple;
            changed = true;
        }
        if (typeof wv[4] === "string" && wv[4] !== "fixed"
                && typeof wv[5] === "string") {
            // Repair saves created before Controls owned seed.
            wv.splice(3, 0, 0, "fixed");
            changed = true;
        }
        return changed;
    }
    const named = node?.widgets_values_named ?? {};
    const width = Number(named.width ?? wv[0] ?? 896);
    const height = Number(named.height ?? wv[1] ?? 1184);
    const aspect = closestStudioAspect(width, height);
    const megapixels = Math.max(0.1, Math.min(16,
        Math.round((width * height / 1024 / 1024) * 100) / 100));
    const frames = named.frames_per_shot ?? wv[2] ?? 243;
    const seed = named.seed ?? 0;
    const steps = named.steps ?? wv[3] ?? 12;
    const sampler = named.sampler_name ?? wv[4] ?? "euler";
    const scheduler = named.scheduler ?? wv[5] ?? "beta";
    const shots = named.shot_count ?? wv[6] ?? 0;
    const filePrompts = named.use_file_prompts ?? wv[7] ?? false;
    const takeSeconds = named.take_seconds ?? wv[8] ?? 0;
    const window = named.window ?? wv[9] ?? "auto";
    const pinFrames = named.pin_frames ?? wv[10] ?? 22;
    // KursatAs 2026-08-23: Convert legacy dimensions before restoration.
    node.widgets_values = [aspect, megapixels, frames, seed, "fixed", steps,
        sampler, scheduler, shots, filePrompts, takeSeconds, window, pinFrames];
    return true;
}

function widgetByName(node, name) {
    return node?.widgets?.find((w) => w?.name === name);
}

function isPromptBuilderNode(node) {
    const values = [
        node?.type,
        node?.comfyClass,
        node?.title,
        node?.constructor?.type,
        node?.constructor?.comfyClass,
        node?.constructor?.title,
    ].map((v) => String(v || ""));
    return values.some((v) => PROMPT_BUILDER_NODES.has(v))
        || values.some((v) => /h3.*prompt.*builder/i.test(v));
}

function isProjectNode(node) {
    const values = [
        node?.type,
        node?.comfyClass,
        node?.title,
        node?.constructor?.type,
        node?.constructor?.comfyClass,
        node?.constructor?.title,
    ].map((v) => String(v || ""));
    return values.some((v) => PROJECT_NODES.has(v))
        || values.some((v) => /h3.*advance.*project/i.test(v));
}

function isPromptBuilderNodeData(nodeData) {
    const values = [
        nodeData?.name,
        nodeData?.display_name,
        nodeData?.title,
    ].map((v) => String(v || ""));
    return values.some((v) => PROMPT_BUILDER_NODES.has(v))
        || values.some((v) => /h3.*prompt.*builder/i.test(v));
}

function promptBuilderWidgetInputName(input) {
    const name = String(input?.widget?.name ?? input?.name ?? "");
    return PROMPT_BUILDER_KNOWN_WIDGETS.has(name) ? name : "";
}

function promptBuilderSourceWidgetOrder(node, values) {
    const fromInputs = (node?.inputs ?? [])
        .map(promptBuilderWidgetInputName)
        .filter(Boolean);
    if (fromInputs.length) return fromInputs;

    const nativeSaved = node?.widgets_values_named;
    if (nativeSaved && typeof nativeSaved === "object") {
        const fromNames = Object.keys(nativeSaved).filter((name) =>
            PROMPT_BUILDER_KNOWN_WIDGETS.has(name));
        if (fromNames.length) return fromNames;
    }
    const saved = node?.properties?.[PROP];
    if (saved && typeof saved === "object") {
        const fromNames = Object.keys(saved).filter((name) =>
            PROMPT_BUILDER_KNOWN_WIDGETS.has(name));
        if (fromNames.length) return fromNames;
    }

    if ((values?.length ?? 0) >= PROMPT_BUILDER_LEGACY_WIDGET_ORDER.length) {
        return [...PROMPT_BUILDER_LEGACY_WIDGET_ORDER];
    }
    return PROMPT_BUILDER_PRE_COMPLIANCE_WIDGET_ORDER.slice(
        0, Math.min(values?.length ?? 0,
            PROMPT_BUILDER_PRE_COMPLIANCE_WIDGET_ORDER.length));
}

function promptBuilderSerializedOrder(widgetOrder, includePanel) {
    const result = [...widgetOrder];
    if (!includePanel) return result;
    const textIndex = result.indexOf("subject_description");
    if (textIndex >= 0) {
        result.splice(textIndex, 0, PROMPT_BUILDER_PANEL_SERIAL_SLOT);
    }
    return result;
}

function promptBuilderValueFor(name, valuesByName) {
    if (valuesByName.has(name)) return valuesByName.get(name);
    if (Object.prototype.hasOwnProperty.call(
        PROMPT_BUILDER_WIDGET_DEFAULTS, name)) {
        return PROMPT_BUILDER_WIDGET_DEFAULTS[name];
    }
    return null;
}

function remapTargetSlots(links, nodeId, oldInputs, newInputs) {
    if (!oldInputs.length || oldInputs.every((input, index) =>
        input === newInputs[index])) return false;
    const newSlots = new Map(newInputs.map((input, index) => [input, index]));
    const oldToNew = new Map(oldInputs.map((input, index) =>
        [index, newSlots.get(input)]));
    let changed = false;
    const items = Array.isArray(links) ? links : Object.values(links ?? {});
    for (const link of items) {
        if (Array.isArray(link)) {
            if (String(link[3]) !== String(nodeId)) continue;
            const targetSlot = oldToNew.get(Number(link[4]));
            if (targetSlot === undefined || targetSlot === link[4]) continue;
            link[4] = targetSlot;
            changed = true;
            continue;
        }
        if (!link || typeof link !== "object") continue;
        const targetIdKey = "target_id" in link ? "target_id" : "targetId";
        const targetSlotKey = "target_slot" in link ? "target_slot" : "targetSlot";
        if (!(targetIdKey in link) || !(targetSlotKey in link)
                || String(link[targetIdKey]) !== String(nodeId)) continue;
        const targetSlot = oldToNew.get(Number(link[targetSlotKey]));
        if (targetSlot === undefined || targetSlot === link[targetSlotKey]) continue;
        link[targetSlotKey] = targetSlot;
        changed = true;
    }
    return changed;
}

function repairPromptBuilderLayout(node, links) {
    const oldInputs = Array.isArray(node?.inputs) ? [...node.inputs] : [];
    const values = Array.isArray(node?.widgets_values)
        ? node.widgets_values : null;
    const sourceOrder = promptBuilderSourceWidgetOrder(node, values);
    const sourceSerializedOrder = promptBuilderSerializedOrder(
        sourceOrder, Boolean(values && values.length > sourceOrder.length));
    const valuesByName = new Map();
    for (let index = 0; values && index < values.length; index++) {
        const name = sourceSerializedOrder[index];
        if (name && name !== PROMPT_BUILDER_PANEL_SERIAL_SLOT) {
            valuesByName.set(name, values[index]);
        }
    }
    const nativeSaved = node?.widgets_values_named;
    if (nativeSaved && typeof nativeSaved === "object") {
        for (const [name, value] of Object.entries(nativeSaved)) {
            if (PROMPT_BUILDER_KNOWN_WIDGETS.has(name)) {
                valuesByName.set(name, value);
            }
        }
    }
    const saved = node?.properties?.[PROP];
    if (saved && typeof saved === "object") {
        for (const [name, value] of Object.entries(saved)) {
            if (PROMPT_BUILDER_KNOWN_WIDGETS.has(name)) {
                valuesByName.set(name, value);
            }
        }
    }

    let valuesChanged = false;
    if (values) {
        const targetValues = promptBuilderSerializedOrder(
            PROMPT_BUILDER_WIDGET_ORDER, true).map((name) =>
            name === PROMPT_BUILDER_PANEL_SERIAL_SLOT
                ? null : promptBuilderValueFor(name, valuesByName));
        valuesChanged = JSON.stringify(values) !== JSON.stringify(targetValues);
        node.widgets_values = targetValues;
    }

    const sockets = [];
    const knownWidgets = new Map();
    const unknownWidgets = [];
    for (const input of oldInputs) {
        const name = promptBuilderWidgetInputName(input);
        if (name) {
            if (!knownWidgets.has(name)) knownWidgets.set(name, []);
            knownWidgets.get(name).push(input);
        } else if (input?.widget) {
            unknownWidgets.push(input);
        } else {
            sockets.push(input);
        }
    }
    const orderedWidgets = [];
    for (const name of PROMPT_BUILDER_WIDGET_ORDER) {
        orderedWidgets.push(...(knownWidgets.get(name) ?? []));
    }
    const newInputs = [...sockets, ...orderedWidgets, ...unknownWidgets];
    const inputsChanged = oldInputs.length === newInputs.length
        && oldInputs.some((input, index) => input !== newInputs[index]);
    if (inputsChanged) node.inputs = newInputs;
    const linksChanged = inputsChanged
        && remapTargetSlots(links, node?.id, oldInputs, newInputs);

    if (values || nativeSaved || saved) {
        const canonicalSaved = {};
        for (const name of PROMPT_BUILDER_WIDGET_ORDER) {
            canonicalSaved[name] = promptBuilderValueFor(name, valuesByName);
        }
        for (const [name, value] of Object.entries(saved ?? {})) {
            if (!(name in canonicalSaved)) canonicalSaved[name] = value;
        }
        for (const [name, value] of Object.entries(nativeSaved ?? {})) {
            if (!(name in canonicalSaved)) canonicalSaved[name] = value;
        }
        node.widgets_values_named = {...canonicalSaved};
        node.properties = node.properties || {};
        node.properties[PROP] = canonicalSaved;
    }

    // KursatAs 2026-08-23: Migrate Prompt Builder values and links atomically.
    return valuesChanged || inputsChanged || linksChanged;
}

function projectWidgetInputName(input) {
    const name = String(input?.widget?.name ?? input?.name ?? "");
    return PROJECT_KNOWN_WIDGETS.has(name) ? name : "";
}

function projectSourceWidgetOrder(node, values) {
    const fromInputs = (node?.inputs ?? [])
        .map(projectWidgetInputName)
        .filter(Boolean);
    if (fromInputs.length) return fromInputs;

    const nativeSaved = node?.widgets_values_named;
    if (nativeSaved && typeof nativeSaved === "object") {
        const fromNames = Object.keys(nativeSaved).filter((name) =>
            PROJECT_KNOWN_WIDGETS.has(name));
        if (fromNames.length) return fromNames;
    }
    const saved = node?.properties?.[PROP];
    if (saved && typeof saved === "object") {
        const fromNames = Object.keys(saved).filter((name) =>
            PROJECT_KNOWN_WIDGETS.has(name));
        if (fromNames.length) return fromNames;
    }
    return PROJECT_LEGACY_WIDGET_ORDER.slice(
        0, Math.min(values?.length ?? 0, PROJECT_LEGACY_WIDGET_ORDER.length));
}

function projectValueFor(name, valuesByName) {
    if (valuesByName.has(name)) return valuesByName.get(name);
    return PROJECT_WIDGET_DEFAULTS[name];
}

function repairProjectLayout(node, links) {
    const oldInputs = Array.isArray(node?.inputs) ? [...node.inputs] : [];
    const values = Array.isArray(node?.widgets_values)
        ? node.widgets_values : null;
    const sourceOrder = projectSourceWidgetOrder(node, values);
    const valuesByName = new Map();
    for (let index = 0; values && index < values.length; index++) {
        const name = sourceOrder[index];
        if (name) valuesByName.set(name, values[index]);
    }

    const nativeSaved = node?.widgets_values_named;
    if (nativeSaved && typeof nativeSaved === "object") {
        for (const [name, value] of Object.entries(nativeSaved)) {
            if (PROJECT_KNOWN_WIDGETS.has(name)) valuesByName.set(name, value);
        }
    }
    const saved = node?.properties?.[PROP];
    if (saved && typeof saved === "object") {
        for (const [name, value] of Object.entries(saved)) {
            if (PROJECT_KNOWN_WIDGETS.has(name)) valuesByName.set(name, value);
        }
    }

    let valuesChanged = false;
    if (values) {
        const targetValues = PROJECT_WIDGET_ORDER.map((name) =>
            projectValueFor(name, valuesByName));
        valuesChanged = JSON.stringify(values) !== JSON.stringify(targetValues);
        node.widgets_values = targetValues;
    }

    const sockets = [];
    const knownWidgets = new Map();
    const unknownWidgets = [];
    let inputMetadataChanged = false;
    for (const input of oldInputs) {
        const name = projectWidgetInputName(input);
        if (name) {
            if (Object.prototype.hasOwnProperty.call(input, "shape")) {
                delete input.shape;
                inputMetadataChanged = true;
            }
            if (!knownWidgets.has(name)) knownWidgets.set(name, []);
            knownWidgets.get(name).push(input);
        } else if (input?.widget) {
            unknownWidgets.push(input);
        } else {
            sockets.push(input);
        }
    }
    const orderedWidgets = [];
    for (const name of PROJECT_WIDGET_ORDER) {
        orderedWidgets.push(...(knownWidgets.get(name) ?? []));
    }
    const newInputs = [...sockets, ...orderedWidgets, ...unknownWidgets];
    const inputsChanged = oldInputs.length === newInputs.length
        && oldInputs.some((input, index) => input !== newInputs[index]);
    if (inputsChanged) node.inputs = newInputs;
    const linksChanged = inputsChanged
        && remapTargetSlots(links, node?.id, oldInputs, newInputs);

    if (values || nativeSaved || saved) {
        const canonicalSaved = {};
        for (const name of PROJECT_WIDGET_ORDER) {
            canonicalSaved[name] = projectValueFor(name, valuesByName);
        }
        for (const [name, value] of Object.entries(saved ?? {})) {
            if (!(name in canonicalSaved)) canonicalSaved[name] = value;
        }
        for (const [name, value] of Object.entries(nativeSaved ?? {})) {
            if (!(name in canonicalSaved)) canonicalSaved[name] = value;
        }
        node.widgets_values_named = {...canonicalSaved};
        node.properties = node.properties || {};
        node.properties[PROP] = canonicalSaved;
    }

    // KursatAs 2026-08-23: Migrate Project values and links atomically.
    return valuesChanged || inputsChanged || linksChanged || inputMetadataChanged;
}

function isMultiLoaderNode(node) {
    const values = [
        node?.type,
        node?.comfyClass,
        node?.title,
        node?.constructor?.type,
        node?.constructor?.comfyClass,
        node?.constructor?.title,
    ].map((v) => String(v || ""));
    return values.some((v) => MULTILOADER_NODES.has(v))
        || values.some((v) => /h3.*multi.*loader/i.test(v));
}

// KursatAs 2026-08-29: Migrate older Multi Loader widget/output layouts while
// preserving their existing links and selected resource names.
function remapOriginSlots(links, nodeId, oldToNew) {
    let changed = false;
    const items = Array.isArray(links) ? links : Object.values(links ?? {});
    for (const link of items) {
        if (Array.isArray(link)) {
            if (String(link[1]) !== String(nodeId)) continue;
            const originSlot = oldToNew.get(Number(link[2]));
            if (originSlot === undefined || originSlot === link[2]) continue;
            link[2] = originSlot;
            changed = true;
            continue;
        }
        if (!link || typeof link !== "object") continue;
        const originIdKey = "origin_id" in link ? "origin_id" : "originId";
        const originSlotKey = "origin_slot" in link ? "origin_slot" : "originSlot";
        if (!(originIdKey in link) || !(originSlotKey in link)
                || String(link[originIdKey]) !== String(nodeId)) continue;
        const originSlot = oldToNew.get(Number(link[originSlotKey]));
        if (originSlot === undefined || originSlot === link[originSlotKey]) continue;
        link[originSlotKey] = originSlot;
        changed = true;
    }
    return changed;
}

function repairMultiLoaderLayout(node, links) {
    if (!isMultiLoaderNode(node)) return false;
    const values = Array.isArray(node?.widgets_values)
        ? [...node.widgets_values] : [];
    const nativeSaved = node?.widgets_values_named;
    const persisted = node?.properties?.[PROP];
    const valuesByName = new Map();
    if (values.length === MULTILOADER_LEGACY_WIDGET_ORDER.length) {
        MULTILOADER_LEGACY_WIDGET_ORDER.forEach((name, index) =>
            valuesByName.set(name, values[index]));
    } else if (values.length === MULTILOADER_WIDGET_ORDER.length) {
        MULTILOADER_WIDGET_ORDER.forEach((name, index) =>
            valuesByName.set(name, values[index]));
    }
    for (const source of [persisted, nativeSaved]) {
        if (!source || typeof source !== "object") continue;
        for (const [name, value] of Object.entries(source)) {
            valuesByName.set(name, value);
        }
    }

    const legacyOutputs = Array.isArray(node?.outputs)
        && node.outputs.length === 4
        && String(node.outputs[1]?.type || "").toUpperCase() === "CLIP"
        && String(node.outputs[2]?.type || "").toUpperCase() === "VAE";
    const legacyWidgets = values.length === MULTILOADER_LEGACY_WIDGET_ORDER.length;
    const currentNamesNeedRepair = (
        values.length === MULTILOADER_WIDGET_ORDER.length
        && String(node?.inputs?.[3]?.name || "") !== "video_vae_name"
    ) || (
        Array.isArray(node?.outputs)
        && node.outputs.length === 4
        && String(node.outputs[1]?.name || "") !== "video_vae"
        && !legacyOutputs
    );
    if (!legacyOutputs && !legacyWidgets && !currentNamesNeedRepair) return false;

    const valueFor = (name, fallbackName, fallbackValue = null) => {
        if (valuesByName.has(name)) return valuesByName.get(name);
        if (fallbackName && valuesByName.has(fallbackName)) {
            return valuesByName.get(fallbackName);
        }
        return fallbackValue;
    };
    const canonical = {
        model_1_name: valueFor("model_1_name"),
        model_2_name: valueFor("model_2_name", "model_1_name"),
        model_3_name: valueFor("model_3_name", "model_2_name"),
        video_vae_name: valueFor("video_vae_name"),
        audio_vae_name: valueFor("audio_vae_name"),
        clip_name: valueFor("clip_name"),
        clip_type: valueFor("clip_type", null, "minimax"),
        mmproj_name: valueFor("mmproj_name", null, "(auto)"),
        active_model: valueFor("active_model", null, "model_1"),
        activation_reserve_gb: valueFor("activation_reserve_gb", null, -1),
    };
    if (!MULTILOADER_MODEL_SLOTS.includes(String(canonical.active_model))) {
        canonical.active_model = "model_1";
    }
    node.widgets_values = MULTILOADER_WIDGET_ORDER.map((name) => canonical[name]);
    node.widgets_values_named = {...canonical};
    node.properties = node.properties || {};
    node.properties[PROP] = {...canonical};

    if (!legacyWidgets && Array.isArray(node?.inputs) && node.inputs[3]) {
        // KursatAs 2026-08-29: The video project has one video VAE channel;
        // repair its saved input identity in place without shifting links.
        node.inputs[3].name = "video_vae_name";
        node.inputs[3].localized_name = "video_vae_name";
        if (node.inputs[3].widget && typeof node.inputs[3].widget === "object") {
            node.inputs[3].widget.name = "video_vae_name";
        }
    }

    const connectable = node.properties?.ue_properties?.widget_ue_connectable;
    if (connectable && typeof connectable === "object") {
        for (const name of Object.keys(connectable)) delete connectable[name];
        for (const name of MULTILOADER_WIDGET_ORDER) connectable[name] = true;
    }

    if (legacyOutputs) {
        const [model, clip, videoVae, audioVae] = node.outputs;
        node.outputs = [
            {...model, name: "model", type: "MODEL"},
            {...videoVae, name: "video_vae", type: "VAE"},
            {...audioVae, name: "audio_vae", type: "VAE"},
            {...clip, name: "clip", type: "CLIP"},
        ];
        remapOriginSlots(links, node?.id, new Map([
            [0, 0], [1, 3], [2, 1], [3, 2],
        ]));
    } else if (Array.isArray(node?.outputs) && node.outputs.length === 4) {
        const [model, videoVae, audioVae, clip] = node.outputs;
        node.outputs = [
            {...model, name: "model", type: "MODEL"},
            {...videoVae, name: "video_vae", type: "VAE"},
            {...audioVae, name: "audio_vae", type: "VAE"},
            {...clip, name: "clip", type: "CLIP"},
        ];
    }
    return true;
}

function setMultiLoaderModelWidgetState(widget, inactive) {
    if (!widget) return;
    widget.__h3MultiLoaderInactive = Boolean(inactive);
    widget.options = widget.options || {};
    // KursatAs 2026-08-23: Keep inactive model slots editable in Classic mode.
    widget.disabled = false;
    widget.readonly = false;
    widget.options.disabled = false;
    widget.options.readonly = false;
}

function installMultiLoaderStatusDraw(node) {
    if (!node || node.__h3MultiLoaderStatusDrawPatched) return;
    const originalDrawForeground = node.onDrawForeground;
    node.onDrawForeground = function (ctx) {
        const result = originalDrawForeground?.apply(this, arguments);
        if (!ctx || !isMultiLoaderNode(this) || !Array.isArray(this.size)) return result;
        const selected = String(
            widgetByName(this, "active_model")?.value || "model_1");
        const active = MULTILOADER_MODEL_SLOTS.includes(selected)
            ? selected : "model_1";
        const inactive = MULTILOADER_MODEL_SLOTS
            .filter((slot) => slot !== active)
            .join(", ");
        const y = Math.max(24, Number(this.size[1]) - 8);
        ctx.save();
        ctx.font = "11px sans-serif";
        ctx.fillStyle = H3_FLAT_THEME.accent;
        ctx.fillText(`active: ${active}`, 12, y);
        ctx.fillStyle = H3_FLAT_THEME.textMuted;
        ctx.fillText(`inactive: ${inactive}`, 108, y);
        ctx.restore();
        return result;
    };
    node.__h3MultiLoaderStatusDrawPatched = true;
}

function applyMultiLoaderModelState(node) {
    if (!isMultiLoaderNode(node)) return;
    installMultiLoaderStatusDraw(node);
    const activeWidget = widgetByName(node, "active_model");
    const selected = String(activeWidget?.value || "model_1");
    const active = MULTILOADER_MODEL_SLOTS.includes(selected)
        ? selected : "model_1";
    for (const slot of MULTILOADER_MODEL_SLOTS) {
        setMultiLoaderModelWidgetState(
            widgetByName(node, `${slot}_name`), active !== slot);
    }

    if (activeWidget && !activeWidget.__h3MultiLoaderCallbackPatched) {
        const originalCallback = activeWidget.callback;
        activeWidget.callback = function () {
            const result = originalCallback?.apply(this, arguments);
            applyMultiLoaderModelState(node);
            node?.setDirtyCanvas?.(true, true);
            app.graph?.setDirtyCanvas?.(true, true);
            return result;
        };
        activeWidget.__h3MultiLoaderCallbackPatched = true;
    }
    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

function ensurePromptBuilderStyle() {
    let style = document.getElementById(PROMPT_BUILDER_STYLE_ID);
    if (!(style instanceof HTMLStyleElement)) {
        style = document.createElement("style");
        style.id = PROMPT_BUILDER_STYLE_ID;
        document.head?.appendChild(style);
    }
    // KursatAs 2026-08-23: Refresh shared CSS after frontend hot reloads.
    style.textContent = `
        .h3-prompt-builder-panel {
            --h3-theme-main: ${H3_FLAT_THEME.title};
            --h3-theme-accent: ${H3_FLAT_THEME.accent};
            --h3-theme-body: ${H3_FLAT_THEME.body};
            --h3-theme-surface: ${H3_FLAT_THEME.surface};
            --h3-theme-surface-raised: ${H3_FLAT_THEME.surfaceRaised};
            --h3-theme-input: ${H3_FLAT_THEME.input};
            --h3-theme-border: ${H3_FLAT_THEME.border};
            --h3-theme-border-subtle: ${H3_FLAT_THEME.borderSubtle};
            --h3-theme-text: ${H3_FLAT_THEME.text};
            --h3-theme-text-muted: ${H3_FLAT_THEME.textMuted};
            width: 100%;
            box-sizing: border-box;
            padding: 0;
            border: 1px solid var(--h3-theme-border);
            border-top: 3px solid var(--h3-theme-main);
            border-radius: 0;
            background: var(--h3-theme-body);
            color: var(--h3-theme-text);
            font: 12px/1.35 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
        }
        .h3-prompt-builder-panel * {
            box-sizing: border-box;
            border-radius: 0 !important;
            box-shadow: none !important;
        }
        .h3-prompt-builder-brand {
            display: flex;
            align-items: stretch;
            min-height: 36px;
            border-bottom: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-body);
        }
        .h3-prompt-builder-brand-code {
            display: flex;
            align-items: center;
            padding: 0 12px;
            background: var(--h3-theme-main);
            color: var(--h3-theme-text);
            font-size: 10px;
            font-weight: 900;
            letter-spacing: .11em;
            white-space: nowrap;
        }
        .h3-prompt-builder-brand-title {
            display: flex;
            align-items: center;
            padding: 0 12px;
            color: var(--h3-theme-text);
            font-size: 13px;
            font-weight: 800;
            letter-spacing: .08em;
        }
        .h3-prompt-builder-brand-meta {
            display: flex;
            align-items: center;
            margin-left: auto;
            padding: 0 12px;
            border-left: 1px solid var(--h3-theme-border);
            color: var(--h3-theme-text-muted);
            font-size: 9.5px;
            letter-spacing: .09em;
            text-transform: uppercase;
            white-space: nowrap;
        }
        .h3-prompt-builder-status-strip {
            display: flex;
            align-items: stretch;
            min-height: 27px;
            overflow: hidden;
            border-bottom: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-surface);
        }
        .h3-prompt-builder-status-item {
            display: flex;
            align-items: center;
            gap: 5px;
            min-width: 0;
            padding: 5px 9px;
            border-left: 1px solid var(--h3-theme-border-subtle);
            white-space: nowrap;
        }
        .h3-prompt-builder-status-item:first-child {
            border-left: 0;
        }
        .h3-prompt-builder-status-key {
            color: var(--h3-theme-text-muted);
            font-size: 9px;
            font-weight: 700;
            letter-spacing: .07em;
            text-transform: uppercase;
        }
        .h3-prompt-builder-status-value {
            max-width: 120px;
            overflow: hidden;
            color: var(--h3-theme-text);
            font-size: 9.5px;
            font-weight: 700;
            text-overflow: ellipsis;
            text-transform: uppercase;
        }
        .h3-prompt-builder-section {
            margin: 0;
            border: 0;
            border-bottom: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-body);
        }
        .h3-prompt-builder-section:last-child {
            border-bottom: 0;
        }
        .h3-prompt-builder-section-header {
            display: flex;
            align-items: center;
            min-height: 30px;
            border-bottom: 1px solid var(--h3-theme-border);
            border-left: 3px solid var(--h3-theme-main);
            background: var(--h3-theme-surface-raised);
        }
        .h3-prompt-builder-section-index {
            width: 42px;
            padding: 0 8px;
            border-right: 1px solid var(--h3-theme-border);
            color: var(--h3-theme-accent);
            font: 800 10px/1 ui-monospace, SFMono-Regular, Consolas, monospace;
            letter-spacing: .08em;
            text-align: center;
        }
        .h3-prompt-builder-section-title {
            padding: 0 10px;
            color: var(--h3-theme-text);
            font-size: 10px;
            font-weight: 800;
            letter-spacing: .11em;
            text-transform: uppercase;
        }
        .h3-prompt-builder-section-note {
            margin-left: auto;
            padding: 0 10px;
            color: var(--h3-theme-text-muted);
            font-size: 9px;
            letter-spacing: .06em;
            text-transform: uppercase;
            white-space: nowrap;
        }
        .h3-prompt-builder-section-body {
            padding: 10px;
            background: var(--h3-theme-body);
        }
        .h3-prompt-builder-section-body.fields {
            padding: 0;
        }
        .h3-prompt-builder-load-row {
            display: block;
            margin: 0;
            padding: 0;
            border: 0;
            background: transparent;
        }
        .h3-prompt-builder-load-actions {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }
        .h3-prompt-builder-load-button {
            min-height: 30px;
            padding: 5px 12px;
            border: 1px solid var(--h3-theme-main);
            background: var(--h3-theme-main);
            color: var(--h3-theme-text);
            cursor: pointer;
            font: inherit;
            font-weight: 800;
            letter-spacing: .05em;
            text-transform: uppercase;
        }
        .h3-prompt-builder-load-button:hover {
            border-color: var(--h3-theme-accent);
            background: var(--h3-theme-accent);
        }
        .h3-prompt-builder-load-note {
            color: var(--h3-theme-text-muted);
            font-size: 10px;
            letter-spacing: .02em;
        }
        .h3-prompt-builder-preset-bank {
            margin: 0;
            padding: 0;
            border: 0;
            background: transparent;
        }
        .h3-prompt-builder-preset-grid {
            display: grid;
            grid-template-columns: minmax(0, .9fr) minmax(0, 1.1fr) minmax(0, 1fr);
            gap: 8px;
            margin: 0 0 9px;
        }
        .h3-prompt-builder-preset-field.full {
            grid-column: auto;
        }
        .h3-prompt-builder-preset-field label {
            display: block;
            margin: 0 0 4px;
            color: var(--h3-theme-text-muted);
            font-size: 9.5px;
            font-weight: 700;
            letter-spacing: .07em;
            text-transform: uppercase;
        }
        .h3-prompt-builder-preset-field input,
        .h3-prompt-builder-preset-field select {
            display: block;
            width: 100%;
            min-width: 0;
            min-height: 30px;
            padding: 5px 7px;
            border: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-input);
            color: var(--h3-theme-text);
            font: inherit;
        }
        .h3-prompt-builder-preset-field input:focus,
        .h3-prompt-builder-preset-field select:focus {
            outline: 0;
            border-color: var(--h3-theme-main);
        }
        .h3-prompt-builder-preset-field select {
            cursor: pointer;
        }
        .h3-prompt-builder-preset-buttons {
            display: flex;
            flex-wrap: wrap;
            gap: 7px;
            align-items: center;
        }
        .h3-prompt-builder-preset-button {
            min-height: 29px;
            padding: 4px 10px;
            border: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-surface-raised);
            color: var(--h3-theme-text);
            cursor: pointer;
            font: inherit;
            font-size: 10px;
            font-weight: 800;
            letter-spacing: .06em;
            text-transform: uppercase;
        }
        .h3-prompt-builder-preset-button.primary {
            border-color: var(--h3-theme-main);
            background: var(--h3-theme-main);
            color: var(--h3-theme-text);
        }
        .h3-prompt-builder-preset-button.danger {
            border-color: #e5484d;
            background: transparent;
            color: #ff8f91;
        }
        .h3-prompt-builder-preset-button:hover {
            border-color: var(--h3-theme-accent);
            background: var(--h3-theme-surface-raised);
        }
        .h3-prompt-builder-preset-button.primary:hover {
            background: var(--h3-theme-accent);
            color: var(--h3-theme-input);
        }
        .h3-prompt-builder-preset-button.danger:hover {
            border-color: #ff6469;
            background: #271315;
        }
        .h3-prompt-builder-preset-status {
            flex: 1 1 180px;
            min-width: 0;
            color: var(--h3-theme-text-muted);
            font-size: 10px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .h3-prompt-builder-panel-field {
            margin: 0;
            padding: 10px;
            border-bottom: 1px solid var(--h3-theme-border-subtle);
        }
        .h3-prompt-builder-panel-field:last-child {
            border-bottom: 0;
        }
        .h3-prompt-builder-panel-label {
            display: block;
            margin: 0 0 5px;
            color: var(--h3-theme-text-muted);
            font-size: 9.5px;
            font-weight: 800;
            letter-spacing: .09em;
            text-transform: uppercase;
        }
        .h3-prompt-builder-panel-textarea {
            display: block;
            width: 100%;
            max-width: 100%;
            min-width: 180px;
            resize: vertical !important;
            overflow: auto !important;
            padding: 8px;
            border: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-input);
            color: var(--h3-theme-text);
            font: 12px/1.42 ui-monospace, SFMono-Regular, Consolas, monospace;
            white-space: pre-wrap;
        }
        .h3-prompt-builder-panel-textarea:focus {
            outline: 0;
            border-color: var(--h3-theme-main);
        }
        .h3-prompt-builder-section.shot-script .h3-prompt-builder-panel-textarea {
            border-left: 3px solid var(--h3-theme-main);
            background: var(--h3-theme-input);
        }
        textarea.h3-prompt-builder-textarea,
        .h3-prompt-builder-textarea textarea {
            resize: vertical !important;
            overflow: auto !important;
            box-sizing: border-box !important;
            white-space: pre-wrap !important;
            line-height: 1.35 !important;
        }
        .h3-prompt-builder-field-row {
            align-items: stretch !important;
            height: var(--h3-prompt-builder-field-height) !important;
            min-height: var(--h3-prompt-builder-field-height) !important;
            max-height: none !important;
        }
        .h3-prompt-builder-field-row > div,
        .h3-prompt-builder-field-row .cursor-default,
        .h3-prompt-builder-field-row .relative,
        .h3-prompt-builder-field-row .min-w-0 {
            min-height: 100% !important;
        }
        .h3-prompt-builder-field-row textarea {
            resize: vertical !important;
            overflow: auto !important;
            min-height: calc(var(--h3-prompt-builder-field-height) - 4px) !important;
            max-height: 70vh !important;
        }
    `;
}

function stopCanvasEvent(event) {
    event.stopPropagation();
}

function markPromptBuilderDirty(node) {
    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
    app.canvas?.setDirty?.(true, true);
}

function promptBuilderHasNodeSize(node) {
    const size = node?.size;
    // KursatAs 2026-08-23: LiteGraph may store node.size as Float32Array.
    return size != null
        && Number.isFinite(Number(size[0]))
        && Number.isFinite(Number(size[1]));
}

function promptBuilderFieldRows(fieldName) {
    const rows = Number(PROMPT_BUILDER_TEXT_LAYOUT[fieldName]?.minRows);
    return Math.max(1, Number.isFinite(rows) ? rows : 3);
}

function promptBuilderFieldMinHeight(fieldName) {
    // KursatAs 2026-08-23: Textarea minimums follow each field's row count.
    return promptBuilderFieldRows(fieldName) * 20 + 18;
}

function elementOuterHeight(element) {
    if (!(element instanceof HTMLElement)) return 0;
    const style = window.getComputedStyle?.(element);
    const marginTop = Number.parseFloat(style?.marginTop || "0") || 0;
    const marginBottom = Number.parseFloat(style?.marginBottom || "0") || 0;
    // KursatAs 2026-08-23: Prefer unscaled layout height over canvas zoom units.
    const layoutHeight = Number(element.offsetHeight || element.clientHeight || 0);
    const fallbackHeight = Number(element.getBoundingClientRect?.().height || 0);
    return Math.ceil(layoutHeight || fallbackHeight) + marginTop + marginBottom;
}

function promptBuilderPanelFieldHeight(field) {
    if (!(field instanceof HTMLElement)) return 0;
    const style = window.getComputedStyle?.(field);
    const marginTop = Number.parseFloat(style?.marginTop || "0") || 0;
    const marginBottom = Number.parseFloat(style?.marginBottom || "0") || 0;
    const label = field.querySelector?.(".h3-prompt-builder-panel-label");
    const textarea = field.querySelector?.(".h3-prompt-builder-panel-textarea");
    let measured = marginTop + marginBottom;
    if (label instanceof HTMLElement) measured += elementOuterHeight(label);
    if (textarea instanceof HTMLTextAreaElement) {
        // KursatAs 2026-08-23: Measure the textarea during manual resizing.
        measured += elementOuterHeight(textarea);
    } else {
        measured += Math.ceil(field.offsetHeight || field.getBoundingClientRect?.().height || 0);
    }
    return measured;
}

function promptBuilderWidgetHeight(widget, nodeWidth) {
    if (!widget || widget.hidden || widget.options?.hidden) return 0;
    const direct = Number(widget.computedHeight ?? widget.options?.height ?? widget.height);
    if (Number.isFinite(direct) && direct > 0) return direct;
    try {
        const size = widget.computeSize?.(nodeWidth);
        const measured = Number(size?.[1]);
        if (Number.isFinite(measured) && measured > 0) return measured;
    } catch (_) {
        return PROMPT_BUILDER_WIDGET_FALLBACK_HEIGHT;
    }
    return PROMPT_BUILDER_WIDGET_FALLBACK_HEIGHT;
}

function promptBuilderFallbackPanelTop(node, panelWidget) {
    const nodeWidth = Number(node?.size?.[0]) || PROMPT_BUILDER_DEFAULT_SIZE[0];
    let y = PROMPT_BUILDER_NODE_TITLE_HEIGHT + PROMPT_BUILDER_NODE_TOP_PADDING;
    for (const widget of node?.widgets || []) {
        if (widget === panelWidget) break;
        const height = promptBuilderWidgetHeight(widget, nodeWidth);
        if (height > 0) y += height + PROMPT_BUILDER_WIDGET_GAP;
    }
    return y;
}

function promptBuilderPanelTop(node, panelWidget) {
    // KursatAs 2026-08-23: Prefer the current layout position during DOM resize.
    const direct = Number(panelWidget?.y ?? panelWidget?.last_y);
    if (Number.isFinite(direct) && direct > 0) return direct;
    return promptBuilderFallbackPanelTop(node, panelWidget);
}

function promptBuilderTargetNodeHeight(node, panelWidget, panelHeight) {
    const top = promptBuilderPanelTop(node, panelWidget);
    return Math.max(
        PROMPT_BUILDER_MIN_NODE_HEIGHT,
        Math.ceil(top + panelHeight + PROMPT_BUILDER_BOTTOM_PADDING));
}

function promptBuilderPanelHeight(root) {
    // KursatAs 2026-08-23: Measure content, not ComfyUI's stretched root slot.
    if (root instanceof HTMLElement) {
        const style = window.getComputedStyle?.(root);
        const paddingTop = Number.parseFloat(style?.paddingTop || "0") || 0;
        const paddingBottom = Number.parseFloat(style?.paddingBottom || "0") || 0;
        const borderTop = Number.parseFloat(style?.borderTopWidth || "0") || 0;
        const borderBottom = Number.parseFloat(style?.borderBottomWidth || "0") || 0;

        // KursatAs 2026-08-23: Count each direct editor block once.
        let measured = paddingTop + paddingBottom + borderTop + borderBottom;
        for (const child of root.children) {
            measured += elementOuterHeight(child);
        }
        if (measured > 0) return Math.ceil(measured);
    }
    return PROMPT_BUILDER_TEXT_FIELD_ORDER.reduce((total, fieldName) => {
        return total + promptBuilderFieldMinHeight(fieldName) + 34;
    }, 260);
}

function promptBuilderStatusValue(widgetName, value) {
    if (widgetName === "shot_count" && Number(value) === 0) return "auto";
    const text = String(value ?? "").trim();
    return (text || "-").replaceAll("_", " ");
}

function syncPromptBuilderStatusStrip(node) {
    const values = node?.__h3PromptBuilderStatusValues;
    if (!(values instanceof Map)) return;
    for (const [, widgetName] of PROMPT_BUILDER_STATUS_WIDGETS) {
        const target = values.get(widgetName);
        if (!(target instanceof HTMLElement)) continue;
        target.textContent = promptBuilderStatusValue(
            widgetName, widgetByName(node, widgetName)?.value);
    }
}

function installPromptBuilderStatusCallbacks(node) {
    for (const [, widgetName] of PROMPT_BUILDER_STATUS_WIDGETS) {
        const widget = widgetByName(node, widgetName);
        if (!widget || widget.__h3PromptBuilderStatusCallbackPatched) continue;
        const originalCallback = widget.callback;
        widget.callback = function () {
            const result = originalCallback?.apply(this, arguments);
            syncPromptBuilderStatusStrip(node);
            return result;
        };
        widget.__h3PromptBuilderStatusCallbackPatched = true;
    }
}

function createPromptBuilderBrand() {
    const brand = document.createElement("div");
    brand.className = "h3-prompt-builder-brand";

    const code = document.createElement("span");
    code.className = "h3-prompt-builder-brand-code";
    code.textContent = "H3 / ADVANCE";

    const title = document.createElement("span");
    title.className = "h3-prompt-builder-brand-title";
    title.textContent = "PROMPT BUILDER";

    const meta = document.createElement("span");
    meta.className = "h3-prompt-builder-brand-meta";
    meta.textContent = "FLAT PROMPT EDITOR";
    brand.append(code, title, meta);
    return brand;
}

function createPromptBuilderStatusStrip(node) {
    const strip = document.createElement("div");
    strip.className = "h3-prompt-builder-status-strip";
    node.__h3PromptBuilderStatusValues = new Map();

    for (const [key, widgetName] of PROMPT_BUILDER_STATUS_WIDGETS) {
        const item = document.createElement("span");
        item.className = "h3-prompt-builder-status-item";

        const keyElement = document.createElement("span");
        keyElement.className = "h3-prompt-builder-status-key";
        keyElement.textContent = key;

        const valueElement = document.createElement("span");
        valueElement.className = "h3-prompt-builder-status-value";
        item.append(keyElement, valueElement);
        strip.append(item);
        node.__h3PromptBuilderStatusValues.set(widgetName, valueElement);
    }
    installPromptBuilderStatusCallbacks(node);
    syncPromptBuilderStatusStrip(node);
    return strip;
}

function createPromptBuilderFlatSection(index, title, note, className = "") {
    const section = document.createElement("section");
    section.className = `h3-prompt-builder-section ${className}`.trim();

    const header = document.createElement("div");
    header.className = "h3-prompt-builder-section-header";

    const indexElement = document.createElement("span");
    indexElement.className = "h3-prompt-builder-section-index";
    indexElement.textContent = String(index).padStart(2, "0");

    const titleElement = document.createElement("span");
    titleElement.className = "h3-prompt-builder-section-title";
    titleElement.textContent = title;

    const noteElement = document.createElement("span");
    noteElement.className = "h3-prompt-builder-section-note";
    noteElement.textContent = note;

    const body = document.createElement("div");
    body.className = "h3-prompt-builder-section-body";
    header.append(indexElement, titleElement, noteElement);
    section.append(header, body);
    return { section, body };
}

function syncPromptBuilderDomPanelFromWidgets(node) {
    syncPromptBuilderStatusStrip(node);
    const textareas = node?.__h3PromptBuilderTextareas;
    if (!textareas) return;
    for (const [fieldName, textarea] of textareas.entries()) {
        const source = widgetByName(node, fieldName);
        const next = String(source?.value ?? "");
        if (textarea.value !== next) textarea.value = next;
    }
    markPromptBuilderDirty(node);
}

function syncPromptBuilderWidgetFromTextarea(node, fieldName, textarea) {
    const widget = widgetByName(node, fieldName);
    if (!widget) return;
    const previous = widget.value;
    widget.value = textarea.value;
    widget.callback?.call(widget, textarea.value);
    node?.onWidgetChanged?.(fieldName, textarea.value, previous, widget);
    markPromptBuilderDirty(node);
}

function collapseNativePromptTextWidget(widget) {
    if (!widget || widget.__h3PromptBuilderCollapsed) return;
    widget.__h3PromptBuilderCollapsed = true;
    widget.hidden = true;
    widget.options = widget.options || {};
    widget.options.hidden = true;
    widget.__h3OriginalComputeSize = widget.computeSize;
    widget.__h3OriginalDraw = widget.draw;
    // KursatAs 2026-08-23: Keep serialization while replacing the canvas editor.
    widget.computeSize = () => [0, -4];
    widget.draw = () => undefined;
}

function placeWidgetBeforePromptText(node, widget) {
    if (!node?.widgets?.length || !widget) return;
    const widgetIndex = node.widgets.indexOf(widget);
    const targetIndex = node.widgets.findIndex((w) => w?.name === "subject_description");
    if (widgetIndex < 0 || targetIndex < 0 || widgetIndex === targetIndex - 1) return;
    node.widgets.splice(widgetIndex, 1);
    const insertIndex = node.widgets.findIndex((w) => w?.name === "subject_description");
    node.widgets.splice(Math.max(0, insertIndex), 0, widget);
}

function removeLegacyPromptBuilderLoadButton(node) {
    if (!Array.isArray(node?.widgets)) return;
    for (let i = node.widgets.length - 1; i >= 0; i--) {
        const widget = node.widgets[i];
        if (widget?.name === "Load project prompts" && widget?.type === "button") {
            node.widgets.splice(i, 1);
        }
    }
    delete node.__h3PromptBuilderLoadButton;
}

function requestPromptBuilderPanelResize(node) {
    if (!node?.__h3PromptBuilderPanelWidget) return;
    if (node.__h3PromptBuilderResizePending) return;
    node.__h3PromptBuilderResizePending = true;
    requestAnimationFrame(() => {
        node.__h3PromptBuilderResizePending = false;
        const widget = node.__h3PromptBuilderPanelWidget;
        const height = promptBuilderPanelHeight(node.__h3PromptBuilderPanelRoot);
        const currentNodeHeight = promptBuilderHasNodeSize(node)
            ? Number(node.size[1]) || 0
            : 0;
        const queuedTextareaDelta = Number(node.__h3PromptBuilderTextareaHeightDelta) || 0;
        node.__h3PromptBuilderTextareaHeightDelta = 0;

        let targetHeight = promptBuilderHasNodeSize(node)
            ? promptBuilderTargetNodeHeight(node, widget, height)
            : 0;

        // KursatAs 2026-08-23: Apply negative deltas because LiteGraph will not.
        if (queuedTextareaDelta < -0.5 && currentNodeHeight > 0) {
            targetHeight = Math.max(
                PROMPT_BUILDER_MIN_NODE_HEIGHT,
                Math.ceil(currentNodeHeight + queuedTextareaDelta));
            node.__h3PromptBuilderShrinkTarget = {
                panelHeight: height,
                nodeHeight: targetHeight,
            };
        } else if (queuedTextareaDelta > 0.5) {
            delete node.__h3PromptBuilderShrinkTarget;
        } else {
            const shrinkTarget = node.__h3PromptBuilderShrinkTarget;
            if (shrinkTarget
                && Math.abs((Number(shrinkTarget.panelHeight) || 0) - height) < 1) {
                targetHeight = Number(shrinkTarget.nodeHeight) || targetHeight;
            } else if (shrinkTarget) {
                delete node.__h3PromptBuilderShrinkTarget;
            }
        }
        if (widget.__h3PromptBuilderSizedOnce
            && Math.abs((Number(widget.__h3LastHeight) || 0) - height) < 1
            && Math.abs((Number(widget.__h3LastTargetHeight) || 0) - targetHeight) < 1
            && Math.abs(currentNodeHeight - targetHeight) < 1) {
            return;
        }
        widget.__h3LastHeight = height;
        widget.__h3LastTargetHeight = targetHeight;
        widget.computedHeight = height;
        widget.options = widget.options || {};
        widget.options.getHeight = () => widget.__h3LastHeight || promptBuilderPanelHeight(node.__h3PromptBuilderPanelRoot);
        widget.options.getMinHeight = () => widget.__h3LastHeight || promptBuilderPanelHeight(node.__h3PromptBuilderPanelRoot);
        widget.options.getMaxHeight = () => widget.__h3LastHeight || promptBuilderPanelHeight(node.__h3PromptBuilderPanelRoot);
        if (node.__h3PromptBuilderPanelRoot instanceof HTMLElement) {
            node.__h3PromptBuilderPanelRoot.style.minHeight = `${height}px`;
            node.__h3PromptBuilderPanelRoot.style.height = `${height}px`;
        }
        if (promptBuilderHasNodeSize(node)) {
            const width = Number(node.size[0]) || PROMPT_BUILDER_DEFAULT_SIZE[0];
            // KursatAs 2026-08-23: Avoid computeSize feedback during restoration.
            if (targetHeight > 0 && Math.abs((Number(node.size[1]) || 0) - targetHeight) > 1) {
                node.setSize?.([width, targetHeight]);
            }
        }
        widget.__h3PromptBuilderSizedOnce = true;
        markPromptBuilderDirty(node);
    });
}

function queuePromptBuilderTextareaResize(node, textarea) {
    if (!(textarea instanceof HTMLTextAreaElement)) return;
    const observedHeight = Math.ceil(textarea.offsetHeight || 0);
    const previousHeight = Number(textarea.__h3PromptBuilderObservedHeight);
    textarea.__h3PromptBuilderObservedHeight = observedHeight;

    if (Number.isFinite(previousHeight) && observedHeight > 0) {
        const delta = observedHeight - previousHeight;
        if (Math.abs(delta) >= 1) {
            node.__h3PromptBuilderTextareaHeightDelta =
                (Number(node.__h3PromptBuilderTextareaHeightDelta) || 0) + delta;
        }
    }

    requestPromptBuilderPanelResize(node);
    setTimeout(() => requestPromptBuilderPanelResize(node), 80);
}

function createPromptBuilderPanelTextarea(node, fieldName) {
    const field = document.createElement("div");
    field.className = "h3-prompt-builder-panel-field";

    const label = document.createElement("label");
    label.className = "h3-prompt-builder-panel-label";
    label.textContent = PROMPT_BUILDER_TEXT_FIELD_LABELS[fieldName] || fieldName;

    const textarea = document.createElement("textarea");
    textarea.className = "h3-prompt-builder-panel-textarea";
    textarea.dataset.h3Field = fieldName;
    textarea.setAttribute("data-capture-wheel", "true");
    textarea.spellcheck = false;
    textarea.rows = promptBuilderFieldRows(fieldName);
    textarea.style.minHeight = `${promptBuilderFieldMinHeight(fieldName)}px`;
    textarea.value = String(widgetByName(node, fieldName)?.value ?? "");

    for (const eventName of ["pointerdown", "pointermove", "pointerup", "wheel", "keydown"]) {
        textarea.addEventListener(eventName, stopCanvasEvent);
    }
    textarea.addEventListener("input", () => {
        syncPromptBuilderWidgetFromTextarea(node, fieldName, textarea);
    });
    textarea.addEventListener("change", () => {
        syncPromptBuilderWidgetFromTextarea(node, fieldName, textarea);
    });

    if (typeof ResizeObserver !== "undefined") {
        const observer = new ResizeObserver(() => {
            queuePromptBuilderTextareaResize(node, textarea);
        });
        observer.observe(textarea);
    }

    field.append(label, textarea);
    return { field, textarea };
}

function wirePromptBuilderDomControl(element) {
    if (!(element instanceof HTMLElement)) return element;
    for (const eventName of ["pointerdown", "pointermove", "pointerup", "wheel", "keydown"]) {
        element.addEventListener(eventName, stopCanvasEvent);
    }
    return element;
}

function promptBuilderPresetUi(node) {
    node.properties = node.properties || {};
    const current = node.properties[PROMPT_BUILDER_PRESET_UI_PROP];
    if (current && typeof current === "object") return current;
    const fresh = { category: "", name: "", selectedId: "" };
    node.properties[PROMPT_BUILDER_PRESET_UI_PROP] = fresh;
    return fresh;
}

function promptBuilderPresetApi(path, body) {
    const opts = body
        ? {
            method: "POST",
            body: JSON.stringify(body),
            headers: { "Content-Type": "application/json" },
        }
        : {};
    return api.fetchApi(`/h3_multishot_advance/prompt_presets${path}`, opts)
        .then(async (response) => {
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data?.ok) {
                throw new Error(data?.error || `request failed (${response.status})`);
            }
            return data;
        });
}

function promptBuilderPresetCategoryFilter(value) {
    const text = String(value || "").trim();
    if (!text || /^all(?: categories)?$/i.test(text)) return "";
    return text;
}

function promptBuilderPresetCategoryForSave(value) {
    return promptBuilderPresetCategoryFilter(value) || PROMPT_BUILDER_PRESET_UNCATEGORIZED;
}

function promptBuilderPresetSameText(a, b) {
    return String(a || "").trim().toLocaleLowerCase()
        === String(b || "").trim().toLocaleLowerCase();
}

function promptBuilderPresetStateFromWidgets(node) {
    const state = {};
    for (const fieldName of PROMPT_BUILDER_PRESET_FIELDS) {
        const widget = widgetByName(node, fieldName);
        if (!widget) continue;
        state[fieldName] = widget.value ?? "";
    }
    return state;
}

function setPromptBuilderPresetFields(node, state) {
    let applied = 0;
    const safeState = state && typeof state === "object" ? state : {};
    for (const name of PROMPT_BUILDER_PRESET_FIELDS) {
        if (name in safeState && setWidgetValue(node, name, safeState[name])) applied++;
    }
    syncPromptBuilderDomPanelFromWidgets(node);
    markPromptBuilderDirty(node);
    schedulePromptBuilderTextLayout(node);
    return applied;
}

function findPromptBuilderPresetRecord(controls, category, name) {
    return (controls?.records || []).find((record) =>
        promptBuilderPresetSameText(record.category, category)
        && promptBuilderPresetSameText(record.name, name));
}

function findPromptBuilderPresetRecordById(controls, id) {
    return (controls?.records || []).find((record) =>
        String(record.id || "") === String(id || ""));
}

function setPromptBuilderPresetStatus(node, text, isError = false) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls?.status) return;
    controls.status.textContent = text || "";
    controls.status.style.color = isError ? "#ff8f91" : H3_FLAT_THEME.textMuted;
    requestPromptBuilderPanelResize(node);
}

function clearPromptBuilderPresetSelection(node, message) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return;
    controls.presetSelect.value = "";
    controls.nameInput.value = "";
    const ui = promptBuilderPresetUi(node);
    ui.selectedId = "";
    ui.name = "";
    setPromptBuilderPresetStatus(node, message || "Preset selection cleared.");
    storePromptBuilderPresetUi(node);
}

function storePromptBuilderPresetUi(node) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return;
    const ui = promptBuilderPresetUi(node);
    ui.category = controls.categoryInput?.value || "";
    ui.name = controls.nameInput?.value || "";
    ui.selectedId = controls.presetSelect?.value || "";
}

function paintPromptBuilderPresetOptions(node) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return;
    const ui = promptBuilderPresetUi(node);
    const filter = promptBuilderPresetCategoryFilter(controls.categoryInput.value);
    const selectedId = controls.presetSelect.value || ui.selectedId || "";
    const records = (controls.records || []).filter((record) =>
        !filter || promptBuilderPresetSameText(record.category, filter));

    controls.categoryDatalist.replaceChildren(
        ...(controls.categories || []).map((category) => {
            const option = document.createElement("option");
            option.value = category;
            return option;
        }));

    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = records.length
        ? "(select prompt preset)"
        : "(no presets in this category)";
    controls.presetSelect.replaceChildren(placeholder);
    for (const record of records) {
        const option = document.createElement("option");
        option.value = record.id;
        option.textContent = filter ? record.name : `${record.category} / ${record.name}`;
        option.title = record.preview || "";
        controls.presetSelect.append(option);
    }
    if (selectedId && records.some((record) => record.id === selectedId)) {
        controls.presetSelect.value = selectedId;
    } else {
        controls.presetSelect.value = "";
        ui.selectedId = "";
    }
    storePromptBuilderPresetUi(node);
    requestPromptBuilderPanelResize(node);
}

async function refreshPromptBuilderPresetBank(node, options = {}) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return;
    try {
        const data = await promptBuilderPresetApi("");
        controls.records = data.presets || [];
        controls.categories = data.categories || [];
        if (!options.silent) {
            setPromptBuilderPresetStatus(
                node,
                controls.records.length
                    ? `${controls.records.length} preset(s) ready`
                    : "No prompt presets saved yet");
        }
        paintPromptBuilderPresetOptions(node);
    } catch (error) {
        setPromptBuilderPresetStatus(
            node,
            `Preset bank unavailable: ${error?.message || error}`,
            true);
    }
}

function selectedPromptBuilderPresetRecord(node) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return null;
    const selected = findPromptBuilderPresetRecordById(
        controls, controls.presetSelect.value);
    if (selected) return selected;
    const category = promptBuilderPresetCategoryForSave(
        controls.categoryInput.value);
    const name = String(controls.nameInput.value || "").trim();
    return findPromptBuilderPresetRecord(controls, category, name);
}

async function loadPromptBuilderPreset(node) {
    const controls = node?.__h3PromptPresetControls;
    const record = selectedPromptBuilderPresetRecord(node);
    const category = record?.category || promptBuilderPresetCategoryForSave(
        controls?.categoryInput?.value);
    const name = record?.name || String(controls?.nameInput?.value || "").trim();
    if (!name) {
        setPromptBuilderPresetStatus(node, "Select a preset or enter a preset name.", true);
        return;
    }
    try {
        const data = await promptBuilderPresetApi("/load", { category, name });
        const preset = data.preset || {};
        const applied = setPromptBuilderPresetFields(node, preset.builder_state || {});
        controls.categoryInput.value = preset.category || category;
        controls.nameInput.value = preset.name || name;
        paintPromptBuilderPresetOptions(node);
        const match = findPromptBuilderPresetRecord(
            controls, controls.categoryInput.value, controls.nameInput.value);
        controls.presetSelect.value = match?.id || "";
        storePromptBuilderPresetUi(node);
        setPromptBuilderPresetStatus(
            node,
            `Loaded preset "${controls.nameInput.value}" (${applied} field(s)); project was not changed.`);
        h3Console("info", `Prompt Builder loaded preset '${controls.nameInput.value}' from category '${controls.categoryInput.value}'.`);
    } catch (error) {
        setPromptBuilderPresetStatus(node, `Load failed: ${error?.message || error}`, true);
    }
}

async function savePromptBuilderPreset(node) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return;
    const category = promptBuilderPresetCategoryForSave(controls.categoryInput.value);
    const name = String(controls.nameInput.value || "").trim();
    if (!name) {
        setPromptBuilderPresetStatus(node, "Enter a preset name before saving.", true);
        controls.nameInput.focus();
        return;
    }
    const existing = findPromptBuilderPresetRecord(controls, category, name);
    if (existing && !confirm(
        `Overwrite prompt preset "${name}" in category "${category}"?\n\nProject prompts are not touched.`)) {
        setPromptBuilderPresetStatus(node, "Save cancelled.");
        return;
    }
    try {
        const data = await promptBuilderPresetApi("/save", {
            category,
            name,
            builder_state: promptBuilderPresetStateFromWidgets(node),
        });
        controls.records = data.presets || controls.records || [];
        controls.categories = data.categories || controls.categories || [];
        controls.categoryInput.value = data.preset?.category || category;
        controls.nameInput.value = data.preset?.name || name;
        controls.presetSelect.value = data.preset?.id || "";
        paintPromptBuilderPresetOptions(node);
        const match = findPromptBuilderPresetRecord(
            controls, controls.categoryInput.value, controls.nameInput.value);
        controls.presetSelect.value = match?.id || data.preset?.id || "";
        storePromptBuilderPresetUi(node);
        setPromptBuilderPresetStatus(
            node,
            `${existing ? "Updated" : "Saved"} preset "${controls.nameInput.value}"`);
        h3Console("info", `Prompt Builder saved preset '${controls.nameInput.value}' in category '${controls.categoryInput.value}'.`);
    } catch (error) {
        setPromptBuilderPresetStatus(node, `Save failed: ${error?.message || error}`, true);
    }
}

async function deletePromptBuilderPreset(node) {
    const controls = node?.__h3PromptPresetControls;
    if (!controls) return;
    const record = selectedPromptBuilderPresetRecord(node);
    const category = record?.category || promptBuilderPresetCategoryForSave(
        controls.categoryInput.value);
    const name = record?.name || String(controls.nameInput.value || "").trim();
    if (!name) {
        setPromptBuilderPresetStatus(node, "Select a preset before deleting.", true);
        return;
    }
    if (!confirm(
        `Delete prompt preset "${name}" from category "${category}"?\n\nThis does not delete any project.`)) {
        setPromptBuilderPresetStatus(node, "Delete cancelled.");
        return;
    }
    try {
        const data = await promptBuilderPresetApi("/delete", { category, name });
        controls.records = data.presets || [];
        controls.categories = data.categories || [];
        controls.presetSelect.value = "";
        controls.nameInput.value = "";
        paintPromptBuilderPresetOptions(node);
        storePromptBuilderPresetUi(node);
        setPromptBuilderPresetStatus(node, `Deleted preset "${name}"`);
        h3Console("info", `Prompt Builder deleted preset '${name}' from category '${category}'.`);
    } catch (error) {
        setPromptBuilderPresetStatus(node, `Delete failed: ${error?.message || error}`, true);
    }
}

function createPromptBuilderPresetBank(node) {
    const ui = promptBuilderPresetUi(node);
    const root = document.createElement("div");
    root.className = "h3-prompt-builder-preset-bank";

    const grid = document.createElement("div");
    grid.className = "h3-prompt-builder-preset-grid";

    const datalistId = `h3-prompt-preset-categories-${Math.random().toString(36).slice(2, 9)}`;
    const categoryDatalist = document.createElement("datalist");
    categoryDatalist.id = datalistId;

    const categoryField = document.createElement("div");
    categoryField.className = "h3-prompt-builder-preset-field";
    const categoryLabel = document.createElement("label");
    categoryLabel.textContent = "category";
    const categoryInput = wirePromptBuilderDomControl(document.createElement("input"));
    categoryInput.type = "text";
    categoryInput.placeholder = "All categories or new category";
    categoryInput.setAttribute("list", datalistId);
    categoryInput.value = ui.category || "";
    categoryField.append(categoryLabel, categoryInput, categoryDatalist);

    const presetField = document.createElement("div");
    presetField.className = "h3-prompt-builder-preset-field";
    const presetLabel = document.createElement("label");
    presetLabel.textContent = "preset";
    const presetSelect = wirePromptBuilderDomControl(document.createElement("select"));
    presetField.append(presetLabel, presetSelect);

    const nameField = document.createElement("div");
    nameField.className = "h3-prompt-builder-preset-field full";
    const nameLabel = document.createElement("label");
    nameLabel.textContent = "save/load name";
    const nameInput = wirePromptBuilderDomControl(document.createElement("input"));
    nameInput.type = "text";
    nameInput.placeholder = "prompt_abc_01";
    nameInput.value = ui.name || "";
    nameField.append(nameLabel, nameInput);

    grid.append(categoryField, presetField, nameField);

    const buttons = document.createElement("div");
    buttons.className = "h3-prompt-builder-preset-buttons";
    const loadButton = wirePromptBuilderDomControl(document.createElement("button"));
    loadButton.type = "button";
    loadButton.className = "h3-prompt-builder-preset-button primary";
    loadButton.textContent = "Load Preset";
    const saveButton = wirePromptBuilderDomControl(document.createElement("button"));
    saveButton.type = "button";
    saveButton.className = "h3-prompt-builder-preset-button";
    saveButton.textContent = "Save Preset";
    const deleteButton = wirePromptBuilderDomControl(document.createElement("button"));
    deleteButton.type = "button";
    deleteButton.className = "h3-prompt-builder-preset-button danger";
    deleteButton.textContent = "Delete";
    const status = document.createElement("span");
    status.className = "h3-prompt-builder-preset-status";
    status.textContent = "Preset bank loading...";
    buttons.append(loadButton, saveButton, deleteButton, status);

    root.append(grid, buttons);

    node.__h3PromptPresetControls = {
        root,
        categoryInput,
        categoryDatalist,
        presetSelect,
        nameInput,
        status,
        records: [],
        categories: [],
    };

    categoryInput.addEventListener("input", () => {
        storePromptBuilderPresetUi(node);
        paintPromptBuilderPresetOptions(node);
    });
    nameInput.addEventListener("input", () => storePromptBuilderPresetUi(node));
    presetSelect.addEventListener("change", () => {
        const record = findPromptBuilderPresetRecordById(
            node.__h3PromptPresetControls, presetSelect.value);
        if (record) {
            categoryInput.value = record.category;
            nameInput.value = record.name;
            setPromptBuilderPresetStatus(node, record.preview || "Preset selected.");
        }
        storePromptBuilderPresetUi(node);
        paintPromptBuilderPresetOptions(node);
    });
    loadButton.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        loadPromptBuilderPreset(node);
    });
    saveButton.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        savePromptBuilderPreset(node);
    });
    deleteButton.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        deletePromptBuilderPreset(node);
    });
    setTimeout(() => refreshPromptBuilderPresetBank(node), 0);
    return root;
}

function ensurePromptBuilderPresetBank(node, panelRoot) {
    if (!(panelRoot instanceof HTMLElement)) return;
    const mount = panelRoot.querySelector(".h3-prompt-builder-preset-mount");
    if (!(mount instanceof HTMLElement)) return;
    const existingBanks = [
        ...panelRoot.querySelectorAll(".h3-prompt-builder-preset-bank"),
    ];
    const keep = node.__h3PromptPresetControls?.root instanceof HTMLElement
        && node.__h3PromptPresetControls.root.parentElement === mount
        ? node.__h3PromptPresetControls.root
        : null;

    // KursatAs 2026-08-23: Keep preset controls unique within their section.
    for (const bank of existingBanks) {
        if (bank !== keep) bank.remove();
    }

    if (keep instanceof HTMLElement) {
        return;
    }

    mount.append(createPromptBuilderPresetBank(node));
}

function installPromptBuilderTextPanel(node) {
    if (!isPromptBuilderNode(node)) return;
    capturePromptBuilderDefaults(node);
    ensurePromptBuilderStyle();
    removeLegacyPromptBuilderLoadButton(node);
    collapseNativePromptTextWidget(
        widgetByName(node, PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET));
    collapseNativePromptTextWidget(
        widgetByName(node, PROMPT_BUILDER_EXTERNAL_IMPORT_PAYLOAD_WIDGET));

    if (node.__h3PromptBuilderPanelWidget) {
        placeWidgetBeforePromptText(node, node.__h3PromptBuilderPanelWidget);
        ensurePromptBuilderPresetBank(node, node.__h3PromptBuilderPanelRoot);
        syncPromptBuilderDomPanelFromWidgets(node);
        for (const fieldName of PROMPT_BUILDER_TEXT_FIELD_ORDER) {
            collapseNativePromptTextWidget(widgetByName(node, fieldName));
        }
        requestPromptBuilderPanelResize(node);
        return;
    }

    const root = document.createElement("div");
    root.className = "h3-prompt-builder-panel";
    root.dataset.h3Theme = "flat-2026-08-22";
    root.addEventListener("pointerdown", stopCanvasEvent);
    root.addEventListener("pointermove", stopCanvasEvent);
    root.addEventListener("pointerup", stopCanvasEvent);
    root.addEventListener("wheel", stopCanvasEvent);

    // KursatAs 2026-08-23: Hidden Python widgets remain serialization carriers.
    root.append(createPromptBuilderBrand());
    root.append(createPromptBuilderStatusStrip(node));

    const projectSection = createPromptBuilderFlatSection(
        1, "PROJECT", "PROJECT-LOCAL RESTORE", "project");
    const loadRow = document.createElement("div");
    loadRow.className = "h3-prompt-builder-load-row";

    const loadActions = document.createElement("div");
    loadActions.className = "h3-prompt-builder-load-actions";

    const loadButton = document.createElement("button");
    loadButton.type = "button";
    loadButton.className = "h3-prompt-builder-load-button";
    loadButton.textContent = "LOAD PROJECT PROMPTS";
    loadButton.addEventListener("pointerdown", stopCanvasEvent);
    loadButton.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        loadPromptBuilderProject(node);
    });

    const loadNote = document.createElement("span");
    loadNote.className = "h3-prompt-builder-load-note";
    loadNote.textContent = "loads editable prompts from project_picker or project_name";
    loadActions.append(loadButton, loadNote);
    loadRow.append(loadActions);
    projectSection.body.append(loadRow);
    root.append(projectSection.section);

    const presetSection = createPromptBuilderFlatSection(
        2, "PRESETS", "GLOBAL TEMPLATES / PROMPTS ONLY", "presets");
    presetSection.body.classList.add("h3-prompt-builder-preset-mount");
    presetSection.body.append(createPromptBuilderPresetBank(node));
    root.append(presetSection.section);

    const identitySection = createPromptBuilderFlatSection(
        3, "SUBJECT DEFINITIONS", "RETENTION ANALYSIS", "identity");
    identitySection.body.classList.add("fields");

    const sceneSection = createPromptBuilderFlatSection(
        4, "DESCRIPTION + AUDIO", "OFFICIAL H3 OUTPUT SECTIONS", "scene");
    sceneSection.body.classList.add("fields");

    const shotSection = createPromptBuilderFlatSection(
        5, "TARGET DESCRIPTION", "INTEGRATED / DETAILED DESCRIPTION", "shot-script");
    shotSection.body.classList.add("fields");

    node.__h3PromptBuilderTextareas = new Map();
    for (const [sectionName, sectionBody] of [
        ["identity", identitySection.body],
        ["scene", sceneSection.body],
        ["shot", shotSection.body],
    ]) {
        for (const fieldName of PROMPT_BUILDER_SECTION_FIELDS[sectionName]) {
            const { field, textarea } = createPromptBuilderPanelTextarea(node, fieldName);
            node.__h3PromptBuilderTextareas.set(fieldName, textarea);
            sectionBody.append(field);
        }
    }
    root.append(identitySection.section, sceneSection.section, shotSection.section);

    const widget = node.addDOMWidget?.(PROMPT_BUILDER_PANEL_WIDGET_NAME, "prompt text fields", root, {
        serialize: false,
        hideOnZoom: false,
        getHeight: () => promptBuilderPanelHeight(root),
        getMinHeight: () => promptBuilderPanelHeight(root),
        getMaxHeight: () => promptBuilderPanelHeight(root),
    });
    if (!widget) return;

    widget.serialize = false;
    widget.options = widget.options || {};
    widget.options.serialize = false;
    widget.options.hideOnZoom = false;
    widget.__h3LastHeight = promptBuilderPanelHeight(root);
    widget.options.getHeight = () => widget.__h3LastHeight || promptBuilderPanelHeight(root);
    widget.options.getMinHeight = () => widget.__h3LastHeight || promptBuilderPanelHeight(root);
    widget.options.getMaxHeight = () => widget.__h3LastHeight || promptBuilderPanelHeight(root);
    widget.computedHeight = widget.__h3LastHeight;
    widget.computeSize = function (width) {
        const height = this.__h3LastHeight || promptBuilderPanelHeight(root);
        this.computedHeight = height;
        return [Math.max(width || 0, PROMPT_BUILDER_DEFAULT_SIZE[0] - 30), height];
    };
    node.__h3PromptBuilderPanelRoot = root;
    node.__h3PromptBuilderPanelWidget = widget;
    placeWidgetBeforePromptText(node, widget);
    for (const fieldName of PROMPT_BUILDER_TEXT_FIELD_ORDER) {
        collapseNativePromptTextWidget(widgetByName(node, fieldName));
    }

    // KursatAs 2026-08-23: Prevent native text widgets from overlapping the panel.
    syncPromptBuilderDomPanelFromWidgets(node);
    requestPromptBuilderPanelResize(node);
}

function applyPromptBuilderFlatNodeIdentity(node) {
    if (!isPromptBuilderNode(node)) return;
    // KursatAs 2026-08-23: Synchronize the canvas and DOM theme identities.
    node.color = H3_FLAT_THEME.title;
    node.bgcolor = H3_FLAT_THEME.body;
    node.boxcolor = H3_FLAT_THEME.accent;
    const boxShape = globalThis.LiteGraph?.BOX_SHAPE;
    if (boxShape !== undefined) node.shape = boxShape;
}

function findTextareaElements(widget) {
    const roots = [
        widget?.inputEl,
        widget?.element,
        widget?.textarea,
        widget?.textElement,
        widget?.domElement,
        widget?.domWidget?.element,
        widget?.domWidget?.inputEl,
        widget?.options?.inputEl,
        widget?.options?.element,
    ].filter(Boolean);

    const found = [];
    for (const root of roots) {
        if (root instanceof HTMLTextAreaElement) {
            found.push(root);
            continue;
        }
        if (root instanceof HTMLElement) {
            const nested = root.querySelectorAll?.("textarea");
            if (nested?.length) found.push(...nested);
        }
    }
    return [...new Set(found)];
}

function findTextareasByFieldLabel(fieldName) {
    if (!document?.querySelectorAll) return [];
    const found = [];
    for (const label of document.querySelectorAll("label")) {
        const labelText = String(label.textContent || "").trim();
        if (labelText !== fieldName) continue;

        const htmlFor = label.getAttribute("for");
        const direct = htmlFor ? document.getElementById(htmlFor) : null;
        if (direct instanceof HTMLTextAreaElement) {
            found.push(direct);
        }

        // KursatAs 2026-08-31: Keep label lookup inside a real widget row.
        // A generic two-parent fallback can resolve to ComfyUI's shared
        // div.isolate layer and accidentally search every mounted DOM widget.
        const row = label.closest?.(".grid-cols-subgrid");
        const nested = row?.querySelectorAll?.("textarea");
        if (nested?.length) found.push(...nested);
    }
    return [...new Set(found)];
}

function syncPromptBuilderFieldRow(textarea, fieldName, height) {
    const row = textarea?.closest?.(".grid-cols-subgrid");
    if (row instanceof HTMLElement) {
        row.classList.add("h3-prompt-builder-field-row");
        row.dataset.h3Field = fieldName;
        row.style.setProperty("--h3-prompt-builder-field-height", `${height + 4}px`);
        row.style.height = `${height + 4}px`;
        row.style.minHeight = `${height + 4}px`;
        row.style.maxHeight = "none";
        row.style.alignItems = "stretch";

        let el = textarea.parentElement;
        while (el && el !== row.parentElement) {
            if (el instanceof HTMLElement) {
                el.style.minHeight = "100%";
            }
            if (el === row) break;
            el = el.parentElement;
        }
    }
}

function stylePromptBuilderTextarea(textarea, fieldName, minHeight) {
    if (!(textarea instanceof HTMLTextAreaElement)) return;
    if (textarea.classList.contains("h3-prompt-builder-panel-textarea")) return;
    textarea.classList.add("h3-prompt-builder-textarea");
    textarea.classList.remove("resize-none");
    textarea.dataset.h3Field = fieldName;
    textarea.style.resize = "vertical";
    textarea.style.overflow = "auto";
    textarea.style.boxSizing = "border-box";
    textarea.style.minHeight = `${minHeight}px`;
    textarea.style.maxHeight = "70vh";

    const currentHeight = Math.max(Math.ceil(textarea.offsetHeight || 0), minHeight);
    syncPromptBuilderFieldRow(textarea, fieldName, currentHeight);

    if (!textarea.__h3PromptBuilderResizeObserver && typeof ResizeObserver !== "undefined") {
        textarea.__h3PromptBuilderResizeObserver = new ResizeObserver((entries) => {
            const entry = entries?.[0];
            const observedHeight = Math.ceil(
                entry?.borderBoxSize?.[0]?.blockSize
                || entry?.contentRect?.height
                || textarea.offsetHeight
                || minHeight);
            syncPromptBuilderFieldRow(textarea, fieldName, Math.max(observedHeight, minHeight));
            app.graph?.setDirtyCanvas?.(true, true);
            app.canvas?.setDirty?.(true, true);
        });
        textarea.__h3PromptBuilderResizeObserver.observe(textarea);
    }
}

function applyPromptBuilderDomTextareas() {
    ensurePromptBuilderStyle();
    for (const fieldName of PROMPT_BUILDER_TEXT_FIELD_ORDER) {
        for (const textarea of findTextareasByFieldLabel(fieldName)) {
            stylePromptBuilderTextarea(textarea, fieldName, promptBuilderFieldMinHeight(fieldName));
        }
    }
}

function installPromptBuilderDomObserver() {
    if (promptBuilderDomObserver || !document?.body) return;
    promptBuilderDomObserver = new MutationObserver(() => {
        clearTimeout(promptBuilderDomObserverTimer);
        promptBuilderDomObserverTimer = setTimeout(applyPromptBuilderDomTextareas, 50);
    });
    promptBuilderDomObserver.observe(document.body, { childList: true, subtree: true });
}

function makePromptBuilderWidgetResizable(widget, fieldName, minHeight) {
    if (!widget) return;
    widget.options = widget.options || {};
    widget.options.minHeight = Math.max(Number(widget.options.minHeight) || 0, minHeight);
    widget.options.height = Math.max(Number(widget.options.height) || 0, minHeight);
    widget.minHeight = Math.max(Number(widget.minHeight) || 0, minHeight);
    widget.h3MinHeight = Math.max(Number(widget.h3MinHeight) || 0, minHeight);

    if (!widget.__h3PromptBuilderComputeSizePatched) {
        const originalComputeSize = widget.computeSize;
        widget.computeSize = function (width) {
            const size = originalComputeSize?.call(this, width) || [width || 0, this.h3MinHeight || minHeight];
            return [
                size?.[0] ?? width ?? 0,
                Math.max(Number(size?.[1]) || 0, Number(this.h3MinHeight) || minHeight),
            ];
        };
        widget.__h3PromptBuilderComputeSizePatched = true;
    }

    for (const textarea of findTextareaElements(widget)) {
        stylePromptBuilderTextarea(textarea, fieldName, minHeight);
    }
}

function applyPromptBuilderTextLayout(node) {
    if (!isPromptBuilderNode(node)) return;
    ensurePromptBuilderStyle();
    applyPromptBuilderFlatNodeIdentity(node);
    installPromptBuilderDomObserver();
    installPromptBuilderTextPanel(node);

    if (promptBuilderHasNodeSize(node)) {
        node.size[0] = Math.max(Number(node.size[0]) || 0, PROMPT_BUILDER_DEFAULT_SIZE[0]);
    }

    for (const fieldName of PROMPT_BUILDER_TEXT_FIELD_ORDER) {
        collapseNativePromptTextWidget(widgetByName(node, fieldName));
    }
    collapseNativePromptTextWidget(
        widgetByName(node, PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET));
    collapseNativePromptTextWidget(
        widgetByName(node, PROMPT_BUILDER_EXTERNAL_IMPORT_PAYLOAD_WIDGET));
    syncPromptBuilderDomPanelFromWidgets(node);
    applyPromptBuilderDomTextareas();
    requestPromptBuilderPanelResize(node);
    markPromptBuilderDirty(node);
}

function schedulePromptBuilderTextLayout(node) {
    if (!isPromptBuilderNode(node)) return;
    applyPromptBuilderTextLayout(node);
    for (const delay of [50, 250, 1000, 2500]) {
        setTimeout(() => applyPromptBuilderTextLayout(node), delay);
    }
}

function setWidgetValue(node, name, value) {
    const w = widgetByName(node, name);
    if (!w || value === undefined || value === null) return false;
    const opts = w.options?.values;
    if (Array.isArray(opts) && !opts.includes(value)) return false;
    // KursatAs 2026-08-24: A no-op write must not re-fire picker callbacks;
    // project restore responses otherwise schedule themselves again forever.
    if (Object.is(w.value, value)) return false;
    w.value = value;
    w.callback?.call(w, value);
    return true;
}

function withProjectWidgetSync(node, callback) {
    node.__h3ProjectWidgetSyncDepth =
        Number(node.__h3ProjectWidgetSyncDepth || 0) + 1;
    try {
        return callback();
    } finally {
        node.__h3ProjectWidgetSyncDepth = Math.max(
            0, Number(node.__h3ProjectWidgetSyncDepth || 1) - 1);
    }
}

function updateProjectWidgetUi(node) {
    if (isPromptBuilderNode(node)) {
        syncPromptBuilderDomPanelFromWidgets(node);
        schedulePromptBuilderTextLayout(node);
    }
    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

function setProjectWidgetValue(node, widget, value) {
    if (!widget || widget.value === value) return false;
    withProjectWidgetSync(node, () => {
        widget.value = value;
        widget.callback?.call(widget, value);
    });
    return true;
}

function reconcileProjectNamePicker(node, preferredName = undefined) {
    if (!isProjectNode(node) && !isPromptBuilderNode(node)) return false;
    const nameWidget = widgetByName(node, "project_name");
    const pickerWidget = widgetByName(node, "project_picker");
    if (!nameWidget || !pickerWidget) return false;

    const projectName = String(
        preferredName === undefined ? nameWidget.value : preferredName
    ).trim();
    const pickedProject = String(pickerWidget.value || "").trim();
    if (!pickedProject || pickedProject === PROJECT_PICKER_MANUAL) return false;
    if (!projectName) {
        const changed = setProjectWidgetValue(node, nameWidget, pickedProject);
        if (changed) updateProjectWidgetUi(node);
        return changed;
    }
    if (projectName === pickedProject) return false;

    // KursatAs 2026-08-24: Typing a different name is the normal new-project
    // path. Reset the saved picker silently while keeping the explicit name.
    setProjectWidgetValue(node, nameWidget, projectName);
    setProjectWidgetValue(node, pickerWidget, PROJECT_PICKER_MANUAL);
    updateProjectWidgetUi(node);
    return true;
}

function installProjectNamePickerSync(node) {
    if ((!isProjectNode(node) && !isPromptBuilderNode(node))
            || node.__h3ProjectNamePickerSyncInstalled) return;
    const nameWidget = widgetByName(node, "project_name");
    const pickerWidget = widgetByName(node, "project_picker");
    if (!nameWidget || !pickerWidget) return;

    const originalNameCallback = nameWidget.callback;
    nameWidget.callback = function (value) {
        const result = originalNameCallback?.apply(this, arguments);
        if (node.__h3ProjectWidgetSyncDepth
                || node.__h3ProjectWidgetsRestoring) return result;
        const projectName = String(nameWidget.value ?? value ?? "").trim();
        const pickedProject = String(pickerWidget.value || "").trim();
        if (pickedProject && pickedProject !== PROJECT_PICKER_MANUAL
                && projectName !== pickedProject) {
            setProjectWidgetValue(node, pickerWidget, PROJECT_PICKER_MANUAL);
            updateProjectWidgetUi(node);
        }
        return result;
    };

    const originalPickerCallback = pickerWidget.callback;
    pickerWidget.callback = function (value) {
        const result = originalPickerCallback?.apply(this, arguments);
        if (node.__h3ProjectWidgetSyncDepth
                || node.__h3ProjectWidgetsRestoring) return result;
        const pickedProject = String(pickerWidget.value ?? value ?? "").trim();
        if (pickedProject && pickedProject !== PROJECT_PICKER_MANUAL) {
            setProjectWidgetValue(node, nameWidget, pickedProject);
            updateProjectWidgetUi(node);
            scheduleProjectPickerPromptLoad(node, pickedProject);
        } else {
            cancelProjectPickerPromptLoad(node);
        }
        return result;
    };
    node.__h3ProjectNamePickerSyncInstalled = true;
}

function resolvedProjectNameFromWidgets(node) {
    const projectName = String(
        widgetByName(node, "project_name")?.value || "").trim();
    const pickedProject = String(
        widgetByName(node, "project_picker")?.value || "").trim();
    if (pickedProject && pickedProject !== PROJECT_PICKER_MANUAL
            && (!projectName || pickedProject === projectName)) {
        return pickedProject;
    }
    return projectName || (
        pickedProject === PROJECT_PICKER_MANUAL ? "" : pickedProject);
}

function capturePromptBuilderDefaults(node) {
    if (!isPromptBuilderNode(node) || node.__h3PromptBuilderDefaults) return;
    const defaults = {};
    for (const name of PROMPT_BUILDER_FIELDS) {
        const widget = widgetByName(node, name);
        if (!widget) continue;
        defaults[name] = widget.options?.default ?? widget.value;
    }
    node.__h3PromptBuilderDefaults = defaults;
}

function setPromptBuilderFields(node, state, { resetMissing = false } = {}) {
    capturePromptBuilderDefaults(node);
    const values = resetMissing
        ? { ...(node.__h3PromptBuilderDefaults || {}), ...(state || {}) }
        : (state || {});
    let applied = 0;
    for (const name of PROMPT_BUILDER_FIELDS) {
        if (name in values && setWidgetValue(node, name, values[name])) applied++;
    }
    syncPromptBuilderDomPanelFromWidgets(node);
    markPromptBuilderDirty(node);
    schedulePromptBuilderTextLayout(node);
    return applied;
}

function graphLinkForInput(input) {
    const linkId = input?.link;
    if (linkId === undefined || linkId === null) return null;
    const links = app.graph?.links;
    if (!links) return null;
    if (!Array.isArray(links)) {
        return links[linkId] ?? links[String(linkId)] ?? null;
    }
    return links.find((candidate) => {
        if (Array.isArray(candidate)) return String(candidate[0]) === String(linkId);
        return String(candidate?.id ?? candidate?.link_id ?? "") === String(linkId);
    }) || null;
}

function graphOriginNodeForInput(input) {
    const link = graphLinkForInput(input);
    if (!link) return null;
    const originId = Array.isArray(link)
        ? link[1]
        : (link.origin_id ?? link.originId);
    return originId === undefined || originId === null
        ? null : app.graph?.getNodeById?.(originId);
}

function promptBuildersForProjectPicker(sourceNode) {
    if (isPromptBuilderNode(sourceNode)) return [sourceNode];
    const linked = [];
    for (const input of sourceNode?.inputs || []) {
        const origin = graphOriginNodeForInput(input);
        if (isPromptBuilderNode(origin) && !linked.includes(origin)) linked.push(origin);
    }
    if (linked.length) return linked;
    const builders = (app.graph?._nodes || []).filter(isPromptBuilderNode);
    return builders.length === 1 ? builders : [];
}

function projectNodesForPromptBuilder(builderNode) {
    return (app.graph?._nodes || []).filter((candidate) =>
        isProjectNode(candidate)
        && (candidate.inputs || []).some((input) =>
            graphOriginNodeForInput(input) === builderNode));
}

function syncSelectedProject(node, projectName) {
    const nameWidget = widgetByName(node, "project_name");
    const pickerWidget = widgetByName(node, "project_picker");
    refreshProjectPickerOptions(pickerWidget, [projectName], projectName);
    setProjectWidgetValue(node, nameWidget, projectName);
    setProjectWidgetValue(node, pickerWidget, projectName);
    updateProjectWidgetUi(node);
}

function scheduleProjectPickerPromptLoad(sourceNode, projectName) {
    const serial = Number(sourceNode.__h3ProjectPickerLoadSerial || 0) + 1;
    sourceNode.__h3ProjectPickerLoadSerial = serial;
    Promise.resolve().then(() => {
        if (sourceNode.__h3ProjectPickerLoadSerial !== serial) return;
        const builders = promptBuildersForProjectPicker(sourceNode);
        for (const builder of builders) {
            syncSelectedProject(builder, projectName);
            for (const projectNode of projectNodesForPromptBuilder(builder)) {
                syncSelectedProject(projectNode, projectName);
            }
            loadPromptBuilderProject(builder, {
                projectName,
                automatic: true,
            });
        }
        if (!builders.length) {
            h3Console(
                "warn",
                `Project '${projectName}' was selected, but no connected Prompt Builder was found for automatic prompt restore.`);
        }
    });
}

function cancelProjectPickerPromptLoad(sourceNode) {
    sourceNode.__h3ProjectPickerLoadSerial =
        Number(sourceNode.__h3ProjectPickerLoadSerial || 0) + 1;
    for (const builder of promptBuildersForProjectPicker(sourceNode)) {
        builder.__h3ProjectPromptLoadSerial =
            Number(builder.__h3ProjectPromptLoadSerial || 0) + 1;
    }
}

function promptBuilderUnwrapUiValue(value) {
    let current = value;
    for (let depth = 0; depth < 3 && Array.isArray(current) && current.length === 1; depth++) {
        current = current[0];
    }
    return current;
}

function extractPromptBuilderExternalImport(message) {
    const candidates = [
        message,
        message?.output,
        message?.ui,
        message?.output?.ui,
    ];
    for (const candidate of candidates) {
        if (!candidate || typeof candidate !== "object") continue;
        const state = promptBuilderUnwrapUiValue(
            candidate.external_prompt_import_state);
        if (!state || typeof state !== "object" || Array.isArray(state)) continue;
        return {
            state,
            fingerprint: String(promptBuilderUnwrapUiValue(
                candidate.external_prompt_import_hash) || ""),
            message: String(promptBuilderUnwrapUiValue(
                candidate.external_prompt_import_message) || ""),
        };
    }
    return null;
}

function extractProjectExecutionState(message) {
    const candidates = [
        message,
        message?.output,
        message?.ui,
        message?.output?.ui,
    ];
    for (const candidate of candidates) {
        if (!candidate || typeof candidate !== "object") continue;
        const state = promptBuilderUnwrapUiValue(candidate.h3_project_state);
        if (state && typeof state === "object" && !Array.isArray(state)) {
            return state;
        }
    }
    return null;
}

function refreshProjectPickerOptions(widget, names, projectName) {
    if (!widget) return;
    const current = Array.isArray(widget.options?.values)
        ? widget.options.values : [];
    const supplied = Array.isArray(names) ? names : [];
    const values = [PROJECT_PICKER_MANUAL];
    for (const value of [...supplied, ...current, projectName]) {
        const clean = String(value || "").trim();
        if (!clean || clean === PROJECT_PICKER_MANUAL
                || values.includes(clean)) continue;
        values.push(clean);
    }
    widget.options = widget.options || {};
    widget.options.values = values;
}

function applyProjectExecutionState(sourceNode, state) {
    if (!isProjectNode(sourceNode) || !state) return false;
    if (state.project_available === false) return false;
    const projectName = String(state.project_name || "").trim();
    if (!projectName) return false;
    const names = Array.isArray(state.project_picker_names)
        ? state.project_picker_names : [PROJECT_PICKER_MANUAL, projectName];
    const marker = `${projectName}|${names.join("\u001f")}`;
    if (sourceNode.__h3ProjectStateMarker === marker) return false;
    sourceNode.__h3ProjectStateMarker = marker;

    for (const node of app.graph?._nodes || []) {
        if (!isProjectNode(node) && !isPromptBuilderNode(node)) continue;
        const nameWidget = widgetByName(node, "project_name");
        const pickerWidget = widgetByName(node, "project_picker");
        refreshProjectPickerOptions(pickerWidget, names, projectName);
        const sameProject = node === sourceNode
            || String(nameWidget?.value || "").trim() === projectName;
        if (!sameProject) continue;
        withProjectWidgetSync(node, () => {
            if (node === sourceNode && nameWidget) {
                setWidgetValue(node, "project_name", projectName);
            }
            setWidgetValue(node, "project_picker", projectName);
        });
        if (isPromptBuilderNode(node)) {
            syncPromptBuilderDomPanelFromWidgets(node);
            schedulePromptBuilderTextLayout(node);
        }
        node?.setDirtyCanvas?.(true, true);
    }
    h3Console("info", `Project '${projectName}' was added to the project pickers and selected.`);
    return true;
}

function installProjectExecutionHandler(node) {
    if (!isProjectNode(node) || node.__h3ProjectExecutionHandlerInstalled) return;
    const originalOnExecuted = node.onExecuted;
    node.onExecuted = function (message) {
        const result = originalOnExecuted?.apply(this, arguments);
        const state = extractProjectExecutionState(message);
        if (state) applyProjectExecutionState(this, state);
        return result;
    };
    node.__h3ProjectExecutionHandlerInstalled = true;
}

function applyPromptBuilderExternalImport(node, payload, sourceLabel = "execution") {
    if (!isPromptBuilderNode(node) || !payload?.state) return false;
    const fingerprint = String(payload.fingerprint || "");
    const hashWidget = widgetByName(
        node, PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET);
    if (fingerprint
        && node.__h3ExternalPromptAppliedHash === fingerprint
        && String(hashWidget?.value || "") === fingerprint) {
        return false;
    }

    // KursatAs 2026-08-23: Import fields only; rendering requires another Run.
    const applied = setPromptBuilderFields(node, payload.state);
    if (hashWidget && fingerprint) {
        setWidgetValue(
            node, PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET, fingerprint);
        collapseNativePromptTextWidget(hashWidget);
    }
    collapseNativePromptTextWidget(widgetByName(
        node, PROMPT_BUILDER_EXTERNAL_IMPORT_PAYLOAD_WIDGET));
    node.__h3ExternalPromptAppliedHash = fingerprint;
    clearPromptBuilderPresetSelection(
        node,
        payload.message
            || "External prompt imported. Review the fields, then Run again to render.");
    schedulePromptBuilderTextLayout(node);
    markPromptBuilderDirty(node);
    // KursatAs 2026-08-23: Report the deliberate review pause without queuing.
    window.dispatchEvent(new CustomEvent(MULTISHOT_ADVANCE_ALERT_EVENT, {
        detail: {
            severity: "info",
            title: "Multishot Advance: Prompt imported",
            message: payload.message
                || "External prompt was converted into editable Prompt Builder fields. Review the prompt, then Run again to render.",
            timeout_ms: 9000,
        },
    }));
    h3Console(
        "info",
        `Prompt Builder imported ${applied} editable field(s) from external STRING input; workflow is waiting for the user's second Run (${sourceLabel}).`);
    return true;
}

function installPromptBuilderExternalImportHandler(node) {
    if (!isPromptBuilderNode(node) || node.__h3ExternalPromptHandlerInstalled) return;
    const originalOnExecuted = node.onExecuted;
    node.onExecuted = function (message) {
        const result = originalOnExecuted?.apply(this, arguments);
        const payload = extractPromptBuilderExternalImport(message);
        if (payload) {
            applyPromptBuilderExternalImport(this, payload, "node.onExecuted");
        }
        return result;
    };
    node.__h3ExternalPromptHandlerInstalled = true;
}

function notifyPromptBuilderProjectLoad(severity, title, message, timeoutMs = 6000) {
    window.dispatchEvent(new CustomEvent(MULTISHOT_ADVANCE_ALERT_EVENT, {
        detail: {
            severity,
            title,
            message,
            timeout_ms: timeoutMs,
        },
    }));
}

async function loadPromptBuilderProject(
    node,
    { projectName: requestedProjectName = "", automatic = false } = {},
) {
    if (!requestedProjectName) reconcileProjectNamePicker(node);
    const projectName = String(
        requestedProjectName || resolvedProjectNameFromWidgets(node) || ""
    ).trim();
    if (!projectName) {
        if (!automatic) {
            alert("Multishot Advance Prompt Builder: select a project or enter project_name first.");
        }
        return false;
    }
    const requestSerial = Number(node.__h3ProjectPromptLoadSerial || 0) + 1;
    node.__h3ProjectPromptLoadSerial = requestSerial;
    try {
        const res = await api.fetchApi(
            `/h3_multishot_advance/project?name=${encodeURIComponent(projectName)}`);
        const data = await res.json();
        if (node.__h3ProjectPromptLoadSerial !== requestSerial) return false;
        if (automatic) {
            const selected = String(
                widgetByName(node, "project_picker")?.value || "").trim();
            if (selected !== projectName) return false;
        }
        if (!res.ok || !data?.ok) {
            const message = data?.error || "project load failed";
            if (automatic) {
                notifyPromptBuilderProjectLoad(
                    "warning", "Multishot Advance: Project restore failed",
                    `Could not restore project '${projectName}': ${message}`);
            } else {
                alert(`Multishot Advance Prompt Builder: ${message}`);
            }
            return false;
        }

        const builder = data.prompt_builder;
        if (builder && typeof builder === "object") {
            // KursatAs 2026-08-24: Apply a restore as one guarded transaction;
            // changing its name/picker fields must never queue another restore.
            const applied = withProjectWidgetSync(node, () =>
                setPromptBuilderFields(node, {
                    ...builder,
                    project_name: builder.project_name || data.project_name || projectName,
                    project_picker: builder.project_name || data.project_name || projectName,
                }, { resetMissing: true }));
            setWidgetValue(node, PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET, "");
            node.__h3ExternalPromptAppliedHash = "";
            clearPromptBuilderPresetSelection(
                node,
                "Project prompts loaded. Preset bank was not saved or overwritten.");
            h3Console("info", `Prompt Builder restored ${applied} field(s) from project '${projectName}'.`);
            if (automatic) {
                notifyPromptBuilderProjectLoad(
                    "info", "Multishot Advance: Project restored",
                    `Project '${projectName}' prompts and settings were loaded automatically.`);
            }
            return true;
        }

        const fallbackScript = data.source_script_text || data.script_text || "";
        const applied = withProjectWidgetSync(node, () =>
            setPromptBuilderFields(node, {
                project_name: data.project_name || projectName,
                project_picker: data.project_name || projectName,
                shot_script: fallbackScript,
                shot_count: data.requested_shot_count || data.effective_shot_count || 0,
            }, { resetMissing: true }));
        setWidgetValue(node, PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET, "");
        node.__h3ExternalPromptAppliedHash = "";
        clearPromptBuilderPresetSelection(
            node,
            "Project script loaded. Preset bank was not saved or overwritten.");
        h3Console("warn", `Prompt Builder project '${projectName}' has no builder state; restored flattened script into shot_script (${applied} field(s)).`);
        const fallbackMessage = "This project has no saved Builder state; its flattened script was loaded into shot_script.";
        if (automatic) {
            notifyPromptBuilderProjectLoad(
                "warning", "Multishot Advance: Script-only project",
                fallbackMessage);
        } else {
            alert(`Multishot Advance Prompt Builder: ${fallbackMessage}`);
        }
        return true;
    } catch (err) {
        if (node.__h3ProjectPromptLoadSerial !== requestSerial) return false;
        h3Console("error", "Prompt Builder project load failed", err);
        const message = `Project '${projectName}' could not be restored (${err?.message || err}).`;
        if (automatic) {
            notifyPromptBuilderProjectLoad(
                "warning", "Multishot Advance: Project restore failed",
                message);
        } else {
            alert(`Multishot Advance Prompt Builder: ${message}`);
        }
        return false;
    }
}

function installPromptBuilderLoader(nodeType) {
    const origCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
        const result = origCreated?.apply(this, arguments);
        installPromptBuilderExternalImportHandler(this);
        installPromptBuilderTextPanel(this);
        schedulePromptBuilderTextLayout(this);
        return result;
    };
}

app.registerExtension({
    name: "h3.advanceWidgetPersistence",

    setup() {
        api.addEventListener?.("executed", (event) => {
            const detail = event?.detail;
            const node = app.graph?.getNodeById?.(detail?.node);
            if (isProjectNode(node)) {
                const state = extractProjectExecutionState(detail);
                if (state) applyProjectExecutionState(node, state);
            }
            if (isPromptBuilderNode(node)) {
                const payload = extractPromptBuilderExternalImport(detail);
                if (payload) {
                    applyPromptBuilderExternalImport(node, payload, "api.executed");
                }
            }
        });

        // KursatAs 2026-08-23: Revisit nodes restored before the class patch.
        for (const delay of [0, 100, 500, 1500]) {
            setTimeout(() => {
                for (const node of app.graph?._nodes || []) {
                    if (isPromptBuilderNode(node)) {
                        installProjectNamePickerSync(node);
                        installPromptBuilderExternalImportHandler(node);
                        schedulePromptBuilderTextLayout(node);
                    }
                    if (isProjectNode(node)) {
                        installProjectNamePickerSync(node);
                        installProjectExecutionHandler(node);
                    }
                    if (isMultiLoaderNode(node)) applyMultiLoaderModelState(node);
                }
            }, delay);
        }
    },

    nodeCreated(node) {
        if (isPromptBuilderNode(node)) {
            installProjectNamePickerSync(node);
            installPromptBuilderExternalImportHandler(node);
            schedulePromptBuilderTextLayout(node);
        }
        if (isProjectNode(node)) {
            installProjectNamePickerSync(node);
            installProjectExecutionHandler(node);
        }
        if (isMultiLoaderNode(node)) {
            applyMultiLoaderModelState(node);
        }
    },

    // KursatAs 2026-08-29: Reapply active-slot state after graph restoration,
    // including workflows repaired from an older video-loader layout.
    loadedGraphNode(node) {
        if (isMultiLoaderNode(node)) {
            applyMultiLoaderModelState(node);
        }
    },

    beforeConfigureGraph(graphData) {
        // KursatAs 2026-08-23: Repair positions before widget validation.
        let n = 0, c = 0, p = 0, r = 0, m = 0;
        for (const node of graphData?.nodes ?? []) {
            if (MULTILOADER_NODES.has(node?.type)
                    && repairMultiLoaderLayout(
                        node, graphData?.links)) m++;
            if (PROMPT_BUILDER_NODES.has(node?.type)
                    && repairPromptBuilderLayout(node, graphData?.links)) p++;
            if (PROJECT_NODES.has(node?.type)
                    && repairProjectLayout(node, graphData?.links)) r++;
            if (H3_CONTROL_NODES.has(node?.type)) { if (repairMultishotAdvanceControlsLayout(node)) c++; continue; }
            if (SAMPLER_NODES.has(node?.type) && repairLegacyLayout(node)) n++;
        }
        if (p) {
            // KursatAs 2026-08-23: Report Prompt Builder name-based repair.
            h3Console("warn", `mapped ${p} Multishot Advance Prompt Builder panel(s) to the grouped control/options/text layout. Save the workflow to make the repair permanent.`);
        }
        if (r) {
            // KursatAs 2026-08-23: Report Project field-order repair.
            h3Console("warn", `mapped ${r} Multishot Advance Project panel(s) to the setup/script/override layout. Save the workflow to make the repair permanent.`);
        }
        if (m) {
            h3Console("warn", `mapped ${m} Multi Model Loader node(s) to the current three-model/video/audio-VAE/CLIP layout. Existing links were preserved. Save the workflow to make the repair permanent.`);
        }
        if (c) {
            h3Console("warn", `mapped ${c} Multishot Advance Controls panel(s) to official aspect/MP controls on H3's fixed 32-pixel grid.`);
        }
        if (n) {
            h3Console("warn",
                `repaired ${n} sampler node(s) saved before ` +
                `v1.2 - seed_per_shot was inserted ahead of memory_frames in ` +
                `that release, shifting every dial after it. Save the ` +
                `workflow to make the repair permanent.`);
        }
    },

    beforeRegisterNodeDef(nodeType, nodeData) {
        if (isPromptBuilderNodeData(nodeData)) {
            installPromptBuilderLoader(nodeType);
        }
        if (!PERSISTED_NODES.has(nodeData?.name)) return;

        const origSerialize = nodeType.prototype.onSerialize;
        nodeType.prototype.onSerialize = function (o) {
            origSerialize?.apply(this, arguments);
            if (!this.widgets?.length) return;
            const map = {};
            for (const w of this.widgets) {
                if (w.type === "button" || w.serialize === false) continue;
                if (w.name !== undefined && w.value !== undefined) {
                    map[w.name] = w.value;
                }
            }
            o.properties = o.properties || {};
            o.properties[PROP] = map;
        };

        const origConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (o) {
            const saved = o?.properties?.[PROP];
            this.__h3ProjectWidgetsRestoring = true;
            try {
                origConfigure?.apply(this, arguments);
                if (saved && this.widgets?.length) {
                    for (const w of this.widgets) {
                        if (!(w.name in saved)) continue;
                        const v = saved[w.name];
                        const opts = w.options?.values;
                        if (Array.isArray(opts) && !opts.includes(v)) continue;
                        w.value = v;
                        w.callback?.(v);
                    }
                }
            } finally {
                this.__h3ProjectWidgetsRestoring = false;
            }
            if (isProjectNode(this) || isPromptBuilderNode(this)) {
                installProjectNamePickerSync(this);
                reconcileProjectNamePicker(
                    this,
                    saved && "project_name" in saved
                        ? saved.project_name : undefined);
            }
            if (isPromptBuilderNode(this)) {
                schedulePromptBuilderTextLayout(this);
            }
        };
    },
});
