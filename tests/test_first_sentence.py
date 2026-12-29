"""Free tests: too loud or too quiet has to be said in words, and by code.  python -m unittest

In a test on December 29, 2026 the AI gave both numbers and wrote "outside the tolerance", four times.
The reader had to work out alone if the file was too loud or too quiet."""
import json
import unittest

from vqc import explain, rules, run

QUIET = {"id": "F1", "type": "loudness", "verdict": "fault", "why": "the file is too quiet overall", "start": None, "end": None,
         "measured": {"loudness_lufs": -25.8, "target_lufs": -23.0, "difference_lu": 2.8, "tolerance_lu": 1.2}}
LOUD = {**QUIET, "why": "the file is too loud overall", "measured": {**QUIET["measured"], "loudness_lufs": -20.2}}
PEAK = {"id": "F1", "type": "true_peak", "verdict": "fault", "why": "the loudest peak is over the limit", "start": None, "end": None,
        "measured": {"true_peak_dbtp": 0.6, "limit_dbtp": -1.0, "over_by_db": 1.6, "meter_error_db": 0.3}}
BLACK = {"id": "F1", "type": "black", "verdict": "fault", "why": "the picture went black in one step while the sound carried on",
         "start": 75.5, "end": 76.7, "measured": {"length_s": 1.2}}
STEP = "Compare the level with the source."


def written(finding, explanation, step=STEP):
    """What the operator reads after the AI wrote this."""
    reply = json.dumps({"entries": [{"id": finding["id"], "explanation": explanation, "next_step": step}]})
    return explain.explain([finding], lambda system, message: (reply, 10, 10), run.new_spending(1.0))[finding["id"]]["explanation"]


class FirstSentence(unittest.TestCase):
    def test_code_says_too_quiet_when_the_ai_only_gives_numbers(self):
        """Word for word what the AI wrote in a test."""
        ai = "The file measures -25.8 LUFS against a target of -23.0 LUFS, a difference of 2.8 LU, which is outside the tolerance of 1.2 LU."
        self.assertEqual(written(QUIET, ai), "The file is too quiet overall. " + ai)

    def test_code_says_too_loud(self):
        self.assertTrue(written(LOUD, "The file measures -20.2 LUFS.").startswith("The file is too loud overall. The file measures"))

    def test_it_is_not_said_twice(self):
        ai = "The file is too quiet: it measures -25.8 LUFS against a target of -23.0 LUFS."
        self.assertEqual(written(QUIET, ai), ai)

    def test_the_wrong_way_round_goes_back_to_the_ai(self):
        with self.assertRaises(explain.TryAgain):
            written(QUIET, "The file is too loud, it measures -25.8 LUFS.")

    def test_not_too_loud_but_too_quiet_is_the_right_way_round(self):
        ai = "The file isn't too loud, it is too quiet: -25.8 LUFS."
        self.assertEqual(written(QUIET, ai), ai)

    def test_a_warning_in_the_next_step_is_fine(self):
        text = written(QUIET, "The file measures -25.8 LUFS.", "Raise the level, and check that it isn't too loud afterwards.")
        self.assertTrue(text.startswith("The file is too quiet overall."))

    def test_a_peak_that_is_only_listed_gets_its_sentence(self):
        """Word for word from the same test."""
        self.assertTrue(written(PEAK, "The loudest peak reads 0.6 dBTP against a limit of -1.0 dBTP.").startswith("The loudest peak is over the limit. The loudest"))
        ai = "The loudest peak is 0.6 dBTP, which is above the limit of -1.0 dBTP."
        self.assertEqual(written(PEAK, ai), ai)

    def test_over_in_another_meaning_does_not_count(self):
        ai = "The loudest peak over the whole file reads 0.6 dBTP. The limit is -1.0 dBTP."
        self.assertEqual(written(PEAK, ai), "The loudest peak is over the limit. " + ai)

    def test_a_peak_that_is_over_is_not_called_under(self):
        for wrong in ("The loudest peak is under the limit of -1.0 dBTP.", "At 0.6 dBTP it stays just below the -1.0 dBTP limit."):
            with self.assertRaises(explain.TryAgain, msg=wrong):
                written(PEAK, wrong)
        for right in ("The loudest peak is above the limit. It is not clear whether it is below the limit in the source.", "The peak is over the limit and may be within the limit on another meter."):
            self.assertEqual(written(PEAK, right), right)

    def test_the_error_of_the_meter_is_not_how_far_the_peak_is_over(self):
        """Word for word from the same test, where the peak was 0.2 dB over the limit."""
        close = {**PEAK, "verdict": "person", "why": "the peak is over the limit by less than the meter error",
                 "measured": {"true_peak_dbtp": -0.8, "limit_dbtp": -1.0, "over_by_db": 0.2, "meter_error_db": 0.3}}
        start = "The loudest peak measures -0.8 dBTP, which is above the limit of -1.0 dBTP. "
        for wrong in ("The difference of 0.3 dB is smaller than the meter's own error.", "It is over by 0.3 dB.", "It exceeds the limit of -1.0 dBTP by only 0.3 dB."):
            with self.assertRaises(explain.TryAgain, msg=wrong):
                written(close, start + wrong)
        for right in ("The difference of 0.2 dB is smaller than the meter's own error of 0.3 dB.", "The meter can be wrong by 0.3 dB.", "It is over by 0.2 dB, and the meter error is 0.3 dB."):
            self.assertEqual(written(close, start + right), start + right)
        same = {**close, "measured": {**close["measured"], "true_peak_dbtp": -0.7, "over_by_db": 0.3}}
        self.assertIn("by 0.3 dB", written(same, "The peak of -0.7 dBTP is over the limit by 0.3 dB."))

    def test_other_findings_stay_as_the_ai_wrote_them(self):
        self.assertEqual(written(BLACK, "The picture went black for 1.2 seconds."), "The picture went black for 1.2 seconds.")


