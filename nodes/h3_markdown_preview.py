# -*- coding: utf-8 -*-
"""Simple markdown/text preview node for H3 Multishot Advance."""


def _h3_md_text(value):
    return str(value or "")


class MultishotAdvanceMarkdownPreview:
    """Display any connected STRING/TEXT value in the ComfyUI node UI."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {
                    "forceInput": True,
                    "multiline": True,
                    "default": "",
                    "tooltip": "Connect any STRING/TEXT output here. The node "
                               "displays it cleanly and passes the same text "
                               "through."
                }),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("text_out",)
    FUNCTION = "preview"
    CATEGORY = "conditioning/minimax"
    OUTPUT_NODE = True

    def preview(self, text):
        text = _h3_md_text(text).strip()
        if not text:
            text = "_No text received._"
        return {
            "ui": {"h3_markdown_preview": [text], "text": [text]},
            "result": (text,),
        }


NODE_CLASS_MAPPINGS = {
    "MultishotAdvanceMarkdownPreview": MultishotAdvanceMarkdownPreview,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvanceMarkdownPreview": "Multishot Advance Markdown Preview",
}
