// H3 widget persistence + a repair for the one historical layout shift.
//
// ComfyUI serializes widgets_values as a POSITIONAL array. Insert a widget in
// the middle of INPUT_TYPES and every saved value after it lands in the wrong
// slot - silently, with no warning, until something happens to be out of range
// and the queue dies on a message that names the wrong dial. That is exactly
// what "Value 4 bigger than max of 3: memory_frames" is: a workflow saved
// before v1.2 reading its old anchor_frames into memory_frames.
//
// Two parts:
//
// 1. PERSISTENCE (forward-looking). On serialize, also store {name: value} in
//    node.properties - a dict, so it is immune to ordering. On configure,
//    re-apply by name after the stock positional restore. From the first save
//    under this extension onward, no future layout change can shift anything.
//    NOTE for anyone editing workflow JSON by hand: values now live in TWO
//    places. Patch h3_advance_widget_values as well as widgets_values, or the shadow
//    copy restores over your edit on load.
//
// 2. REPAIR (backward-looking). Persistence cannot help a workflow saved
//    before it existed, so the one shift that already shipped is repaired on
//    load. v1.2 (2026-08-05) inserted seed_per_shot at widget index 8, ahead
//    of memory_frames and anchor_frames. Discriminator: index 8 is a BOOLEAN
//    in every version from v1.2 on, and an INT (memory_frames, 0-3) in v1.0 /
//    v1.1. If it is not a boolean, splice the default back in and everything
//    downstream falls back into place.

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const PROP = "h3_advance_widget_values";
const PERSISTED_NODES = new Set([
    "MultishotAdvanceSampler",
    "MultishotAdvanceControls",
    "MultishotAdvancePromptBuilder",
    "MultishotAdvanceProject",
]);
const SAMPLER_NODES = new Set(["MultishotAdvanceSampler"]);
const H3_CONTROL_NODES = new Set(["MultishotAdvanceControls"]);
const PROMPT_BUILDER_NODES = new Set(["MultishotAdvancePromptBuilder"]);
const MULTILOADER_NODES = new Set(["MultishotAdvanceMultiModelLoader"]);
const PROJECT_PICKER_MANUAL = "(manual / new project_name)";
const PROMPT_BUILDER_EXTERNAL_IMPORT_HASH_WIDGET = "external_prompt_import_hash";
const PROMPT_BUILDER_EXTERNAL_IMPORT_PAYLOAD_WIDGET = "external_prompt_import_payload";
const MULTISHOT_ADVANCE_ALERT_EVENT = "h3multishotadvance.alert";

const PROMPT_BUILDER_FIELDS = [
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
    "prompt_contract",
    "task_mode",
    "reference_video_role",
    "external_prompt_import_payload",
    "reference_video_audio_role",
];
const PROMPT_BUILDER_PRESET_FIELDS = PROMPT_BUILDER_FIELDS.filter((name) =>
    name !== "project_name" && name !== "project_picker");
const PROMPT_BUILDER_PRESET_UI_PROP = "h3_prompt_preset_ui";
const PROMPT_BUILDER_PRESET_UNCATEGORIZED = "Uncategorized";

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

