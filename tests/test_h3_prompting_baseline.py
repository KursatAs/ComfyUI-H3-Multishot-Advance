"""Characterization checks for the pre-contract prompt helper."""

import unittest

from nodes import h3_prompting


compose_ref2va = getattr(h3_prompting, "_compose_ref2va")


class ExistingPromptingBaselineTests(unittest.TestCase):
    def test_existing_helper_places_definitions_before_description(self):
        prompt = compose_ref2va(
            "subject_definitions:\n<Subject 1> is the woman in <Picture 1>.",
            "summary:\n[reference generation] A portrait-driven shot.",
            "retention_analysis:\n<Subject 1>: fully_preserved - identity.",
            "[Shot 1] The woman looks toward the camera.",
        )
        self.assertLess(
            prompt.index("subject_definitions:"),
            prompt.index("detailed_description:"),
        )

    @unittest.expectedFailure
    def test_existing_helper_meets_the_full_six_section_contract(self):
        prompt = compose_ref2va(
            "subject_definitions:\n<Subject 1> is the woman in <Picture 1>.",
            "summary:\n[reference generation] A portrait-driven shot.",
            "retention_analysis:\n<Subject 1>: fully_preserved - identity.",
            "[Shot 1] The woman looks toward the camera.",
        )
        expected = (
            "subject_definitions:",
            "summary:",
            "retention_analysis:",
            "detailed_description:",
            "overall_soundscape:",
            "non_diegetic_music:",
        )
        positions = [prompt.index(header) for header in expected]
        self.assertEqual(positions, sorted(positions))


if __name__ == "__main__":
    unittest.main()
