import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { H3_FLAT_THEME } from "./h3_flat_theme.js";

const NODE_TYPE = "MultishotAdvanceAIScenarioDirector";
const RESULT_FIELD = "prompt_output";
const STYLE_ID = "h3-ai-scenario-director-style";
const TEXT_HEIGHTS_PROPERTY = "h3_ai_scenario_director_text_heights";
const DETAILS_EXPANDED_PROPERTY = "h3_ai_scenario_director_details_expanded";
const DETAILS_COLLAPSED_HEIGHT = 38;
const DETAILS_EXPANDED_HEIGHT = 720;
const SCENARIO_LABEL_HEIGHT = 24;
const PROMPT_OUTPUT_HEIGHT = 280;
const COPY_BUTTON_TOP_GAP = 24;
const COPY_BUTTON_BOTTOM_PADDING = 32;
const DETAILS_FIELD_NAMES = [
    "scene_briefs",
    "visual_style",
    "camera_notes",
    "dialogue_notes",
    "soundscape_notes",
    "music_notes",
    "reference_image_notes",
    "reference_video_notes",
    "reference_audio_notes",
];
const PROMPT_TEXT_FIELD_MIN_HEIGHTS = {
    scene_briefs: 120,
    visual_style: 90,
    camera_notes: 90,
    dialogue_notes: 90,
    soundscape_notes: 90,
    music_notes: 90,
    reference_image_notes: 100,
    reference_video_notes: 100,
    reference_audio_notes: 100,
    scenario: 180,
};
const PROMPT_TEXT_FIELDS = Object.keys(PROMPT_TEXT_FIELD_MIN_HEIGHTS);

function isAIScenarioDirectorNode(node) {
    return node?.type === NODE_TYPE || node?.comfyClass === NODE_TYPE;
}

function ensureAIScenarioDirectorStyle() {
    const css = `
        textarea.h3-ai-scenario-director-textarea,
        .h3-ai-scenario-director-output textarea {
            box-sizing: border-box;
            padding: 8px;
            border: 1px solid ${H3_FLAT_THEME.border};
            border-radius: 0;
            outline: 0;
            background: ${H3_FLAT_THEME.input};
            color: ${H3_FLAT_THEME.text};
            font: 12px/1.42 ui-monospace, SFMono-Regular, Consolas, monospace;
            white-space: pre-wrap;
        }
        textarea.h3-ai-scenario-director-textarea:focus,
        .h3-ai-scenario-director-output textarea:focus {
            border-color: ${H3_FLAT_THEME.title};
        }
        .h3-ai-scenario-director-output {
            width: 100%;
            height: ${PROMPT_OUTPUT_HEIGHT}px;
            box-sizing: border-box;
            padding: 8px;
            border: 1px solid ${H3_FLAT_THEME.border};
            border-top: 3px solid ${H3_FLAT_THEME.title};
            border-radius: 0;
            background: ${H3_FLAT_THEME.surface};
            color: ${H3_FLAT_THEME.text};
        }
        .h3-ai-scenario-director-output textarea {
            width: 100%;
            height: 100%;
            resize: none;
        }
        .h3-ai-scenario-director-output textarea::placeholder,
        textarea.h3-ai-scenario-director-textarea::placeholder {
            color: ${H3_FLAT_THEME.textMuted};
        }
        .h3-ai-scenario-director-details {
            width: 100%;
            height: ${DETAILS_COLLAPSED_HEIGHT}px;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 6px;
            overflow: hidden;
            color: ${H3_FLAT_THEME.text};
            font: 11px/1.35 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
        }
        .h3-ai-scenario-director-details-toggle {
            width: 100%;
            height: 32px;
            min-height: 32px;
            box-sizing: border-box;
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 8px;
            border: 1px solid ${H3_FLAT_THEME.border};
            border-left: 3px solid ${H3_FLAT_THEME.title};
            border-radius: 0;
            background: ${H3_FLAT_THEME.surfaceRaised};
            color: ${H3_FLAT_THEME.text};
            cursor: pointer;
            font: inherit;
            font-weight: 600;
        }
        .h3-ai-scenario-director-details-toggle:hover {
            border-color: ${H3_FLAT_THEME.accent};
        }
        .h3-ai-scenario-director-details-body {
            height: ${DETAILS_EXPANDED_HEIGHT - DETAILS_COLLAPSED_HEIGHT - 6}px;
            min-height: ${DETAILS_EXPANDED_HEIGHT - DETAILS_COLLAPSED_HEIGHT - 6}px;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 8px;
            padding: 8px 6px;
            overflow: auto;
            border-top: 1px solid ${H3_FLAT_THEME.border};
            border-bottom: 1px solid ${H3_FLAT_THEME.border};
            background: ${H3_FLAT_THEME.body};
        }
        .h3-ai-scenario-director-details-row {
            width: 100%;
            box-sizing: border-box;
            display: flex;
            flex: 0 0 auto;
            flex-direction: column;
            gap: 4px;
        }
        .h3-ai-scenario-director-details-row > span {
            color: ${H3_FLAT_THEME.textMuted};
        }
        .h3-ai-scenario-director-details-row textarea {
            width: 100%;
            flex: 0 0 auto;
        }
        .h3-ai-scenario-director-scenario {
            width: 100%;
            box-sizing: border-box;
            display: flex;
            flex-direction: column;
            gap: 4px;
            color: ${H3_FLAT_THEME.text};
            font: 11px/1.35 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
        }
        .h3-ai-scenario-director-scenario > span {
            height: ${SCENARIO_LABEL_HEIGHT - 4}px;
            color: ${H3_FLAT_THEME.textMuted};
        }
        .h3-ai-scenario-director-scenario textarea {
            width: 100%;
            flex: 0 0 auto;
        }
    `;
    let style = document.getElementById(STYLE_ID);
    if (!style) {
        style = document.createElement("style");
        style.id = STYLE_ID;
        document.head.append(style);
    }
    if (style.textContent !== css) style.textContent = css;
}

