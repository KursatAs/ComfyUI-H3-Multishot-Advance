import { app } from "../../scripts/app.js";

const NODE_TYPES = new Set(["MultishotAdvanceMarkdownPreview"]);
const STYLE_ID = "h3-markdown-preview-style";
const PROP_LAST_TEXT = "h3_markdown_preview_last_text";
const MIN_PREVIEW_HEIGHT = 180;
const DEFAULT_NODE_SIZE = [620, 320];
const MIN_PREVIEW_WIDTH = 220;
const PREVIEW_TOP_FALLBACK = 78;
const PREVIEW_BOTTOM_PADDING = 12;

function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
        .h3-md-preview-root {
            width: 100%;
            height: 100%;
            min-height: 0;
            max-height: none;
            overflow: auto;
            box-sizing: border-box;
            padding: 10px 12px;
            border: 1px solid rgba(255,255,255,.14);
            border-radius: 6px;
            background: #141414;
            color: #dedede;
            font: 12px/1.45 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
            white-space: normal;
        }
        .h3-md-preview-root h1,
        .h3-md-preview-root h2,
        .h3-md-preview-root h3 {
            margin: .25em 0 .45em;
            color: #fff;
            line-height: 1.2;
        }
        .h3-md-preview-root h1 { font-size: 18px; }
        .h3-md-preview-root h2 { font-size: 15px; }
        .h3-md-preview-root h3 { font-size: 13px; }
        .h3-md-preview-root p { margin: .35em 0; }
        .h3-md-preview-root ul { margin: .35em 0 .55em 1.2em; padding: 0; }
        .h3-md-preview-root li { margin: .2em 0; }
        .h3-md-preview-root pre {
            margin: .5em 0;
            padding: 8px;
            overflow: auto;
            border-radius: 4px;
            background: #080808;
            border: 1px solid rgba(255,255,255,.1);
            white-space: pre-wrap;
            font: 11px/1.35 ui-monospace, SFMono-Regular, Consolas, monospace;
        }
        .h3-md-preview-root code {
            font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
            color: #f0d38a;
        }
        .h3-md-preview-root .h3-md-line {
            white-space: pre-wrap;
            word-break: break-word;
        }
        .h3-md-preview-empty {
            color: #888;
            font-style: italic;
        }
    `;
    document.head?.appendChild(style);
}

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function inlineMarkdown(line) {
    return escapeHtml(line)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function renderMarkdown(text) {
    const raw = String(text ?? "").replace(/\r\n/g, "\n").trim();
    if (!raw) return '<p class="h3-md-preview-empty">No text received.</p>';

    const lines = raw.split("\n");
    const out = [];
    let inCode = false;
    let codeLines = [];
    let inList = false;

    const closeList = () => {
        if (inList) {
            out.push("</ul>");
            inList = false;
        }
    };
    const closeCode = () => {
        if (inCode) {
            out.push(`<pre>${escapeHtml(codeLines.join("\n"))}</pre>`);
            codeLines = [];
            inCode = false;
        }
    };

    for (const line of lines) {
        if (/^\s*```/.test(line)) {
            if (inCode) closeCode();
            else {
                closeList();
                inCode = true;
                codeLines = [];
            }
            continue;
        }
        if (inCode) {
            codeLines.push(line);
            continue;
        }

        const trimmed = line.trim();
        if (!trimmed) {
            closeList();
            out.push("<p></p>");
            continue;
        }
        const heading = trimmed.match(/^(#{1,3})\s+(.+)$/);
        if (heading) {
            closeList();
            const level = heading[1].length;
            out.push(`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`);
            continue;
        }
        const bullet = trimmed.match(/^[-*]\s+(.+)$/);
        if (bullet) {
            if (!inList) {
                out.push("<ul>");
                inList = true;
            }
            out.push(`<li>${inlineMarkdown(bullet[1])}</li>`);
            continue;
        }
        closeList();
        out.push(`<p class="h3-md-line">${inlineMarkdown(line)}</p>`);
    }
    closeCode();
    closeList();
    return out.join("");
}

function textFromMessage(message) {
    const own = message?.h3_markdown_preview;
    if (Array.isArray(own)) return String(own[0] ?? "");
    if (typeof own === "string") return own;
    const generic = message?.text;
    if (Array.isArray(generic)) return String(generic[0] ?? "");
    if (typeof generic === "string") return generic;
    return "";
}

