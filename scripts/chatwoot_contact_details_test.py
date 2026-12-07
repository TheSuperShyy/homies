# -*- coding: utf-8 -*-
"""The unrecognised label's rule (chatwoot_contact_details.label_plan), with no network in it.

    python scripts/chatwoot_contact_details_test.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chatwoot_contact_details as D  # noqa: E402


class LabelPlan(unittest.TestCase):
    def test_a_number_not_in_oxs_gets_the_label(self):
        self.assertEqual(D.label_plan(False, []), [D.LABEL])

    def test_the_other_labels_are_kept_when_it_goes_on(self):
        self.assertEqual(D.label_plan(False, ["handover", "after-hours"]), ["handover", "after-hours", D.LABEL])

    def test_a_number_in_oxs_loses_it_and_keeps_the_rest(self):
        self.assertEqual(D.label_plan(True, ["handover", D.LABEL]), ["handover"])

    def test_nothing_to_do_when_it_is_right_already(self):
        self.assertIsNone(D.label_plan(False, [D.LABEL]))
        self.assertIsNone(D.label_plan(True, ["handover"]))
        self.assertIsNone(D.label_plan(True, None))

    def test_the_label_is_a_title_chatwoot_accepts(self):
        # letters, digits, hyphens and underscores only, no spaces
        self.assertNotIn(" ", D.LABEL)


if __name__ == "__main__":
    unittest.main()