function applyAIScenarioDirectorTheme(node) {
    if (!isAIScenarioDirectorNode(node)) return;
    node.color = H3_FLAT_THEME.title;
    node.bgcolor = H3_FLAT_THEME.body;
    node.boxcolor = H3_FLAT_THEME.accent;
    const boxShape = globalThis.LiteGraph?.BOX_SHAPE;
    if (boxShape !== undefined) node.shape = boxShape;
}

function widgetByName(node, name) {
    return node?.widgets?.find((widget) => widget?.name === name);
}

function promptTextHeightState(node) {
    node.properties = node.properties || {};
    const current = node.properties[TEXT_HEIGHTS_PROPERTY];
    if (current && typeof current === "object" && !Array.isArray(current)) {
        return current;
    }
    const fresh = {};
    node.properties[TEXT_HEIGHTS_PROPERTY] = fresh;
    return fresh;
}

function promptTextHeight(fieldName, value) {
    const minHeight = PROMPT_TEXT_FIELD_MIN_HEIGHTS[fieldName] || 90;
    const numeric = Number(value);
    return Math.max(
        minHeight,
        Math.min(1200, Number.isFinite(numeric) ? Math.round(numeric) : minHeight),
    );
}

function textareaElements(widget) {
    const found = [];
    for (const element of [
        widget.inputEl,
        widget.element,
        widget.textarea,
        widget.domWidget?.element,
        widget.options?.inputEl,
    ]) {
        const textarea = element instanceof HTMLTextAreaElement
            ? element
            : element?.querySelector?.("textarea");
        if (textarea instanceof HTMLTextAreaElement) found.push(textarea);
    }
    return [...new Set(found)];
}

function syncPromptTextRow(textarea, height) {
    // KursatAs 2026-08-31: Never climb through generic parent elements here.
    // Legacy ComfyUI DOM widgets mount the textarea under .dom-widget, whose
    // next parent is the shared full-canvas div.isolate interaction layer.
    const row = textarea?.closest?.(".grid-cols-subgrid");
    if (!(row instanceof HTMLElement)) return;
    row.style.height = `${height + 4}px`;
    row.style.minHeight = `${height + 4}px`;
    row.style.maxHeight = "none";
    row.style.alignItems = "stretch";
}

