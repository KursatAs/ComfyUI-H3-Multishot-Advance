import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { H3_FLAT_THEME } from "./h3_flat_theme.js";

const SAVE_PLAYER_NODE_TYPES = new Set(["MultishotAdvanceVideoSavePlayer"]);
const CACHE_PREVIEW_NODE_TYPES = new Set(["MultishotAdvanceProjectCachePreview"]);
const NODE_TYPES = new Set([...SAVE_PLAYER_NODE_TYPES, ...CACHE_PREVIEW_NODE_TYPES]);
const STYLE_ID = "h3-video-save-player-style";
const PROP_LAST_ENTRY = "h3_video_save_player_last_entry";
const ROOTED_MEDIA_TYPES = new Set(["input", "output", "temp"]);
const PERSISTED_ENTRY_STRING_FIELDS = [
    "format", "source", "codec", "encoder", "container", "bit_depth",
    "audio_codec", "audio_bitrate",
];
const PERSISTED_ENTRY_NUMBER_FIELDS = [
    "width", "height", "frames", "fps", "duration", "quality",
    "preview_height", "volume",
];
const PERSISTED_ENTRY_BOOLEAN_FIELDS = [
    "has_audio", "autoplay", "muted", "preview_transcode",
];
const PROP_ADVANCED_EXPANDED = "h3_video_save_player_advanced_expanded";
const ADVANCED_WIDGET_NAMES = [
    "container",
    "video_codec",
    "quality",
    "preset",
    "bit_depth",
    "audio_mode",
    "audio_codec",
    "audio_bitrate",
    "crop_to_audio",
    "pingpong",
    "dimension_policy",
    "save_metadata",
    "encode_load",
];
const BOOLEAN_WIDGET_NAMES = new Set([
    "crop_to_audio",
    "pingpong",
    "save_metadata",
]);
const FALLBACK_CHOICES = {
    container: ["MP4", "MOV", "WebM", "MKV"],
    video_codec: ["Auto", "H.264", "H.265 (HEVC)", "AV1", "VP9", "ProRes 422", "ProRes 422 HQ"],
    preset: ["ultrafast", "veryfast", "faster", "fast", "medium", "slow"],
    bit_depth: ["8-bit", "10-bit"],
    audio_mode: ["include_if_connected", "no_audio"],
    audio_codec: ["Auto", "AAC", "Opus", "MP3"],
    audio_bitrate: ["64k", "96k", "128k", "160k", "192k", "256k", "320k"],
    dimension_policy: ["pad_to_even", "crop_to_even", "error"],
    encode_load: ["normal", "gentle"],
};
const SETTINGS_COLLAPSED_HEIGHT = 60;
const SETTINGS_EXPANDED_HEIGHT = 464;
const PLAYER_CHROME_HEIGHT = 142;
const MIN_PLAYER_NODE_WIDTH = 520;
const FALLBACK_FPS = 24;