function updatePreview(node, text) {
    ensureStyle();
    if (!node._h3MarkdownRoot) return;
    const value = String(text ?? "");
    node._h3MarkdownRoot.innerHTML = renderMarkdown(value);
    node.properties = node.properties || {};
    node.properties[PROP_LAST_TEXT] = value;
    node.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

function finitePositive(value, fallback = 0) {
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : fallback;
}

function markdownPreviewTop(node) {
    const widget = node?._h3MarkdownWidget;
    return finitePositive(widget?.y, finitePositive(widget?.last_y, PREVIEW_TOP_FALLBACK));
}

function markdownPreviewHeight(node) {
    const nodeHeight = finitePositive(node?.size?.[1], DEFAULT_NODE_SIZE[1]);
    const available = Math.floor(nodeHeight - markdownPreviewTop(node) - PREVIEW_BOTTOM_PADDING);
    return Math.max(MIN_PREVIEW_HEIGHT, available);
}

function applyMarkdownPreviewLayout(node) {
    if (!node?._h3MarkdownRoot) return;
    const width = Math.max(
        Math.floor(Number(node?.size?.[0]) || DEFAULT_NODE_SIZE[0]) - 28,
        MIN_PREVIEW_WIDTH);
    const height = markdownPreviewHeight(node);
    const root = node._h3MarkdownRoot;
    root.style.width = `${width}px`;
    root.style.height = `${height}px`;
    root.style.minHeight = "0";
    root.style.maxHeight = "none";
    if (node._h3MarkdownWidget) {
        const widget = node._h3MarkdownWidget;
        widget.computedHeight = height;
        widget.options = widget.options || {};
        widget.options.getHeight = () => markdownPreviewHeight(node);
        widget.options.getMinHeight = () => MIN_PREVIEW_HEIGHT;
    }
    node.setDirtyCanvas?.(true, true);
    app.graph?.setDirtyCanvas?.(true, true);
}

function scheduleMarkdownPreviewLayout(node) {
    applyMarkdownPreviewLayout(node);
    for (const delay of [50, 250, 1000]) {
        setTimeout(() => applyMarkdownPreviewLayout(node), delay);
    }
}

function install(node) {
    ensureStyle();
    if (node._h3MarkdownRoot) return;
    node.size = node.size || [...DEFAULT_NODE_SIZE];
    if (!Number.isFinite(Number(node.size[0])) || Number(node.size[0]) <= 0) {
        node.size[0] = DEFAULT_NODE_SIZE[0];
    }
    if (!Number.isFinite(Number(node.size[1])) || Number(node.size[1]) <= 0) {
        node.size[1] = DEFAULT_NODE_SIZE[1];
    }
    const root = document.createElement("div");
    root.className = "h3-md-preview-root";
    root.innerHTML = renderMarkdown(node.properties?.[PROP_LAST_TEXT] ?? "");
    node._h3MarkdownRoot = root;

    const widget = node.addDOMWidget?.("h3_markdown_preview", "preview", root, {
        serialize: false,
        hideOnZoom: false,
        // Keep the DOM widget tied to the current node body height. Returning
        // "100%" here can be retained by ComfyUI as the previous allocated
        // height, which makes the node grow-only after a manual resize.
        getHeight: () => markdownPreviewHeight(node),
        getMinHeight: () => MIN_PREVIEW_HEIGHT,
    });
    if (widget) {
        node._h3MarkdownWidget = widget;
        widget.computedHeight = markdownPreviewHeight(node);
    }
    scheduleMarkdownPreviewLayout(node);
}

app.registerExtension({
    name: "h3.markdownPreview",

    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!NODE_TYPES.has(nodeData?.name)) return;

        const origCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = origCreated?.apply(this, arguments);
            install(this);
            scheduleMarkdownPreviewLayout(this);
            return r;
        };

        const origConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
            const r = origConfigure?.apply(this, arguments);
            queueMicrotask(() => {
                install(this);
                updatePreview(this, this.properties?.[PROP_LAST_TEXT] ?? "");
                scheduleMarkdownPreviewLayout(this);
            });
            return r;
        };

        const origExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const r = origExecuted?.apply(this, arguments);
            install(this);
            updatePreview(this, textFromMessage(message));
            scheduleMarkdownPreviewLayout(this);
            return r;
        };

        const origResize = nodeType.prototype.onResize;
        nodeType.prototype.onResize = function () {
            const r = origResize?.apply(this, arguments);
            scheduleMarkdownPreviewLayout(this);
            return r;
        };
    },
});