function applyPromptTextWidgetHeight(widget, height, minHeight) {
    widget.__h3AIScenarioDirectorHeight = height;
    widget.options = widget.options || {};
    widget.options.minHeight = minHeight;
    widget.options.height = height;
    widget.minHeight = minHeight;
    widget.computedHeight = height;
    if (!widget.__h3AIScenarioDirectorComputeSizePatched) {
        const originalComputeSize = widget.computeSize;
        widget.computeSize = function (width) {
            const size = originalComputeSize?.call(this, width)
                || [width || 0, this.__h3AIScenarioDirectorHeight || minHeight];
            return [
                size?.[0] ?? width ?? 0,
                this.__h3AIScenarioDirectorHeight || minHeight,
            ];
        };
        widget.__h3AIScenarioDirectorComputeSizePatched = true;
    }
}

function stylePromptTextarea(node, widget, textarea, fieldName, height) {
    if (!(textarea instanceof HTMLTextAreaElement)) return;
    ensureAIScenarioDirectorStyle();
    const minHeight = PROMPT_TEXT_FIELD_MIN_HEIGHTS[fieldName] || 90;
    textarea.classList.remove("resize-none");
    textarea.classList.add("h3-ai-scenario-director-textarea");
    textarea.style.resize = "vertical";
    textarea.style.overflow = "auto";
    textarea.style.boxSizing = "border-box";
    textarea.style.minHeight = `${minHeight}px`;
    textarea.style.maxHeight = "70vh";
    if (Math.abs((textarea.offsetHeight || 0) - height) > 1) {
        textarea.style.height = `${height}px`;
    }
    if (fieldName === "scenario") {
        textarea.placeholder = "Describe the requested scenario here...";
    }
    syncPromptTextRow(textarea, height);

    if (!textarea.__h3AIScenarioDirectorResizeObserver
        && typeof ResizeObserver !== "undefined") {
        textarea.__h3AIScenarioDirectorResizeObserver = new ResizeObserver((entries) => {
            const entry = entries?.[0];
            const observed = promptTextHeight(
                fieldName,
                entry?.borderBoxSize?.[0]?.blockSize
                    || entry?.contentRect?.height
                    || textarea.offsetHeight,
            );
            if (Math.abs(observed - Number(widget.__h3AIScenarioDirectorHeight || 0)) < 1) {
                return;
            }
            promptTextHeightState(node)[fieldName] = observed;
            applyPromptTextWidgetHeight(widget, observed, minHeight);
            syncPromptTextRow(textarea, observed);
            requestAnimationFrame(() => fitAIScenarioDirectorNode(node));
            app.graph?.setDirtyCanvas?.(true, true);
        });
        textarea.__h3AIScenarioDirectorResizeObserver.observe(textarea);
    }
}

function applyPromptTextLayout(node) {
    const heights = promptTextHeightState(node);
    for (const fieldName of PROMPT_TEXT_FIELDS) {
        const widget = widgetByName(node, fieldName);
        if (!widget || widget.hidden) continue;
        const minHeight = PROMPT_TEXT_FIELD_MIN_HEIGHTS[fieldName];
        const height = promptTextHeight(fieldName, heights[fieldName]);
        applyPromptTextWidgetHeight(widget, height, minHeight);
        for (const textarea of textareaElements(widget)) {
            stylePromptTextarea(node, widget, textarea, fieldName, height);
        }
    }
}

function detailsPanelHeight(node) {
    return node?.properties?.[DETAILS_EXPANDED_PROPERTY]
        ? DETAILS_EXPANDED_HEIGHT
        : DETAILS_COLLAPSED_HEIGHT;
}