function ensureStyle() {
    let style = document.getElementById(STYLE_ID);
    if (!(style instanceof HTMLStyleElement)) {
        style = document.createElement("style");
        style.id = STYLE_ID;
        document.head?.appendChild(style);
    }
    // KursatAs 2026-08-23: Apply the package-wide flat player theme.
    style.textContent = `
        .h3-vsp-settings,
        .h3-vsp-root {
            --h3-theme-main: ${H3_FLAT_THEME.title};
            --h3-theme-accent: ${H3_FLAT_THEME.accent};
            --h3-theme-body: ${H3_FLAT_THEME.body};
            --h3-theme-surface-raised: ${H3_FLAT_THEME.surfaceRaised};
            --h3-theme-input: ${H3_FLAT_THEME.input};
            --h3-theme-border: ${H3_FLAT_THEME.border};
            --h3-theme-text: ${H3_FLAT_THEME.text};
            --h3-theme-text-muted: ${H3_FLAT_THEME.textMuted};
            color: var(--h3-theme-text);
            font: 11px/1.35 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
        }
        .h3-vsp-root {
            width: 100%;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 6px;
        }
        .h3-vsp-settings {
            width: 100%;
            height: ${SETTINGS_COLLAPSED_HEIGHT}px;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 6px;
            overflow: hidden;
        }
        .h3-vsp-advanced-toggle {
            width: 100%;
            height: 28px;
            min-height: 28px;
            box-sizing: border-box;
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 8px;
            border: 1px solid var(--h3-theme-border);
            border-left: 3px solid var(--h3-theme-main);
            border-radius: 0;
            background: var(--h3-theme-surface-raised);
            color: var(--h3-theme-text);
            cursor: pointer;
            font: inherit;
            font-weight: 600;
        }
        .h3-vsp-advanced-toggle:hover {
            border-color: var(--h3-theme-accent);
        }
        .h3-vsp-advanced-body {
            height: 398px;
            min-height: 398px;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 4px;
            padding: 6px 0;
            border-top: 1px solid var(--h3-theme-border);
            border-bottom: 1px solid var(--h3-theme-border);
            background: var(--h3-theme-body);
        }
        .h3-vsp-setting-row {
            width: 100%;
            height: 26px;
            min-height: 26px;
            box-sizing: border-box;
            display: grid;
            grid-template-columns: minmax(112px, 42%) minmax(0, 1fr);
            align-items: center;
            gap: 8px;
            padding: 0 6px;
        }
        .h3-vsp-setting-row > span {
            color: var(--h3-theme-text-muted);
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .h3-vsp-setting-row input,
        .h3-vsp-setting-row select {
            width: 100%;
            height: 22px;
            min-width: 0;
            box-sizing: border-box;
            border: 1px solid var(--h3-theme-border);
            border-radius: 0;
            background: var(--h3-theme-input);
            color: var(--h3-theme-text);
            font: inherit;
        }
        .h3-vsp-setting-row input[type="checkbox"] {
            width: 16px;
            height: 16px;
            justify-self: end;
            accent-color: var(--h3-theme-accent);
        }
        .h3-vsp-range-control {
            width: 100%;
            display: grid;
            grid-template-columns: minmax(0, 1fr) 34px;
            align-items: center;
            gap: 6px;
        }
        .h3-vsp-setting-row .h3-vsp-range-control input[type="range"] {
            height: 18px;
            border: 0;
            background: transparent;
            accent-color: var(--h3-theme-accent);
        }
        .h3-vsp-range-value {
            color: var(--h3-theme-text);
            text-align: right;
            font-variant-numeric: tabular-nums;
        }
        .h3-vsp-preview-height-row {
            height: 26px;
            min-height: 26px;
        }
        .h3-vsp-stage {
            position: relative;
            width: 100%;
            height: var(--h3-vsp-height, 320px);
            min-height: 160px;
            max-height: 900px;
            overflow: hidden;
            box-sizing: border-box;
            border: 1px solid var(--h3-theme-border);
            border-top: 3px solid var(--h3-theme-main);
            border-radius: 0;
            background: var(--h3-theme-input);
            box-shadow: none;
        }
        .h3-vsp-video {
            position: absolute;
            inset: 0;
            width: 100%;
            height: 100%;
            object-fit: contain;
            background: #000;
            display: none;
        }
        .h3-vsp-player-controls {
            width: 100%;
            height: 62px;
            min-height: 62px;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 4px;
            padding: 3px 5px;
            border: 1px solid var(--h3-theme-border);
            border-left: 3px solid var(--h3-theme-main);
            border-radius: 0;
            background: var(--h3-theme-surface-raised);
        }
        .h3-vsp-player-timeline,
        .h3-vsp-player-transport {
            width: 100%;
            min-width: 0;
            box-sizing: border-box;
            display: flex;
            align-items: center;
        }
        .h3-vsp-player-timeline {
            height: 22px;
        }
        .h3-vsp-player-transport {
            height: 26px;
            gap: 4px;
        }
        .h3-vsp-player-button {
            height: 26px;
            min-width: 26px;
            box-sizing: border-box;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            padding: 0 4px;
            border: 1px solid var(--h3-theme-border);
            border-radius: 0;
            background: var(--h3-theme-input);
            color: var(--h3-theme-text);
            cursor: pointer;
            font: inherit;
            font-weight: 600;
            line-height: 1;
        }
        .h3-vsp-player-button:hover:not(:disabled) {
            border-color: var(--h3-theme-accent);
            color: var(--h3-theme-accent);
        }
        .h3-vsp-player-button:disabled {
            cursor: default;
            opacity: 0.42;
        }
        .h3-vsp-player-seek {
            width: 100%;
            min-width: 0;
            flex: 1 1 auto;
            height: 18px;
            margin: 0;
            accent-color: var(--h3-theme-accent);
            cursor: pointer;
        }
        .h3-vsp-player-seek:disabled {
            cursor: default;
            opacity: 0.42;
        }
        .h3-vsp-player-volume {
            width: 60px;
            min-width: 44px;
            max-width: 60px;
            height: 18px;
            accent-color: var(--h3-theme-accent);
            cursor: pointer;
        }
        .h3-vsp-player-volume:disabled {
            cursor: default;
            opacity: 0.42;
        }
        .h3-vsp-player-position {
            min-width: 92px;
            color: var(--h3-theme-text-muted);
            text-align: right;
            white-space: nowrap;
            font-variant-numeric: tabular-nums;
        }
        .h3-vsp-player-frame {
            min-width: 58px;
            color: var(--h3-theme-text-muted);
            text-align: right;
            white-space: nowrap;
            font-variant-numeric: tabular-nums;
        }
        .h3-vsp-placeholder {
            position: absolute;
            inset: 0;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 12px;
            box-sizing: border-box;
            text-align: center;
            color: var(--h3-theme-text-muted);
            background: var(--h3-theme-body);
            white-space: pre-wrap;
        }
        .h3-vsp-info {
            min-height: 18px;
            padding: 4px 6px;
            border: 1px solid var(--h3-theme-border);
            border-left: 3px solid var(--h3-theme-main);
            border-radius: 0;
            background: var(--h3-theme-surface-raised);
            color: var(--h3-theme-text-muted);
            overflow-wrap: anywhere;
        }
        .h3-vsp-actions {
            display: flex;
            gap: 6px;
            flex-wrap: wrap;
        }
        .h3-vsp-actions button {
            border: 1px solid var(--h3-theme-border);
            border-radius: 0;
            background: var(--h3-theme-surface-raised);
            color: var(--h3-theme-text);
            padding: 3px 8px;
            cursor: pointer;
            font: inherit;
        }
        .h3-vsp-actions button:hover {
            border-color: var(--h3-theme-accent);
            background: var(--h3-theme-surface-raised);
        }
    `;
}