// v1.1 and earlier: [script, shot_count, width, height, frames_per_shot,
//                    seed, (seed control), steps, memory_frames, anchor_frames]
// v1.2 and later:   [..., steps, seed_per_shot, memory_frames, anchor_frames]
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
    if (typeof wv[SEED_PER_SHOT_INDEX] === "boolean") return false;  // current layout
    // A pre-v1.2 save: an INT (the old memory_frames) sits where the boolean
    // belongs. seed_per_shot defaults ON, and that is the measured recipe.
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
    if (typeof wv[0] === "string") {
        if (typeof wv[5] !== "string") return false;
        // KursatAs 2026-08-18: insert the new Multishot Advance Controls seed
        // widget after frames_per_shot for saves made after aspect/MP/snap
        // was integrated but before Multishot Advance Controls owned the
        // sampler seed.
        wv.splice(4, 0, 0);
        return true;
    }
    const named = node?.widgets_values_named ?? {};
    const width = Number(named.width ?? wv[0] ?? 896);
    const height = Number(named.height ?? wv[1] ?? 1184);
    const aspect = closestStudioAspect(width, height);
    const megapixels = Math.max(0.1, Math.min(16,
        Math.round((width * height / 1024 / 1024) * 10) / 10));
    const multiple = 32;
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
    // KursatAs 2026-08-18: convert the old width/height H3 controls
    // widget layout to the integrated aspect/MP/snap layout before restore.
    node.widgets_values = [aspect, megapixels, multiple, frames, seed, steps,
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

function isPromptBuilderNodeData(nodeData) {
    const values = [
        nodeData?.name,
        nodeData?.display_name,
        nodeData?.title,
    ].map((v) => String(v || ""));
    return values.some((v) => PROMPT_BUILDER_NODES.has(v))
        || values.some((v) => /h3.*prompt.*builder/i.test(v));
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

function setMultiLoaderModelWidgetState(widget, inactive) {
    if (!widget) return;
    widget.__h3MultiLoaderInactive = Boolean(inactive);
    widget.options = widget.options || {};
    // KursatAs 2026-08-20: inactive model slots are still editable combo boxes.
    // Do not use widget.disabled or draw an overlay on the combo; both can
    // block ComfyUI's normal model-list interaction in classic canvas mode.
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
        const active = String(widgetByName(this, "active_model")?.value || "model_1");
        const inactive = active === "model_2" ? "model_1 inactive" : "model_2 inactive";
        const y = Math.max(24, Number(this.size[1]) - 8);
        ctx.save();
        ctx.font = "11px sans-serif";
        ctx.fillStyle = "#67e8f9";
        ctx.fillText(`active: ${active}`, 12, y);
        ctx.fillStyle = "#9ca3af";
        ctx.fillText(inactive, 108, y);
        ctx.restore();
        return result;
    };
    node.__h3MultiLoaderStatusDrawPatched = true;
}

function applyMultiLoaderModelState(node) {
    if (!isMultiLoaderNode(node)) return;
    installMultiLoaderStatusDraw(node);
    const activeWidget = widgetByName(node, "active_model");
    const active = String(activeWidget?.value || "model_1");
    setMultiLoaderModelWidgetState(widgetByName(node, "model_1_name"), active === "model_2");
    setMultiLoaderModelWidgetState(widgetByName(node, "model_2_name"), active !== "model_2");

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
    if (document.getElementById(PROMPT_BUILDER_STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = PROMPT_BUILDER_STYLE_ID;
    style.textContent = `
        .h3-prompt-builder-panel {
            width: 100%;
            box-sizing: border-box;
            padding: 8px 8px 10px;
            border: 1px solid rgba(255,255,255,.12);
            border-radius: 7px;
            background: rgba(16,16,16,.74);
            color: #ddd;
            font: 12px/1.35 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
        }
        .h3-prompt-builder-panel * {
            box-sizing: border-box;
        }
        .h3-prompt-builder-load-row {
            display: block;
            margin: 0 0 12px;
            padding: 9px;
            border: 1px solid rgba(196,181,253,.2);
            border-radius: 7px;
            background: rgba(24,18,34,.78);
        }
        .h3-prompt-builder-load-title {
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            gap: 8px;
            margin: 0 0 8px;
            color: #eee7ff;
            font-weight: 700;
            font-size: 12px;
        }
        .h3-prompt-builder-load-title span {
            color: #c4b5fd;
            font-weight: 400;
            font-size: 10.5px;
        }
        .h3-prompt-builder-load-actions {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }
        .h3-prompt-builder-load-button {
            min-height: 28px;
            padding: 4px 10px;
            border: 1px solid rgba(196,181,253,.34);
            border-radius: 5px;
            background: #44336a;
            color: #fff;
            cursor: pointer;
            font: inherit;
        }
        .h3-prompt-builder-load-button:hover {
            background: #554183;
        }
        .h3-prompt-builder-load-note {
            color: #bdb4d5;
            font-size: 11px;
        }
        .h3-prompt-builder-preset-bank {
            margin: 0 0 12px;
            padding: 9px;
            border: 1px solid rgba(103,232,249,.2);
            border-radius: 7px;
            background: rgba(8,22,28,.76);
        }
        .h3-prompt-builder-preset-title {
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            gap: 8px;
            margin: 0 0 8px;
            color: #d9fbff;
            font-weight: 700;
            font-size: 12px;
        }
        .h3-prompt-builder-preset-title span {
            color: #9ddce6;
            font-weight: 400;
            font-size: 10.5px;
        }
        .h3-prompt-builder-preset-grid {
            display: grid;
            grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
            gap: 8px;
            margin: 0 0 8px;
        }
        .h3-prompt-builder-preset-field.full {
            grid-column: 1 / -1;
        }
        .h3-prompt-builder-preset-field label {
            display: block;
            margin: 0 0 3px;
            color: #bdeef5;
            font-size: 10.5px;
        }
        .h3-prompt-builder-preset-field input,
        .h3-prompt-builder-preset-field select {
            display: block;
            width: 100%;
            min-width: 0;
            min-height: 27px;
            padding: 4px 7px;
            border: 1px solid rgba(255,255,255,.16);
            border-radius: 5px;
            background: #111b20;
            color: #f1f7f8;
            font: inherit;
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
            min-height: 27px;
            padding: 4px 9px;
            border: 1px solid rgba(255,255,255,.17);
            border-radius: 5px;
            background: #24333a;
            color: #fff;
            cursor: pointer;
            font: inherit;
        }
        .h3-prompt-builder-preset-button.primary {
            border-color: rgba(103,232,249,.45);
            background: #155866;
        }
        .h3-prompt-builder-preset-button.danger {
            border-color: rgba(248,113,113,.35);
            background: #552328;
        }
        .h3-prompt-builder-preset-button:hover {
            filter: brightness(1.12);
        }
        .h3-prompt-builder-preset-status {
            flex: 1 1 180px;
            min-width: 0;
            color: #a8c8ce;
            font-size: 10.5px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .h3-prompt-builder-panel-field {
            margin: 0 0 10px;
        }
        .h3-prompt-builder-panel-field:last-child {
            margin-bottom: 0;
        }
        .h3-prompt-builder-panel-label {
            display: block;
            margin: 0 0 4px;
            color: #cfcfcf;
            font-size: 11px;
            letter-spacing: .01em;
        }
        .h3-prompt-builder-panel-textarea {
            display: block;
            width: 100%;
            max-width: 100%;
            min-width: 180px;
            resize: vertical !important;
            overflow: auto !important;
            padding: 8px;
            border: 1px solid rgba(255,255,255,.14);
            border-radius: 5px;
            background: #101010;
            color: #eee;
            font: 12px/1.42 ui-monospace, SFMono-Regular, Consolas, monospace;
            white-space: pre-wrap;
        }
        .h3-prompt-builder-panel-textarea:focus {
            outline: 1px solid rgba(120,170,255,.75);
            border-color: rgba(120,170,255,.75);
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
    document.head?.appendChild(style);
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
    // KursatAs 2026-08-20: current LiteGraph stores node.size as Float32Array.
    // Array.isArray(size) rejects it and silently disables explicit shrinking.
    return size != null
        && Number.isFinite(Number(size[0]))
        && Number.isFinite(Number(size[1]));
}

function promptBuilderFieldRows(fieldName) {
    const rows = Number(PROMPT_BUILDER_TEXT_LAYOUT[fieldName]?.minRows);
    return Math.max(1, Number.isFinite(rows) ? rows : 3);
}

function promptBuilderFieldMinHeight(fieldName) {
    // KursatAs 2026-08-20: textarea minimums are line-based now:
    // normal prompt fields start at 3 lines, shot_script starts at 5 lines.
    return promptBuilderFieldRows(fieldName) * 20 + 18;
}

function elementOuterHeight(element) {
    if (!(element instanceof HTMLElement)) return 0;
    const style = window.getComputedStyle?.(element);
    const marginTop = Number.parseFloat(style?.marginTop || "0") || 0;
    const marginBottom = Number.parseFloat(style?.marginBottom || "0") || 0;
    // KursatAs 2026-08-20: offsetHeight is deliberately used before the
    // bounding rectangle. getBoundingClientRect() includes the ComfyUI canvas
    // zoom transform, while LiteGraph node.size uses unscaled layout pixels.
    // Mixing those units makes the textarea escape below the node at non-100%
    // zoom levels.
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
        // KursatAs 2026-08-20: manual textarea resizing can overflow its field
        // before the parent container reports the new size. Measure the actual
        // textarea box directly so the LiteGraph node follows the visible
        // bottom edge instead of leaving the textarea outside the canvas node.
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
    // KursatAs 2026-08-20: y is the current LiteGraph layout position. last_y
    // is only refreshed while drawing and can still contain the previous frame
    // when ResizeObserver fires during a textarea drag.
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
    // KursatAs 2026-08-20: never measure the DOM widget root itself for node
    // sizing. ComfyUI can stretch that root to the allocated widget slot, and
    // feeding that stretched height back into setSize creates an infinite
    // grow-only layout loop.
    if (root instanceof HTMLElement) {
        const style = window.getComputedStyle?.(root);
        const paddingTop = Number.parseFloat(style?.paddingTop || "0") || 0;
        const paddingBottom = Number.parseFloat(style?.paddingBottom || "0") || 0;
        const borderTop = Number.parseFloat(style?.borderTopWidth || "0") || 0;
        const borderBottom = Number.parseFloat(style?.borderBottomWidth || "0") || 0;

        // KursatAs 2026-08-20: sum the actual child boxes instead of reading
        // root height or a bottom marker. Both can retain the previously
        // allocated maximum height and therefore prevent shrink operations.
        let measured = paddingTop + paddingBottom + borderTop + borderBottom;
        measured += elementOuterHeight(root.querySelector(".h3-prompt-builder-load-row"));
        measured += elementOuterHeight(root.querySelector(".h3-prompt-builder-preset-bank"));
        for (const field of root.querySelectorAll(".h3-prompt-builder-panel-field")) {
            measured += promptBuilderPanelFieldHeight(field);
        }
        if (measured > 0) return Math.ceil(measured);
    }
    return PROMPT_BUILDER_TEXT_FIELD_ORDER.reduce((total, fieldName) => {
        return total + promptBuilderFieldMinHeight(fieldName) + 34;
    }, 62);
}

function syncPromptBuilderDomPanelFromWidgets(node) {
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
    // KursatAs 2026-08-20: keep the Python STRING widget as the
    // serialised value carrier, but remove the classic canvas editor because
    // it cannot expose a real browser textarea resize handle.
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

        // KursatAs 2026-08-20: LiteGraph automatically grows a node when a DOM
        // widget becomes taller, but intentionally does not shrink it again.
        // Apply negative textarea height deltas directly to the current node
        // body and retain that exact target through subsequent layout frames.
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
            // KursatAs 2026-08-20: keep Prompt Builder node sizing
            // deterministic. node.computeSize() can include the current saved
            // node height in some ComfyUI/LiteGraph paths; feeding that value
            // back into setSize is the grow-forever workflow-load bug.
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
    label.textContent = fieldName;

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
    controls.status.style.color = isError ? "#fecaca" : "#a8c8ce";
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

    const title = document.createElement("div");
    title.className = "h3-prompt-builder-preset-title";
    title.append(
        document.createTextNode("Prompt Preset Bank"),
        (() => {
            const span = document.createElement("span");
            span.textContent = "global templates; no image/seed/project data";
            return span;
        })());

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

    root.append(title, grid, buttons);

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
    const existingBanks = [
        ...panelRoot.querySelectorAll(".h3-prompt-builder-preset-bank"),
    ];
    const keep = node.__h3PromptPresetControls?.root instanceof HTMLElement
        && node.__h3PromptPresetControls.root.parentElement === panelRoot
        ? node.__h3PromptPresetControls.root
        : null;

    // KursatAs 2026-08-20: classic ComfyUI DOM widgets can report
    // isConnected=false even while visible inside the node. Rely on actual
    // panelRoot children instead and collapse any duplicate preset banks that
    // were created by repeated layout passes.
    for (const bank of existingBanks) {
        if (bank !== keep) bank.remove();
    }

    if (keep instanceof HTMLElement) {
        return;
    }

    const firstField = panelRoot.querySelector(".h3-prompt-builder-panel-field");
    panelRoot.insertBefore(createPromptBuilderPresetBank(node), firstField);
}

function installPromptBuilderTextPanel(node) {
    if (!isPromptBuilderNode(node)) return;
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
    root.addEventListener("pointerdown", stopCanvasEvent);
    root.addEventListener("pointermove", stopCanvasEvent);
    root.addEventListener("pointerup", stopCanvasEvent);
    root.addEventListener("wheel", stopCanvasEvent);

    const loadRow = document.createElement("div");
    loadRow.className = "h3-prompt-builder-load-row";

    const loadTitle = document.createElement("div");
    loadTitle.className = "h3-prompt-builder-load-title";
    loadTitle.append(
        document.createTextNode("Project Prompt Tools"),
        (() => {
            const span = document.createElement("span");
            span.textContent = "project-local restore";
            return span;
        })());

    const loadActions = document.createElement("div");
    loadActions.className = "h3-prompt-builder-load-actions";

    const loadButton = document.createElement("button");
    loadButton.type = "button";
    loadButton.className = "h3-prompt-builder-load-button";
    loadButton.textContent = "Load project prompts";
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
    loadRow.append(loadTitle, loadActions);
    root.append(loadRow);
    root.append(createPromptBuilderPresetBank(node));

    node.__h3PromptBuilderTextareas = new Map();
    for (const fieldName of PROMPT_BUILDER_TEXT_FIELD_ORDER) {
        const { field, textarea } = createPromptBuilderPanelTextarea(node, fieldName);
        node.__h3PromptBuilderTextareas.set(fieldName, textarea);
        root.append(field);
    }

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

    // KursatAs 2026-08-20: the load button now lives above the first
    // prompt textarea inside the DOM panel, so it cannot be hidden behind
    // multiline classic canvas widgets.
    syncPromptBuilderDomPanelFromWidgets(node);
    requestPromptBuilderPanelResize(node);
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

        const row = label.closest?.(".grid-cols-subgrid") || label.parentElement?.parentElement;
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
    w.value = value;
    w.callback?.call(w, value);
    return true;
}

function setPromptBuilderFields(node, state) {
    let applied = 0;
    for (const name of PROMPT_BUILDER_FIELDS) {
        if (name in state && setWidgetValue(node, name, state[name])) applied++;
    }
    syncPromptBuilderDomPanelFromWidgets(node);
    markPromptBuilderDirty(node);
    schedulePromptBuilderTextLayout(node);
    return applied;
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

    // KursatAs 2026-08-21: the blocked first execution only mutates editable
    // Prompt Builder fields and its private fingerprint. Project identity and
    // preset files remain untouched; there is deliberately no automatic
    // queue call, so rendering requires the user's second Run.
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
    // KursatAs 2026-08-21: this is the deliberate pause between importing
    // external text and rendering. Make that state visible without queuing
    // the workflow automatically; the user still starts the second Run.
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

async function loadPromptBuilderProject(node) {
    const picked = String(widgetByName(node, "project_picker")?.value || "").trim();
    const projectName = (picked && picked !== PROJECT_PICKER_MANUAL)
        ? picked
        : String(widgetByName(node, "project_name")?.value || "").trim();
    if (!projectName) {
        alert("Multishot Advance Prompt Builder: select a project or enter project_name first.");
        return;
    }
    try {
        const res = await api.fetchApi(
            `/h3_multishot_advance/project?name=${encodeURIComponent(projectName)}`);
        const data = await res.json();
        if (!res.ok || !data?.ok) {
            alert(`Multishot Advance Prompt Builder: ${data?.error || "project load failed"}`);
            return;
        }

        const builder = data.prompt_builder;
        if (builder && typeof builder === "object") {
            const applied = setPromptBuilderFields(node, {
                ...builder,
                project_name: builder.project_name || data.project_name || projectName,
                project_picker: builder.project_name || data.project_name || projectName,
            });
            clearPromptBuilderPresetSelection(
                node,
                "Project prompts loaded. Preset bank was not saved or overwritten.");
            h3Console("info", `Prompt Builder restored ${applied} field(s) from project '${projectName}'.`);
            return;
        }

        const fallbackScript = data.source_script_text || data.script_text || "";
        const applied = setPromptBuilderFields(node, {
            project_name: data.project_name || projectName,
            project_picker: data.project_name || projectName,
            shot_script: fallbackScript,
            shot_count: data.requested_shot_count || data.effective_shot_count || 0,
        });
        clearPromptBuilderPresetSelection(
            node,
            "Project script loaded. Preset bank was not saved or overwritten.");
        h3Console("warn", `Prompt Builder project '${projectName}' has no builder state; restored flattened script into shot_script (${applied} field(s)).`);
        alert("Multishot Advance Prompt Builder: this project has no saved builder state yet. Loaded the flattened project script into shot_script.");
    } catch (err) {
        h3Console("error", "Prompt Builder project load failed", err);
        alert(`Multishot Advance Prompt Builder: project load failed (${err?.message || err}).`);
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
            if (!isPromptBuilderNode(node)) return;
            const payload = extractPromptBuilderExternalImport(detail);
            if (payload) {
                applyPromptBuilderExternalImport(node, payload, "api.executed");
            }
        });

        // KursatAs 2026-08-20: also scan existing graph nodes because
        // some ComfyUI frontend modes can create/restore nodes before a custom
        // class-level onNodeCreated patch has finished installing.
        for (const delay of [0, 100, 500, 1500]) {
            setTimeout(() => {
                for (const node of app.graph?._nodes || []) {
                    if (isPromptBuilderNode(node)) {
                        installPromptBuilderExternalImportHandler(node);
                        schedulePromptBuilderTextLayout(node);
                    }
                    if (isMultiLoaderNode(node)) applyMultiLoaderModelState(node);
                }
            }, delay);
        }
    },

    nodeCreated(node) {
        if (isPromptBuilderNode(node)) {
            installPromptBuilderExternalImportHandler(node);
            schedulePromptBuilderTextLayout(node);
        }
        if (isMultiLoaderNode(node)) {
            applyMultiLoaderModelState(node);
        }
    },

    beforeConfigureGraph(graphData) {
        // Runs before the nodes are built, so the splice lands before any
        // widget reads its value - and before ComfyUI range-checks it.
        let n = 0, c = 0;
        for (const node of graphData?.nodes ?? []) {
            if (H3_CONTROL_NODES.has(node?.type)) { if (repairMultishotAdvanceControlsLayout(node)) c++; continue; }
            if (SAMPLER_NODES.has(node?.type) && repairLegacyLayout(node)) n++;
        }
        if (c) {
            h3Console("warn", `mapped ${c} Multishot Advance Controls panel(s) to integrated aspect/MP/snap controls with the new fixed seed slot.`);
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
            origConfigure?.apply(this, arguments);
            const saved = o?.properties?.[PROP];
            if (!saved || !this.widgets?.length) {
                if (isPromptBuilderNode(this)) {
                    schedulePromptBuilderTextLayout(this);
                }
                return;
            }
            for (const w of this.widgets) {
                if (!(w.name in saved)) continue;
                const v = saved[w.name];
                const opts = w.options?.values;
                if (Array.isArray(opts) && !opts.includes(v)) continue;  // renamed combo option
                w.value = v;
                w.callback?.(v);
            }
            if (isPromptBuilderNode(this)) {
                schedulePromptBuilderTextLayout(this);
            }
        };
    },
});