function setPromptWidgetValue(node, widget, value) {
    if (!widget) return;
    widget.value = value;
    if (widget.inputEl && "value" in widget.inputEl) {
        widget.inputEl.value = value;
    }
    widget.callback?.call(widget, value, app.canvas, node, [0, 0], null);
    node?.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

function makeDetailsRow(node, fieldName, widget) {
    const row = document.createElement("label");
    row.className = "h3-ai-scenario-director-details-row";
    row.title = String(widget?.options?.tooltip || widget?.tooltip || "");

    const label = document.createElement("span");
    label.textContent = fieldName;

    const textarea = document.createElement("textarea");
    textarea.className = "h3-ai-scenario-director-textarea";
    textarea.value = String(widget?.value ?? "");
    textarea.style.resize = "vertical";
    textarea.style.overflow = "auto";
    textarea.style.minHeight = `${PROMPT_TEXT_FIELD_MIN_HEIGHTS[fieldName]}px`;
    textarea.style.maxHeight = "70vh";
    textarea.style.height = `${promptTextHeight(
        fieldName,
        promptTextHeightState(node)[fieldName],
    )}px`;
    textarea.addEventListener("input", () => {
        setPromptWidgetValue(node, widget, textarea.value);
    });
    textarea.addEventListener("pointerdown", (event) => event.stopPropagation());
    textarea.addEventListener("wheel", (event) => event.stopPropagation());

    if (typeof ResizeObserver !== "undefined") {
        const observer = new ResizeObserver((entries) => {
            const entry = entries?.[0];
            const height = promptTextHeight(
                fieldName,
                entry?.borderBoxSize?.[0]?.blockSize
                    || entry?.contentRect?.height
                    || textarea.offsetHeight,
            );
            promptTextHeightState(node)[fieldName] = height;
        });
        observer.observe(textarea);
        textarea.__h3AIScenarioDirectorResizeObserver = observer;
    }

    row.append(label, textarea);
    return { row, textarea, widget };
}

function syncDetailsControls(node) {
    const bindings = node?._h3AIScenarioDirectorDetailsUI?.bindings;
    if (!bindings) return;
    for (const { textarea, widget } of bindings.values()) {
        const value = String(widget?.value ?? "");
        if (textarea.value !== value) textarea.value = value;
    }
}

function applyDetailsPanelState(node, resize = true) {
    const ui = node?._h3AIScenarioDirectorDetailsUI;
    if (!ui?.root) return;
    const expanded = Boolean(node?.properties?.[DETAILS_EXPANDED_PROPERTY]);
    const height = detailsPanelHeight(node);
    ui.root.style.height = `${height}px`;
    ui.body.style.display = expanded ? "flex" : "none";
    ui.toggle.setAttribute("aria-expanded", String(expanded));
    ui.chevron.textContent = expanded ? "▼" : "▶";
    if (node._h3AIScenarioDirectorDetailsWidget) {
        node._h3AIScenarioDirectorDetailsWidget.computedHeight = height;
    }
    syncDetailsControls(node);
    if (!resize) return;
    fitAIScenarioDirectorNode(node);
    requestAnimationFrame(() => fitAIScenarioDirectorNode(node));
}

function installDetailsPanel(node) {
    if (!isAIScenarioDirectorNode(node) || node?._h3AIScenarioDirectorDetailsUI?.root) {
        syncDetailsControls(node);
        applyDetailsPanelState(node, false);
        return;
    }
    if (typeof node.addDOMWidget !== "function") return;

    const bindings = new Map();
    const root = document.createElement("div");
    root.className = "h3-ai-scenario-director-details";

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "h3-ai-scenario-director-details-toggle";
    toggle.setAttribute("aria-label", "Toggle Scene & Reference Details");
    const title = document.createElement("span");
    title.textContent = "Scene & Reference Details";
    const chevron = document.createElement("span");
    toggle.append(title, chevron);

    const body = document.createElement("div");
    body.className = "h3-ai-scenario-director-details-body";
    for (const fieldName of DETAILS_FIELD_NAMES) {
        const widget = widgetByName(node, fieldName);
        if (!widget) continue;
        const binding = makeDetailsRow(node, fieldName, widget);
        bindings.set(fieldName, binding);
        body.appendChild(binding.row);
    }

    root.append(toggle, body);
    for (const element of [root, body]) {
        element.addEventListener("pointerdown", (event) => event.stopPropagation());
        element.addEventListener("wheel", (event) => event.stopPropagation());
    }
    toggle.addEventListener("click", () => {
        node.properties = node.properties || {};
        node.properties[DETAILS_EXPANDED_PROPERTY] = !Boolean(
            node.properties[DETAILS_EXPANDED_PROPERTY],
        );
        applyDetailsPanelState(node);
    });

    const detailsWidget = node.addDOMWidget(
        "h3_ai_scenario_director_details",
        "scene and reference details",
        root,
        {
            serialize: false,
            hideOnZoom: false,
            getHeight: () => detailsPanelHeight(node),
            getMinHeight: () => detailsPanelHeight(node),
            getMaxHeight: () => detailsPanelHeight(node),
        },
    );
    if (detailsWidget) {
        for (const fieldName of DETAILS_FIELD_NAMES) {
            const widget = widgetByName(node, fieldName);
            if (!widget) continue;
            widget.hidden = true;
            widget.advanced = false;
            widget.options = widget.options || {};
            widget.options.hidden = true;
            widget.options.advanced = false;
        }
        node._h3AIScenarioDirectorDetailsUI = { root, toggle, chevron, body, bindings };
        detailsWidget.serialize = false;
        detailsWidget.computedHeight = detailsPanelHeight(node);
        detailsWidget.computeSize = function (width) {
            return [width, detailsPanelHeight(node)];
        };
        node._h3AIScenarioDirectorDetailsWidget = detailsWidget;
    }
    syncDetailsControls(node);
    applyDetailsPanelState(node, false);
}

function scenarioEditorHeight(node) {
    return promptTextHeight(
        "scenario",
        promptTextHeightState(node).scenario,
    ) + SCENARIO_LABEL_HEIGHT;
}

function syncScenarioEditor(node) {
    const ui = node?._h3AIScenarioDirectorScenarioUI;
    if (!ui?.textarea) return;
    const value = String(ui.widget?.value ?? "");
    if (ui.textarea.value !== value) ui.textarea.value = value;
}

function applyScenarioEditorSize(node, resize = false) {
    const ui = node?._h3AIScenarioDirectorScenarioUI;
    const domWidget = node?._h3AIScenarioDirectorScenarioWidget;
    if (!ui?.root || !domWidget) return;
    const textHeight = promptTextHeight(
        "scenario",
        promptTextHeightState(node).scenario,
    );
    const height = textHeight + SCENARIO_LABEL_HEIGHT;
    ui.textarea.style.height = `${textHeight}px`;
    ui.root.style.height = `${height}px`;
    domWidget.computedHeight = height;
    syncScenarioEditor(node);
    if (!resize) return;
    fitAIScenarioDirectorNode(node);
    requestAnimationFrame(() => fitAIScenarioDirectorNode(node));
}

function installScenarioEditor(node) {
    if (!isAIScenarioDirectorNode(node) || node?._h3AIScenarioDirectorScenarioUI?.root) {
        syncScenarioEditor(node);
        applyScenarioEditorSize(node, false);
        return;
    }
    if (typeof node.addDOMWidget !== "function") return;
    const widget = widgetByName(node, "scenario");
    if (!widget) return;

    const root = document.createElement("label");
    root.className = "h3-ai-scenario-director-scenario";
    const label = document.createElement("span");
    label.textContent = "scenario";
    const textarea = document.createElement("textarea");
    textarea.className = "h3-ai-scenario-director-textarea";
    textarea.value = String(widget.value ?? "");
    textarea.placeholder = "Describe the requested scenario here...";
    textarea.style.resize = "vertical";
    textarea.style.overflow = "auto";
    textarea.style.minHeight = `${PROMPT_TEXT_FIELD_MIN_HEIGHTS.scenario}px`;
    textarea.style.maxHeight = "70vh";
    root.append(label, textarea);
    for (const element of [root, textarea]) {
        element.addEventListener("pointerdown", (event) => event.stopPropagation());
        element.addEventListener("wheel", (event) => event.stopPropagation());
    }
    textarea.addEventListener("input", () => {
        setPromptWidgetValue(node, widget, textarea.value);
    });

    const scenarioWidget = node.addDOMWidget(
        "h3_ai_scenario_director_scenario",
        "scenario",
        root,
        {
            serialize: false,
            hideOnZoom: false,
            getHeight: () => scenarioEditorHeight(node),
            getMinHeight: () => scenarioEditorHeight(node),
            getMaxHeight: () => scenarioEditorHeight(node),
        },
    );
    if (!scenarioWidget) return;

    widget.hidden = true;
    widget.advanced = false;
    widget.options = widget.options || {};
    widget.options.hidden = true;
    widget.options.advanced = false;
    scenarioWidget.serialize = false;
    scenarioWidget.computedHeight = scenarioEditorHeight(node);
    scenarioWidget.computeSize = function (width) {
        return [width, scenarioEditorHeight(node)];
    };
    node._h3AIScenarioDirectorScenarioUI = { root, textarea, widget };
    node._h3AIScenarioDirectorScenarioWidget = scenarioWidget;

    if (typeof ResizeObserver !== "undefined") {
        const observer = new ResizeObserver((entries) => {
            const entry = entries?.[0];
            const height = promptTextHeight(
                "scenario",
                entry?.borderBoxSize?.[0]?.blockSize
                    || entry?.contentRect?.height
                    || textarea.offsetHeight,
            );
            const heights = promptTextHeightState(node);
            if (Math.abs(height - Number(heights.scenario || 0)) < 1) return;
            heights.scenario = height;
            applyScenarioEditorSize(node, true);
        });
        observer.observe(textarea);
        textarea.__h3AIScenarioDirectorResizeObserver = observer;
    }
    applyScenarioEditorSize(node, false);
}

function fitAIScenarioDirectorNode(node) {
    if (!isAIScenarioDirectorNode(node)) return;
    ensureAIScenarioDirectorStyle();
    applyAIScenarioDirectorTheme(node);
    applyPromptTextLayout(node);
    applyDetailsPanelState(node, false);
    applyScenarioEditorSize(node, false);
    const computed = node.computeSize?.();
    const width = Math.max(Number(node.size?.[0] || 0), Number(computed?.[0] || 0), 560);
    const height = Math.max(
        Number(computed?.[1] || 0) + COPY_BUTTON_BOTTOM_PADDING,
        760 + COPY_BUTTON_BOTTOM_PADDING,
    );
    node.setSize?.([width, height]);
    node.setDirtyCanvas?.(true, true);
}

function scheduleAIScenarioDirectorLayout(node) {
    for (const delay of [0, 100, 500]) {
        setTimeout(() => fitAIScenarioDirectorNode(node), delay);
    }
}

function unwrapUiValue(value) {
    let current = value;
    for (let depth = 0; depth < 3 && Array.isArray(current) && current.length === 1; depth++) {
        current = current[0];
    }
    return current;
}

function extractState(message) {
    const candidates = [
        message,
        message?.output,
        message?.ui,
        message?.output?.ui,
    ];
    for (const candidate of candidates) {
        if (!candidate || typeof candidate !== "object") continue;
        const state = unwrapUiValue(candidate.h3_ai_scenario_director_state);
        if (state && typeof state === "object" && !Array.isArray(state)) {
            return state;
        }
    }
    return null;
}

function applyState(node, state) {
    if (!isAIScenarioDirectorNode(node) || !state) return;
    installPromptOutputPanel(node);
    const value = String(state[RESULT_FIELD] ?? "");
    node.__h3AIScenarioDirectorOutput = value;
    if (node.__h3AIScenarioDirectorOutputTextarea) {
        node.__h3AIScenarioDirectorOutputTextarea.value = value;
    }
    if (node.__h3AIScenarioDirectorFallbackWidget) {
        node.__h3AIScenarioDirectorFallbackWidget.value = value;
    }
    node.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

async function copyPromptOutput(node) {
    const value = String(node.__h3AIScenarioDirectorOutput ?? "");
    if (!value) return;
    await navigator.clipboard.writeText(value);
}

function installPromptOutputPanel(node) {
    if (!isAIScenarioDirectorNode(node) || node.__h3AIScenarioDirectorOutputPanel) return;
    ensureAIScenarioDirectorStyle();
    applyAIScenarioDirectorTheme(node);
    node.__h3AIScenarioDirectorOutputPanel = true;
    node.__h3AIScenarioDirectorOutput = "";

    if (typeof node.addDOMWidget === "function") {
        const root = document.createElement("div");
        root.className = "h3-ai-scenario-director-output";
        const textarea = document.createElement("textarea");
        textarea.readOnly = true;
        textarea.placeholder = "Generated Prompt Builder block will appear here.";
        textarea.addEventListener("pointerdown", (event) => event.stopPropagation());
        textarea.addEventListener("wheel", (event) => event.stopPropagation());
        root.append(textarea);
        const widget = node.addDOMWidget(
            "h3_ai_scenario_director_output",
            "prompt output",
            root,
            {
                serialize: false,
                hideOnZoom: false,
                getHeight: () => PROMPT_OUTPUT_HEIGHT + COPY_BUTTON_TOP_GAP,
                getMinHeight: () => PROMPT_OUTPUT_HEIGHT + COPY_BUTTON_TOP_GAP,
                getMaxHeight: () => PROMPT_OUTPUT_HEIGHT + COPY_BUTTON_TOP_GAP,
            },
        );
        if (widget) {
            widget.computedHeight = PROMPT_OUTPUT_HEIGHT + COPY_BUTTON_TOP_GAP;
            widget.computeSize = function (width) {
                return [width, PROMPT_OUTPUT_HEIGHT + COPY_BUTTON_TOP_GAP];
            };
            node.__h3AIScenarioDirectorOutputTextarea = textarea;
            return;
        }
    }

    const fallback = node.addWidget(
        "text", RESULT_FIELD, "", () => {}, { multiline: true });
    fallback.serialize = false;
    node.__h3AIScenarioDirectorFallbackWidget = fallback;
}

function installCopyControls(node) {
    if (!isAIScenarioDirectorNode(node) || node.__h3AIScenarioDirectorCopyControls) return;
    ensureAIScenarioDirectorStyle();
    applyAIScenarioDirectorTheme(node);
    node.__h3AIScenarioDirectorCopyControls = true;
    node.properties = node.properties || {};
    installDetailsPanel(node);
    installScenarioEditor(node);
    installPromptOutputPanel(node);
    const copyButton = node.addWidget(
        "button",
        "Copy complete prompt block",
        null,
        async () => {
            try {
                await copyPromptOutput(node);
            } catch (error) {
                console.error(
                    "[Multishot-Advance] AI Scenario Director copy failed",
                    error,
                );
            }
        },
    );
    copyButton.serialize = false;
    node.setSize?.([
        Math.max(Number(node.size?.[0] || 0), 560),
        Math.max(Number(node.size?.[1] || 0), 760 + COPY_BUTTON_BOTTOM_PADDING),
    ]);
    scheduleAIScenarioDirectorLayout(node);
}

app.registerExtension({
    name: "h3.aiScenarioDirector",

    setup() {
        api.addEventListener?.("executed", (event) => {
            const detail = event?.detail;
            const node = app.graph?.getNodeById?.(detail?.node);
            if (!isAIScenarioDirectorNode(node)) return;
            const state = extractState(detail);
            if (state) applyState(node, state);
        });
    },

    nodeCreated(node) {
        if (isAIScenarioDirectorNode(node)) installCopyControls(node);
    },

    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData?.name !== NODE_TYPE) return;
        const originalCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = originalCreated?.apply(this, arguments);
            installCopyControls(this);
            scheduleAIScenarioDirectorLayout(this);
            return result;
        };

        const originalConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = originalConfigure?.apply(this, arguments);
            scheduleAIScenarioDirectorLayout(this);
            return result;
        };
    },
});