function widgetByName(node, name) {
    return node?.widgets?.find((w) => w?.name === name);
}

function advancedPanelHeight(node) {
    return node?.properties?.[PROP_ADVANCED_EXPANDED]
        ? SETTINGS_EXPANDED_HEIGHT
        : SETTINGS_COLLAPSED_HEIGHT;
}

function widgetChoices(widget, fallback = []) {
    let values = widget?.options?.values;
    if (typeof values === "function") {
        try { values = values(); } catch { values = null; }
    }
    return Array.isArray(values) && values.length ? values : fallback;
}

function setWidgetValue(node, widget, value) {
    if (!widget) return;
    widget.value = value;
    widget.callback?.call(widget, value, app.canvas, node, [0, 0], null);
    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

function makeSettingsRow(node, name, widget) {
    const row = document.createElement("label");
    row.className = "h3-vsp-setting-row";
    row.title = String(widget?.options?.tooltip || widget?.tooltip || "");

    const label = document.createElement("span");
    label.textContent = name;
    row.appendChild(label);

    let control;
    let controlHost;
    let valueOutput;
    if (BOOLEAN_WIDGET_NAMES.has(name)) {
        control = document.createElement("input");
        control.type = "checkbox";
        control.addEventListener("change", () => {
            setWidgetValue(node, widget, Boolean(control.checked));
        });
    } else if (name === "preview_height") {
        controlHost = document.createElement("div");
        controlHost.className = "h3-vsp-range-control";
        control = document.createElement("input");
        control.type = "range";
        control.min = "160";
        control.max = "900";
        control.step = "10";
        valueOutput = document.createElement("output");
        valueOutput.className = "h3-vsp-range-value";
        const applyRange = () => {
            const value = Math.max(160, Math.min(900, Number(control.value)));
            valueOutput.textContent = String(value);
            setWidgetValue(node, widget, value);
            applyHeight(node);
        };
        control.addEventListener("input", applyRange);
        control.addEventListener("change", applyRange);
        controlHost.append(control, valueOutput);
    } else if (name === "quality") {
        control = document.createElement("input");
        control.type = "number";
        control.min = "0";
        control.max = "51";
        control.step = "1";
        const applyNumber = () => {
            const parsed = Number(control.value);
            if (!Number.isFinite(parsed)) return;
            const minimum = Number(control.min);
            const maximum = Number(control.max);
            const value = Math.max(minimum, Math.min(maximum, parsed));
            control.value = String(value);
            setWidgetValue(node, widget, value);
        };
        control.addEventListener("change", applyNumber);
        control.addEventListener("input", applyNumber);
    } else {
        control = document.createElement("select");
        for (const value of widgetChoices(widget, FALLBACK_CHOICES[name] || [])) {
            const option = document.createElement("option");
            option.value = String(value);
            option.textContent = String(value);
            control.appendChild(option);
        }
        control.addEventListener("change", () => {
            setWidgetValue(node, widget, control.value);
        });
    }

    row.appendChild(controlHost || control);
    return { row, control, valueOutput, widget };
}

function syncSettingsControls(node) {
    const ui = node?._h3VspSettingsUI;
    if (!ui?.bindings) return;
    for (const { control, valueOutput, widget } of ui.bindings.values()) {
        if (control.type === "checkbox") control.checked = Boolean(widget?.value);
        else control.value = String(widget?.value ?? "");
        if (valueOutput) valueOutput.textContent = String(widget?.value ?? "");
    }
}

function applyAdvancedPanelState(node, resize = true) {
    const ui = node?._h3VspSettingsUI;
    if (!ui?.root) return;
    const expanded = Boolean(node?.properties?.[PROP_ADVANCED_EXPANDED]);
    const height = advancedPanelHeight(node);
    ui.root.style.height = `${height}px`;
    ui.body.style.display = expanded ? "flex" : "none";
    ui.toggle.setAttribute("aria-expanded", String(expanded));
    ui.chevron.textContent = expanded ? "▼" : "▶";
    if (node._h3VspSettingsWidget) {
        node._h3VspSettingsWidget.computedHeight = height;
    }
    if (!resize) return;
    forceNodeResize(node);
    requestAnimationFrame(() => forceNodeResize(node));
}

function installAdvancedPanel(node) {
    if (node?._h3VspSettingsUI?.root) {
        syncSettingsControls(node);
        applyAdvancedPanelState(node, false);
        return;
    }

    const bindings = new Map();
    const hiddenNames = [...ADVANCED_WIDGET_NAMES, "preview_height"];
    for (const name of hiddenNames) {
        const widget = widgetByName(node, name);
        if (!widget) continue;
        widget.hidden = true;
        widget.advanced = false;
        widget.options = widget.options || {};
        widget.options.hidden = true;
        widget.options.advanced = false;
    }

    const root = document.createElement("div");
    root.className = "h3-vsp-settings";

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "h3-vsp-advanced-toggle";
    toggle.setAttribute("aria-label", "Toggle advanced video encoding settings");
    const title = document.createElement("span");
    title.textContent = "Advanced";
    const chevron = document.createElement("span");
    toggle.append(title, chevron);

    const body = document.createElement("div");
    body.className = "h3-vsp-advanced-body";
    for (const name of ADVANCED_WIDGET_NAMES) {
        const widget = widgetByName(node, name);
        if (!widget) continue;
        const binding = makeSettingsRow(node, name, widget);
        bindings.set(name, binding);
        body.appendChild(binding.row);
    }

    const previewWidget = widgetByName(node, "preview_height");
    const previewBinding = makeSettingsRow(node, "preview_height", previewWidget);
    previewBinding.row.classList.add("h3-vsp-preview-height-row");
    bindings.set("preview_height", previewBinding);

    root.append(toggle, body, previewBinding.row);
    for (const el of [root, body]) {
        el.addEventListener("pointerdown", (event) => event.stopPropagation());
        el.addEventListener("wheel", (event) => event.stopPropagation());
    }
    toggle.addEventListener("click", () => {
        node.properties = node.properties || {};
        node.properties[PROP_ADVANCED_EXPANDED] = !Boolean(
            node.properties[PROP_ADVANCED_EXPANDED]
        );
        applyAdvancedPanelState(node);
    });

    // KursatAs 2026-08-23: Preserve serialized order behind the compact panel.
    node._h3VspSettingsUI = { root, toggle, chevron, body, bindings };
    const settingsWidget = node.addDOMWidget?.(
        "h3_video_save_player_settings",
        "settings",
        root,
        {
            serialize: false,
            hideOnZoom: false,
            getHeight: () => advancedPanelHeight(node),
            getMinHeight: () => advancedPanelHeight(node),
            getMaxHeight: () => advancedPanelHeight(node),
        }
    );
    if (settingsWidget) {
        settingsWidget.computedHeight = advancedPanelHeight(node);
        settingsWidget.computeSize = function (width) {
            return [width, advancedPanelHeight(node)];
        };
        node._h3VspSettingsWidget = settingsWidget;
    }
    syncSettingsControls(node);
    applyAdvancedPanelState(node, false);
}

function previewHeight(node) {
    const value = Number(widgetByName(node, "preview_height")?.value ?? 320);
    return Math.max(160, Math.min(900, Number.isFinite(value) ? value : 320));
}

function widgetHeight(node) {
    return previewHeight(node) + PLAYER_CHROME_HEIGHT;
}

function isPlayerSize(value) {
    return value != null
        && typeof value === "object"
        && Number.isFinite(Number(value[0]))
        && Number.isFinite(Number(value[1]));
}

function clampPlayerNodeWidth(node, size = node?.size) {
    if (!isPlayerSize(size)) return;
    const width = Number(size[0]) || 0;
    if (width >= MIN_PLAYER_NODE_WIDTH) return;
    size[0] = MIN_PLAYER_NODE_WIDTH;
    if (node?.size !== size && isPlayerSize(node?.size)) {
        node.size[0] = MIN_PLAYER_NODE_WIDTH;
    }
}

function forceNodeResize(node) {
    const widget = node?._h3VspWidget;
    const targetHeight = widgetHeight(node);
    if (widget) widget.computedHeight = targetHeight;

    if (typeof node?.setSize === "function" && typeof node?.computeSize === "function") {
        const computed = node.computeSize();
        if (isPlayerSize(computed)) {
            const width = Math.max(
                MIN_PLAYER_NODE_WIDTH,
                Number(node.size?.[0]) || 0,
                Number(computed[0]) || 0,
            );
            const height = Math.max(targetHeight, Number(computed[1]) || targetHeight);
            node.setSize([width, height]);
        }
    }

    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
    app.canvas?.setDirty?.(true, true);
}

// KursatAs 2026-08-24: Persist only portable player metadata. Filesystem paths
// and process-local capabilities remain in the current browser session.
function workflowSafeEntry(entry) {
    if (!entry || typeof entry !== "object") return null;
    const filename = String(entry.filename || "").split(/[\\/]/).pop();
    if (!filename) return null;

    const requestedType = String(entry.type || "external");
    const type = ROOTED_MEDIA_TYPES.has(requestedType) ? requestedType : "external";
    let subfolder = "";
    if (ROOTED_MEDIA_TYPES.has(type)) {
        const parts = String(entry.subfolder || "").replace(/\\/g, "/")
            .split("/").filter((part) => part && part !== ".");
        if (!parts.includes("..") && !parts.some((part) => part.includes(":"))) {
            subfolder = parts.join("/");
        }
    }

    const safe = { filename, subfolder, type };
    for (const key of PERSISTED_ENTRY_STRING_FIELDS) {
        if (entry[key] !== undefined && entry[key] !== null) safe[key] = String(entry[key]);
    }
    for (const key of PERSISTED_ENTRY_NUMBER_FIELDS) {
        const value = Number(entry[key]);
        if (Number.isFinite(value)) safe[key] = value;
    }
    for (const key of PERSISTED_ENTRY_BOOLEAN_FIELDS) {
        if (typeof entry[key] === "boolean") safe[key] = entry[key];
    }
    return safe;
}

function viewUrl(entry) {
    if (!entry) return "";
    const bust = Date.now().toString();
    if (entry.preview_transcode) {
        const previewToken = entry.preview_token || entry.token;
        if (previewToken) {
            return api.apiURL(`/h3_multishot_advance/video_preview?token=${encodeURIComponent(previewToken)}&t=${bust}`);
        }
        if (ROOTED_MEDIA_TYPES.has(entry.type)) {
            const params = new URLSearchParams({
                filename: entry.filename || "",
                subfolder: entry.subfolder || "",
                type: entry.type,
                t: bust,
            });
            return api.apiURL(`/h3_multishot_advance/video_preview?${params}`);
        }
        return "";
    }
    if (entry.token && entry.type === "external") {
        return api.apiURL(`/h3_multishot_advance/video_file?token=${encodeURIComponent(entry.token)}&t=${bust}`);
    }
    if (entry.token && !ROOTED_MEDIA_TYPES.has(entry.type)) {
        return api.apiURL(`/h3_multishot_advance/video_file?token=${encodeURIComponent(entry.token)}&t=${bust}`);
    }
    if (!ROOTED_MEDIA_TYPES.has(entry.type)) return "";
    const params = new URLSearchParams({
        filename: entry.filename || "",
        subfolder: entry.subfolder || "",
        type: entry.type || "output",
        t: bust,
    });
    return api.apiURL(`/view?${params}`);
}

function entryFromMessage(message) {
    const own = message?.h3_video_save_player;
    if (Array.isArray(own) && own[0]) return own[0];
    const videos = message?.videos;
    if (Array.isArray(videos) && videos[0]) return videos[0];
    const gifs = message?.gifs;
    if (Array.isArray(gifs) && gifs[0]) return gifs[0];
    const images = message?.images;
    if (Array.isArray(images)) {
        return images.find((x) => /^video\//.test(String(x?.format || ""))) || null;
    }
    return null;
}

function describe(entry) {
    if (!entry) return "Run the workflow to save and preview the video here.";
    const parts = [];
    if (entry.width && entry.height) parts.push(`${entry.width}×${entry.height}`);
    if (entry.frames) parts.push(`${entry.frames} frames`);
    if (entry.fps) parts.push(`${Number(entry.fps).toFixed(3).replace(/\.?0+$/, "")} fps`);
    if (entry.duration) parts.push(`${Number(entry.duration).toFixed(2).replace(/\.?0+$/, "")}s`);
    if (entry.codec || entry.encoder) parts.push([entry.codec, entry.encoder].filter(Boolean).join("/"));
    if (entry.has_audio) parts.push("audio");
    return `${entry.filename || "video"}${parts.length ? " — " + parts.join(", ") : ""}`;
}

function prepareVideoAudio(video) {
    if (!video) return;
    video.autoplay = false;
    video.removeAttribute("autoplay");
    video.defaultMuted = true;
    video.muted = true;
    video.volume = 0;
}

// KursatAs 2026-08-23: Use one FPS source for transport and frame export.
function playerFps(ui) {
    const fps = Number(ui?.entry?.fps);
    return Number.isFinite(fps) && fps > 0 ? fps : FALLBACK_FPS;
}

function playerDuration(ui) {
    const browserDuration = Number(ui?.video?.duration);
    if (Number.isFinite(browserDuration) && browserDuration > 0) return browserDuration;
    const entryDuration = Number(ui?.entry?.duration);
    return Number.isFinite(entryDuration) && entryDuration > 0 ? entryDuration : 0;
}

function playerFrameCount(ui) {
    const declared = Number(ui?.entry?.frames);
    if (Number.isFinite(declared) && declared > 0) return Math.max(1, Math.round(declared));
    const duration = playerDuration(ui);
    return duration > 0 ? Math.max(1, Math.ceil(duration * playerFps(ui))) : 0;
}

function currentFrameIndex(ui) {
    const count = playerFrameCount(ui);
    if (!count) return 0;
    const time = Math.max(0, Number(ui?.video?.currentTime) || 0);
    return Math.max(0, Math.min(count - 1, Math.floor(time * playerFps(ui) + 1e-6)));
}

function formatClock(seconds) {
    const safe = Math.max(0, Number(seconds) || 0);
    const minutes = Math.floor(safe / 60);
    const remainder = safe - minutes * 60;
    return `${minutes}:${remainder.toFixed(2).padStart(5, "0")}`;
}

function updatePlayerControls(node) {
    const ui = node?._h3VspUI;
    if (!ui?.controls || !ui.video) return;
    const ready = Boolean(ui.entry && ui.video.readyState >= 1);
    const count = ready ? playerFrameCount(ui) : 0;
    const frame = ready ? currentFrameIndex(ui) : 0;
    const duration = ready ? playerDuration(ui) : 0;
    ui.playButton.textContent = ready && !ui.video.paused ? "Ⅱ" : "▶";
    ui.playButton.title = ready && !ui.video.paused ? "Pause" : "Play";
    const unmuted = ready && !ui.video.muted;
    ui.muteButton.textContent = unmuted ? "🔊" : "🔇";
    ui.muteButton.title = unmuted ? "Mute" : "Unmute";
    ui.muteButton.setAttribute("aria-label", ui.muteButton.title);
    ui.volume.value = String(ready ? ui.video.volume : 0);
    ui.seek.value = String(frame);
    ui.seek.max = String(Math.max(0, count - 1));
    ui.position.textContent = `${formatClock(ui.video.currentTime)} / ${formatClock(duration)}`;
    ui.frame.textContent = count ? `${frame + 1} / ${count}` : "0 / 0";
    for (const button of ui.transportButtons) button.disabled = !ready;
    ui.exportButton.disabled = !ready || Boolean(ui.exporting);
    ui.seek.disabled = !ready || count <= 1;
    ui.volume.disabled = !ready;
}

function seekToFrame(node, requestedFrame) {
    const ui = node?._h3VspUI;
    if (!ui?.video || ui.video.readyState < 1) return;
    const count = playerFrameCount(ui);
    if (!count) return;
    const frame = Math.max(0, Math.min(count - 1, Math.round(Number(requestedFrame) || 0)));
    try { ui.video.pause(); } catch {}
    ui.video.currentTime = frame / playerFps(ui);
    updatePlayerControls(node);
}

function makePlayerButton(label, title, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "h3-vsp-player-button";
    button.textContent = label;
    button.title = title;
    button.setAttribute("aria-label", title);
    button.addEventListener("click", action);
    return button;
}

function videoIsFullscreen(video) {
    return document.fullscreenElement === video || document.webkitFullscreenElement === video;
}

function syncFullscreenControls(node) {
    const ui = node?._h3VspUI;
    if (!ui?.video) return;
    const fullscreen = videoIsFullscreen(ui.video);
    ui.video.controls = fullscreen;
    if (ui.controls) ui.controls.style.visibility = fullscreen ? "hidden" : "visible";
}

async function enterPlayerFullscreen(node) {
    const ui = node?._h3VspUI;
    const video = ui?.video;
    if (!video || video.readyState < 1) return;
    video.controls = true;
    try {
        const request = video.requestFullscreen || video.webkitRequestFullscreen;
        if (typeof request === "function") {
            await request.call(video);
            return;
        }
        if (typeof video.webkitEnterFullscreen === "function") {
            video.webkitEnterFullscreen();
            return;
        }
        throw new Error("Fullscreen playback is not supported by this browser.");
    } catch (error) {
        video.controls = false;
        ui.info.textContent = `Fullscreen failed: ${error?.message || error}`;
    }
}

async function exportCurrentFrame(node) {
    const ui = node?._h3VspUI;
    if (!ui?.entry || !ui.video || ui.video.readyState < 1) return;
    try { ui.video.pause(); } catch {}
    const frameIndex = currentFrameIndex(ui);
    const frameNumber = frameIndex + 1;
    const timestamp = frameIndex / playerFps(ui);
    ui.exporting = true;
    ui.exportButton.disabled = true;
    ui.info.textContent = `Exporting frame ${frameNumber}...`;
    try {
        const response = await api.fetchApi("/h3_multishot_advance/video_frame", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                token: ui.entry.token || "",
                filename: ui.entry.filename || "",
                subfolder: ui.entry.subfolder || "",
                type: ui.entry.type || "",
                timestamp,
                frame_number: frameNumber,
            }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data?.ok) {
            throw new Error(data?.error || `request failed (${response.status})`);
        }
        ui.info.textContent = `${describe(ui.entry)} — saved ${data.filename}`;
    } catch (error) {
        ui.info.textContent = `Frame export failed: ${error?.message || error}`;
    } finally {
        ui.exporting = false;
        updatePlayerControls(node);
    }
}

function applyHeight(node) {
    const ui = node._h3VspUI;
    if (!ui?.root) return;
    const preview = previewHeight(node);
    const total = widgetHeight(node);
    ui.root.style.setProperty("--h3-vsp-height", `${preview}px`);
    ui.root.style.setProperty("--comfy-widget-height", `${total}px`);
    ui.root.style.setProperty("--comfy-widget-min-height", `${total}px`);
    if (ui.stage) {
        ui.stage.style.height = `${preview}px`;
        ui.stage.style.minHeight = `${preview}px`;
    }
    if (node._h3VspWidget) {
        const widget = node._h3VspWidget;
        widget.computedHeight = total;
        widget.options = widget.options || {};
        widget.options.getHeight = () => widgetHeight(node);
        widget.options.getMinHeight = () => widgetHeight(node);
        widget.options.getMaxHeight = () => widgetHeight(node);
        widget.computeSize = function (width) {
            return [Math.max(Number(width) || 0, MIN_PLAYER_NODE_WIDTH), widgetHeight(node)];
        };
    }
    // KursatAs 2026-08-23: Resize the node when preview_height shrinks.
    forceNodeResize(node);
}

function applyEntry(node, entry) {
    const ui = node._h3VspUI;
    if (!ui?.video) return;
    applyHeight(node);
    ui.entry = entry || null;

    const video = ui.video;
    try { video.pause(); } catch {}
    prepareVideoAudio(video);
    video.controls = false;
    video.loop = false;
    video.playsInline = true;
    video.preload = "metadata";
    video.disablePictureInPicture = true;
    video.controlsList = "nodownload noremoteplayback";
    video.src = "";
    video.style.display = "none";

    const persisted = workflowSafeEntry(entry);
    if (persisted) {
        node.properties = node.properties || {};
        node.properties[PROP_LAST_ENTRY] = persisted;
    }

    if (!entry?.filename && !entry?.token) {
        ui.placeholder.textContent = entry?.error
            || (node._h3ProjectCachePreview
                ? "Run this node to inspect the latest compatible project cache."
                : "Run the workflow to save and preview the video here.");
        ui.placeholder.style.display = "flex";
        ui.info.textContent = entry?.error ? "Project cache remains unchanged." : "";
        updatePlayerControls(node);
        return;
    }

    const src = viewUrl(entry);
    if (!src) {
        ui.placeholder.textContent = "Run this node to restore the external video preview.";
        ui.placeholder.style.display = "flex";
        ui.info.textContent = describe(entry);
        updatePlayerControls(node);
        return;
    }
    ui.placeholder.textContent = "Loading saved video preview...";
    ui.placeholder.style.display = "flex";
    ui.info.textContent = describe(entry);
    video.src = src;
    video.load();
    prepareVideoAudio(video);
    updatePlayerControls(node);
}

function install(node) {
    ensureStyle();
    if (!node._h3ProjectCachePreview) installAdvancedPanel(node);
    if (node._h3VspUI?.root) {
        applyHeight(node);
        return;
    }

    const root = document.createElement("div");
    root.className = "h3-vsp-root";
    root.style.setProperty("--h3-vsp-height", `${previewHeight(node)}px`);

    const stage = document.createElement("div");
    stage.className = "h3-vsp-stage";
    const video = document.createElement("video");
    video.className = "h3-vsp-video";
    prepareVideoAudio(video);
    video.controls = false;
    video.preload = "metadata";
    video.setAttribute("playsinline", "");
    const placeholder = document.createElement("div");
    placeholder.className = "h3-vsp-placeholder";
    placeholder.textContent = node._h3ProjectCachePreview
        ? "Run this node to inspect the latest compatible project cache."
        : "Run the workflow to save and preview the video here.";
    stage.append(video, placeholder);

    // KursatAs 2026-08-23: Keep controls fixed except in browser fullscreen.
    const controls = document.createElement("div");
    controls.className = "h3-vsp-player-controls";
    const firstButton = makePlayerButton("|◀", "First frame", () => seekToFrame(node, 0));
    const previousButton = makePlayerButton("◀", "Previous frame", () => {
        seekToFrame(node, currentFrameIndex(node._h3VspUI) - 1);
    });
    const togglePlayback = () => {
        if (video.paused) video.play().catch(() => {});
        else video.pause();
    };
    const playButton = makePlayerButton("▶", "Play", togglePlayback);
    const nextButton = makePlayerButton("▶", "Next frame", () => {
        seekToFrame(node, currentFrameIndex(node._h3VspUI) + 1);
    });
    const lastButton = makePlayerButton("▶|", "Last frame", () => {
        seekToFrame(node, playerFrameCount(node._h3VspUI) - 1);
    });
    const seek = document.createElement("input");
    seek.type = "range";
    seek.className = "h3-vsp-player-seek";
    seek.min = "0";
    seek.max = "0";
    seek.step = "1";
    seek.value = "0";
    seek.title = "Video position";
    seek.setAttribute("aria-label", "Video position by frame");
    seek.addEventListener("input", () => seekToFrame(node, Number(seek.value)));
    const position = document.createElement("span");
    position.className = "h3-vsp-player-position";
    position.textContent = "0:00.00 / 0:00.00";
    const frame = document.createElement("span");
    frame.className = "h3-vsp-player-frame";
    frame.textContent = "0 / 0";
    const muteButton = makePlayerButton("🔇", "Unmute", () => {
        video.muted = !video.muted;
        updatePlayerControls(node);
    });
    const volume = document.createElement("input");
    volume.type = "range";
    volume.className = "h3-vsp-player-volume";
    volume.min = "0";
    volume.max = "1";
    volume.step = "0.01";
    volume.value = "0";
    volume.title = "Volume";
    volume.setAttribute("aria-label", "Volume");
    volume.addEventListener("input", () => {
        const value = Math.max(0, Math.min(1, Number(volume.value) || 0));
        video.volume = value;
        video.muted = value <= 0;
        updatePlayerControls(node);
    });
    const exportButton = makePlayerButton("PNG", "Export current frame as PNG", () => {
        exportCurrentFrame(node);
    });
    const fullscreenButton = makePlayerButton("⛶", "Fullscreen", () => {
        enterPlayerFullscreen(node);
    });
    const timeline = document.createElement("div");
    timeline.className = "h3-vsp-player-timeline";
    timeline.append(seek);
    const transport = document.createElement("div");
    transport.className = "h3-vsp-player-transport";
    transport.append(
        firstButton,
        previousButton,
        playButton,
        nextButton,
        lastButton,
        position,
        frame,
        muteButton,
        volume,
        exportButton,
        fullscreenButton,
    );
    controls.append(timeline, transport);

    const info = document.createElement("div");
    info.className = "h3-vsp-info";

    root.append(stage, controls, info);
    for (const el of [root, stage, video, controls, info]) {
        el.addEventListener("pointerdown", (event) => event.stopPropagation());
        el.addEventListener("wheel", (event) => event.stopPropagation());
    }
    // KursatAs 2026-08-23: Use click playback outside browser fullscreen.
    video.addEventListener("click", () => {
        if (!videoIsFullscreen(video)) togglePlayback();
    });

    video.addEventListener("loadedmetadata", () => {
        prepareVideoAudio(video);
        try { video.pause(); } catch {}
        video.style.display = "block";
        placeholder.style.display = "none";
        video.controls = videoIsFullscreen(video);
        updatePlayerControls(node);
    });
    video.addEventListener("play", () => {
        video.autoplay = false;
        video.removeAttribute("autoplay");
        updatePlayerControls(node);
    });
    for (const eventName of [
        "pause", "ended", "timeupdate", "seeked", "durationchange", "volumechange",
    ]) {
        video.addEventListener(eventName, () => updatePlayerControls(node));
    }
    video.addEventListener("error", () => {
        video.style.display = "none";
        placeholder.textContent = "Preview failed. The file may still be saved at the output path.";
        placeholder.style.display = "flex";
        updatePlayerControls(node);
    });

    const fullscreenHandler = () => syncFullscreenControls(node);
    document.addEventListener("fullscreenchange", fullscreenHandler);
    document.addEventListener("webkitfullscreenchange", fullscreenHandler);
    video.addEventListener("webkitbeginfullscreen", () => { video.controls = true; });
    video.addEventListener("webkitendfullscreen", () => { video.controls = false; });

    node._h3VspUI = {
        root,
        stage,
        video,
        placeholder,
        controls,
        seek,
        position,
        frame,
        playButton,
        muteButton,
        volume,
        exportButton,
        fullscreenButton,
        transportButtons: [
            firstButton,
            previousButton,
            playButton,
            nextButton,
            lastButton,
            muteButton,
            exportButton,
            fullscreenButton,
        ],
        info,
        entry: null,
        fullscreenHandler,
    };
    updatePlayerControls(node);
    const widget = node.addDOMWidget?.("h3_video_save_player", "preview", root, {
        serialize: false,
        hideOnZoom: false,
        getHeight: () => widgetHeight(node),
        getMinHeight: () => widgetHeight(node),
        getMaxHeight: () => widgetHeight(node),
    });
    if (widget) {
        widget.computedHeight = widgetHeight(node);
        widget.computeSize = function (width) {
            return [Math.max(Number(width) || 0, MIN_PLAYER_NODE_WIDTH), widgetHeight(node)];
        };
        node._h3VspWidget = widget;
    }
    // KursatAs 2026-08-23: Controls define the node's minimum width.
    clampPlayerNodeWidth(node);
    forceNodeResize(node);

    const hWidget = widgetByName(node, "preview_height");
    if (hWidget && !hWidget.__h3VspPatched) {
        const orig = hWidget.callback;
        hWidget.callback = function () {
            const r = orig?.apply(this, arguments);
            applyHeight(node);
            return r;
        };
        hWidget.__h3VspPatched = true;
    }
}

app.registerExtension({
    name: "h3.videoSavePlayer",

    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!NODE_TYPES.has(nodeData?.name)) return;
        const isCachePreview = CACHE_PREVIEW_NODE_TYPES.has(nodeData?.name);

        const origComputeSize = nodeType.prototype.computeSize;
        nodeType.prototype.computeSize = function () {
            const size = origComputeSize?.apply(this, arguments) || [0, 0];
            // KursatAs 2026-08-23: Enforce the control width in Classic LiteGraph.
            if (isPlayerSize(size)) size[0] = Math.max(MIN_PLAYER_NODE_WIDTH, Number(size[0]) || 0);
            return size;
        };

        const origCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            // KursatAs 2026-08-24: Reuse the proven player chrome without
            // adding encoding controls to the read-only cache preview node.
            this._h3ProjectCachePreview = isCachePreview;
            const r = origCreated?.apply(this, arguments);
            install(this);
            return r;
        };

        const origConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
            this._h3ProjectCachePreview = isCachePreview;
            const r = origConfigure?.apply(this, arguments);
            queueMicrotask(() => {
                install(this);
                const entry = workflowSafeEntry(this.properties?.[PROP_LAST_ENTRY]);
                if (entry) {
                    this.properties = this.properties || {};
                    this.properties[PROP_LAST_ENTRY] = entry;
                } else if (this.properties) {
                    delete this.properties[PROP_LAST_ENTRY];
                }
                if (entry) applyEntry(this, entry);
            });
            return r;
        };

        const origSerialize = nodeType.prototype.onSerialize;
        nodeType.prototype.onSerialize = function (info) {
            const entry = workflowSafeEntry(
                this._h3VspUI?.entry || this.properties?.[PROP_LAST_ENTRY]
            );
            this.properties = this.properties || {};
            if (entry) this.properties[PROP_LAST_ENTRY] = entry;
            else delete this.properties[PROP_LAST_ENTRY];
            const r = origSerialize?.apply(this, arguments);
            if (info?.properties) {
                if (entry) info.properties[PROP_LAST_ENTRY] = entry;
                else delete info.properties[PROP_LAST_ENTRY];
            }
            return r;
        };

        const origExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            this._h3ProjectCachePreview = isCachePreview;
            const r = origExecuted?.apply(this, arguments);
            install(this);
            const entry = entryFromMessage(message);
            if (entry) applyEntry(this, entry);
            return r;
        };

        const origResize = nodeType.prototype.onResize;
        nodeType.prototype.onResize = function (size) {
            clampPlayerNodeWidth(this, size);
            const r = origResize?.apply(this, arguments);
            clampPlayerNodeWidth(this, this.size);
            this.setDirtyCanvas?.(true, true);
            return r;
        };

        const origRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            // KursatAs 2026-08-23: Remove document listeners with their node.
            const handler = this._h3VspUI?.fullscreenHandler;
            if (handler) {
                document.removeEventListener("fullscreenchange", handler);
                document.removeEventListener("webkitfullscreenchange", handler);
            }
            return origRemoved?.apply(this, arguments);
        };
    },
});
