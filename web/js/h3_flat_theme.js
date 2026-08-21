import { app } from "../../scripts/app.js";

const THEMED_NODE_TYPES = new Set([
    "MultishotAdvanceSampler",
    "MultishotAdvanceMultiModelLoader",
    "MultishotAdvancePromptBuilder",
    "MultishotAdvanceMarkdownPreview",
    "MultishotAdvanceVideoSavePlayer",
    "MultishotAdvanceProject",
    "MultishotAdvanceCartridgeLoader",
    "MultishotAdvanceControls",
    "MultishotAdvanceSpeedBoosters",
]);

export const H3_FLAT_THEME = Object.freeze({
    title: "#035d6c",
    body: "#2b2b2b",
    accent: "#689ea7",
    surface: "#232323",
    surfaceRaised: "#323232",
    input: "#1f1f1f",
    border: "#414141",
    borderSubtle: "#383838",
    text: "#e6e6e6",
    textMuted: "#a0a0a0",
});

function isThemedNode(node) {
    const type = String(node?.type || node?.comfyClass || "");
    return THEMED_NODE_TYPES.has(type);
}

function applyFlatNodeTheme(node) {
    if (!isThemedNode(node)) return;
    // KursatAs 2026-08-22: all Multishot Advance nodes share one flat canvas
    // identity. This changes presentation only; widget order, values, links,
    // and backend node contracts remain untouched.
    node.color = H3_FLAT_THEME.title;
    node.bgcolor = H3_FLAT_THEME.body;
    node.boxcolor = H3_FLAT_THEME.accent;
    const boxShape = globalThis.LiteGraph?.BOX_SHAPE;
    if (boxShape !== undefined) node.shape = boxShape;
    node.setDirtyCanvas?.(true, true);
}

function patchNodeType(nodeType) {
    const prototype = nodeType?.prototype;
    if (!prototype || prototype.__h3FlatThemePatched) return;
    prototype.__h3FlatThemePatched = true;

    const originalCreated = prototype.onNodeCreated;
    prototype.onNodeCreated = function () {
        const result = originalCreated?.apply(this, arguments);
        applyFlatNodeTheme(this);
        return result;
    };

    const originalConfigure = prototype.onConfigure;
    prototype.onConfigure = function () {
        const result = originalConfigure?.apply(this, arguments);
        // KursatAs 2026-08-22: workflow JSON may restore an older saved node
        // color after creation, so reapply the product theme after configure.
        queueMicrotask(() => applyFlatNodeTheme(this));
        return result;
    };
}

app.registerExtension({
    name: "h3.multishotAdvance.flatTheme",

    setup() {
        for (const node of app.graph?._nodes || []) applyFlatNodeTheme(node);
    },

    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!THEMED_NODE_TYPES.has(String(nodeData?.name || ""))) return;
        patchNodeType(nodeType);
    },

    nodeCreated(node) {
        applyFlatNodeTheme(node);
    },

    loadedGraphNode(node) {
        applyFlatNodeTheme(node);
    },
});