class WhatTheAiReads(unittest.TestCase):
    def test_how_far_the_peak_is_over_is_worked_out_by_code(self):
        """The AI took the meter's error of 0.3 for the difference, because that one wasn't there."""
        (found,) = rules.check_loudness({"loudness": -23.0, "true_peak": -0.8}, run.LIMITS)
        self.assertEqual((found["verdict"], found["measured"]["over_by_db"]), ("person", 0.2))
        (found,) = rules.check_loudness({"loudness": -23.0, "true_peak": 0.6}, run.LIMITS)
        self.assertEqual((found["verdict"], found["measured"]["over_by_db"]), ("fault", 1.6))

    def test_it_says_which_caption_was_up_first(self):
        """"First caption 10, second caption 9" reads like a mix up, so the AI turned the two around."""
        cues = [{"number": 9, "start": 26.1, "end": 28.0, "lines": ["b"]}, {"number": 10, "start": 24.0, "end": 26.9, "lines": ["a"]}]
        (found,) = [f for f in rules.check_captions(cues, [], 30.0, None, run.LIMITS)]
        told = explain.facts({**found, "id": "F1"})["measured"]
        self.assertEqual((told["caption_on_screen_first"], told["caption_that_came_on_during_it"]), (10, 9))
        self.assertEqual(found["measured"]["first_caption"], 10)          # the report keeps its old names

    def test_it_says_that_sound_is_not_always_speech(self):
        gap = {"id": "F1", "type": "caption_gap", "verdict": "person", "why": "there is sound but no caption for a long time", "start": 262.0, "end": 273.5,
               "measured": {"length_s": 11.5, "allowed_s": 8.0}}
        self.assertIn("not known if anyone speaks", explain.facts(gap)["what_was_seen"])


if __name__ == "__main__":
    unittest.main()
