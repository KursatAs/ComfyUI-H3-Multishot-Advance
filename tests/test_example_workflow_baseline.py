"""Known prompt-contract gaps in the bundled workflow snapshots."""

import json
import re
import unittest
from pathlib import Path

from nodes.h3_prompt_contract import PromptIssueLevel, parse_prompt


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_FILES = (
    PROJECT_ROOT / "example_workflows" / "H3-Multishot-Advance_Example.json",
    PROJECT_ROOT / "example_workflows" / "H3-Multishot-Advance_PROJECT_Example.json",
)


def load_workflow(path):
    return json.loads(path.read_text(encoding="utf-8"))


def find_node(workflow, node_type):
    return next(node for node in workflow["nodes"] if node["type"] == node_type)


def prompt_blocks(text):
    return [part.strip() for part in re.split(r"(?m)^---\s*$", text)
            if part.strip()]


def prompt_errors(text):
    return [
        issue
        for block in prompt_blocks(text)
        for issue in parse_prompt(block).issues
        if issue.level == PromptIssueLevel.ERROR
    ]


class BundledWorkflowBaselineTests(unittest.TestCase):
    @unittest.expectedFailure
    def test_basic_workflow_prompt_is_contract_clean(self):
        workflow = load_workflow(WORKFLOW_FILES[0])
        prompt_node = find_node(workflow, "PrimitiveStringMultiline")
        self.assertEqual(prompt_errors(prompt_node["widgets_values"][0]), [])

    @unittest.expectedFailure
    def test_project_workflow_prompt_is_contract_clean(self):
        workflow = load_workflow(WORKFLOW_FILES[1])
        project_node = find_node(workflow, "MultishotAdvanceProject")
        self.assertEqual(prompt_errors(project_node["widgets_values"][1]), [])

    @unittest.expectedFailure
    def test_workflows_do_not_duplicate_identity_and_start_image_source(self):
        duplicate_sources = []
        for path in WORKFLOW_FILES:
            workflow = load_workflow(path)
            sampler = find_node(workflow, "MultishotAdvanceSampler")
            input_links = {item["name"]: item.get("link")
                           for item in sampler["inputs"]}
            links = {link[0]: (link[1], link[2]) for link in workflow["links"]}
            duplicate_sources.append(
                links[input_links["reference_images"]]
                == links[input_links["start_image"]]
            )
        self.assertEqual(duplicate_sources, [False, False])


if __name__ == "__main__":
    unittest.main()
