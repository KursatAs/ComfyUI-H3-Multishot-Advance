import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { H3_FLAT_THEME } from "./h3_flat_theme.js";

const NODE_TYPES = new Set(["MultishotAdvanceVideoSavePlayer"]);
const STYLE_ID = "h3-video-save-player-style";
const PROP_LAST_ENTRY = "h3_video_save_player_last_entry";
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
};
const SETTINGS_COLLAPSED_HEIGHT = 60;
const SETTINGS_EXPANDED_HEIGHT = 434;

function ensureStyle() {
    let style = document.getElementById(STYLE_ID);
    if (!(style instanceof HTMLStyleElement)) {
        style = document.createElement("style");
        style.id = STYLE_ID;
        document.head?.appendChild(style);
    }
    // KursatAs 2026-08-22: align the player DOM with the package-wide flat
    // node identity; no gradients, shadows, or rounding.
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
            height: 368px;
            min-height: 368px;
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

    // KursatAs 2026-08-23: keep backend widget order untouched for workflow
    // compatibility while presenting the exact save_output -> Advanced ->
    // preview_height layout in one collapse-aware DOM widget.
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
    return previewHeight(node) + 74;
}

function forceNodeResize(node) {
    const widget = node?._h3VspWidget;
    const targetHeight = widgetHeight(node);
    if (widget) widget.computedHeight = targetHeight;

    if (typeof node?.setSize === "function" && typeof node?.computeSize === "function") {
        const computed = node.computeSize();
        if (Array.isArray(computed)) {
            const width = Math.max(Number(node.size?.[0]) || 0, Number(computed[0]) || 0);
            const height = Math.max(targetHeight, Number(computed[1]) || targetHeight);
            node.setSize([width, height]);
        }
    }

    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
    app.canvas?.setDirty?.(true, true);
}

function viewUrl(entry) {
    if (!entry) return "";
    const bust = Date.now().toString();
    if (entry.preview_transcode && entry.preview_token) {
        return api.apiURL(`/h3_multishot_advance/video_preview?token=${encodeURIComponent(entry.preview_token)}&t=${bust}`);
    }
    if (entry.token && entry.type === "external") {
        return api.apiURL(`/h3_multishot_advance/video_file?token=${encodeURIComponent(entry.token)}&t=${bust}`);
    }
    if (entry.token && entry.path && !["input", "output", "temp"].includes(entry.type)) {
        return api.apiURL(`/h3_multishot_advance/video_file?token=${encodeURIComponent(entry.token)}&t=${bust}`);
    }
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

function hardMute(video) {
    if (!video) return;
    video.autoplay = false;
    video.removeAttribute("autoplay");
    video.defaultMuted = true;
    video.muted = true;
    video.volume = 0;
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
            return [width, widgetHeight(node)];
        };
    }
    // KursatAs 2026-08-20: mirror the ImagePathSelector fix: update
    // the DOM widget height and force LiteGraph to recompute the outer node
    // size, so shrinking preview_height also shrinks the canvas node.
    forceNodeResize(node);
}

function applyEntry(node, entry) {
    const ui = node._h3VspUI;
    if (!ui?.video) return;
    applyHeight(node);

    const video = ui.video;
    try { video.pause(); } catch {}
    hardMute(video);
    video.controls = true;
    video.loop = false;
    video.playsInline = true;
    video.preload = "metadata";
    video.disablePictureInPicture = true;
    video.controlsList = "nodownload noremoteplayback";
    video.src = "";
    video.style.display = "none";

    if (!entry?.filename && !entry?.token) {
        ui.placeholder.textContent = "Run the workflow to save and preview the video here.";
        ui.placeholder.style.display = "flex";
        ui.info.textContent = "";
    return;
    }

    const src = viewUrl(entry);
    ui.placeholder.textContent = "Loading saved video preview...";
    ui.placeholder.style.display = "flex";
    ui.info.textContent = describe(entry);
    video.src = src;
    video.load();
    hardMute(video);

    node.properties = node.properties || {};
    node.properties[PROP_LAST_ENTRY] = entry;
}

function install(node) {
    ensureStyle();
    installAdvancedPanel(node);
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
    hardMute(video);
    video.controls = true;
    video.preload = "metadata";
    video.setAttribute("playsinline", "");
    const placeholder = document.createElement("div");
    placeholder.className = "h3-vsp-placeholder";
    placeholder.textContent = "Run the workflow to save and preview the video here.";
    stage.append(video, placeholder);

    const info = document.createElement("div");
    info.className = "h3-vsp-info";

    // KursatAs 2026-08-20: no extra controls under the player. Preview
    // mute/volume is enforced in code; the visible UI is just video + status.
    root.append(stage, info);
    for (const el of [root, stage, video, info]) {
        el.addEventListener("pointerdown", (event) => event.stopPropagation());
        el.addEventListener("wheel", (event) => event.stopPropagation());
    }

    video.addEventListener("loadedmetadata", () => {
        hardMute(video);
        try { video.pause(); } catch {}
        video.style.display = "block";
        placeholder.style.display = "none";
    });
    video.addEventListener("play", () => {
        video.autoplay = false;
        video.removeAttribute("autoplay");
    });
    video.addEventListener("error", () => {
        video.style.display = "none";
        placeholder.textContent = "Preview failed. The file may still be saved at the output path.";
        placeholder.style.display = "flex";
    });

    node._h3VspUI = { root, stage, video, placeholder, info };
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
            return [width, widgetHeight(node)];
        };
        node._h3VspWidget = widget;
    }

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

        const origCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = origCreated?.apply(this, arguments);
            install(this);
            return r;
        };

        const origConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
            const r = origConfigure?.apply(this, arguments);
            queueMicrotask(() => {
                install(this);
                const entry = this.properties?.[PROP_LAST_ENTRY];
                if (entry) applyEntry(this, entry);
            });
            return r;
        };

        const origExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const r = origExecuted?.apply(this, arguments);
            install(this);
            const entry = entryFromMessage(message);
            if (entry) applyEntry(this, entry);
            return r;
        };
    },
});
