"""Workflow metadata regression tests for the H3 video saver."""

import json
import os
import unittest
from pathlib import Path

from nodes.h3_video_save_player import (
    _build_command,
    _metadata_entries,
    _write_metadata_file,
)


class H3VideoMetadataTests(unittest.TestCase):
    def test_prompt_and_workflow_are_separate_container_tags(self):
        prompt = {"1": {"class_type": "Example", "inputs": {}}}
        workflow = {"version": 0.4, "nodes": [], "links": []}

        entries = _metadata_entries(
            prompt,
            {"workflow": workflow, "custom": {"value": 7}},
        )

        self.assertNotIn("comment", entries)
        self.assertEqual(json.loads(entries["prompt"]), prompt)
        self.assertEqual(json.loads(entries["workflow"]), workflow)
        self.assertEqual(json.loads(entries["custom"]), {"value": 7})

    def test_ffmetadata_file_uses_dedicated_keys(self):
        entries = _metadata_entries(
            {"1": {"class_type": "Example"}},
            {"workflow": {"version": 0.4, "nodes": [], "links": []}},
        )
        path = _write_metadata_file(entries)
        try:
            text = Path(path).read_text(encoding="utf-8")
        finally:
            os.remove(path)

        self.assertTrue(text.startswith(";FFMETADATA1\n"))
        self.assertIn("prompt=", text)
        self.assertIn("workflow=", text)
        self.assertNotIn("comment=", text)

    def test_isobmff_commands_enable_custom_metadata_tags(self):
        mp4 = self._command("MP4")
        mov = self._command("MOV")

        self.assertEqual(
            mp4[mp4.index("-movflags") + 1],
            "use_metadata_tags+faststart",
        )
        self.assertEqual(
            mov[mov.index("-movflags") + 1],
            "use_metadata_tags",
        )
        self.assertEqual(mp4[mp4.index("-map_metadata") + 1], "1")

    def test_webm_keeps_named_metadata_without_movflags(self):
        webm = self._command("WebM")

        self.assertNotIn("-movflags", webm)
        self.assertEqual(webm[webm.index("-map_metadata") + 1], "1")

    @staticmethod
    def _command(container):
        return _build_command(
            "ffmpeg",
            "output." + container.lower(),
            2,
            2,
            24.0,
            container,
            "VP9" if container == "WebM" else "H.264",
            19,
            "medium",
            "8-bit",
            None,
            "Auto",
            "192k",
            False,
            "metadata.ffmetadata",
            "libvpx-vp9" if container == "WebM" else "libx264",
        )


if __name__ == "__main__":
    unittest.main()
