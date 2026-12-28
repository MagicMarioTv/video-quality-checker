"""Free tests: no model is called and no video is needed.  python -m unittest"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from vqc import captions, explain, measure, rules, run

LIMITS = run.LIMITS
FAULT = {"id": "F1", "type": "black", "verdict": "fault", "why": "the picture went black in one step while the sound carried on",
         "start": 75.5, "end": 76.7, "measured": {"length_s": 1.2}}


def picture(average, brightest=None, change=None, freezes=()):
    n = len(average)
    return {"times": [i / 25 for i in range(n)], "average": average, "brightest": brightest or [200 if a > 20 else 16 for a in average],
            "change": change or [2.0] * n, "freezes": [list(f) for f in freezes], "frame": 0.04, "end": n / 25}


def sound(*parts):
    """parts are (seconds, level) for two equal channels"""
    level = np.concatenate([np.full(round(s / 0.01), v, float) for s, v in parts])
    return {"level": np.stack([level, level], axis=1), "loudness": -23.0, "true_peak": -6.0}


def answer(explanation="The picture went black for 1.2 seconds.", step="Compare 01:15.50 with the source.", id="F1"):
    return json.dumps({"entries": [{"id": id, "explanation": explanation, "next_step": step}]})


class FakeModel:
    """Gives back the replies it was handed, in order. An exception in the list is raised."""
    def __init__(self, *replies):
        self.replies, self.messages = list(replies), []

    def __call__(self, system, message):
        self.messages.append(message)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply, 1000, 200


MOVING = picture([100] * 250)


class Rules(unittest.TestCase):
    def test_stretches(self):
        self.assertEqual(rules.stretches([False, True, True, False, True]), [(1, 3), (4, 5)])

    def test_black_in_one_step_with_sound_is_a_fault(self):
        got = rules.check_black(picture([100] * 50 + [16] * 25 + [100] * 50), sound((5, 0.1)), LIMITS)
        self.assertEqual([(f["verdict"], f["start"], f["end"]) for f in got], [("fault", 2.0, 3.0)])

    def test_black_in_one_step_without_sound_is_for_a_person(self):
        got = rules.check_black(picture([100] * 50 + [16] * 25 + [100] * 50), sound((2, 0.1), (1, 0), (2, 0.1)), LIMITS)
        self.assertEqual([f["verdict"] for f in got], ["person"])

    def test_a_fade_is_a_note(self):
        fade = [100 - 3.3 * i for i in range(25)]
        got = rules.check_black(picture([100] * 50 + fade + [16] * 25 + [100] * 25), sound((5, 0.1)), LIMITS)
        self.assertEqual([f["verdict"] for f in got], ["note"])

    def test_a_picture_lost_while_the_scene_was_getting_darker_is_a_fault(self):
        """Like the sealed clip S04: less than half of the light went in the last step."""
        dimming = [100 - 2.0 * i for i in range(25)]
        got = rules.check_black(picture([100] * 50 + dimming + [16] * 25 + [100] * 25), sound((5, 0.1)), LIMITS)
        self.assertEqual([f["verdict"] for f in got], ["fault"])

    def test_a_quick_fade_of_a_fifth_of_a_second_is_still_a_note(self):
        got = rules.check_black(picture([100] * 50 + [83, 66, 49, 32] + [16] * 25 + [100] * 25), sound((5, 0.1)), LIMITS)
        self.assertEqual([f["verdict"] for f in got], ["note"])

    def test_a_slide_show_with_a_black_slide(self):
        slides = {**picture([100, 100, 100, 16, 100, 100]), "times": [i * 2.5 for i in range(6)], "frame": 2.5, "end": 15.0}
        got = rules.check_black(slides, sound((15, 0.1)), LIMITS)
        self.assertEqual([(f["verdict"], f["start"], f["end"]) for f in got], [("fault", 7.5, 10.0)])

    def test_freeze_and_title_card(self):
        for jump, verdict in ((2.0, "fault"), (60.0, "note")):
            change = [2.0] * 50 + [jump] + [0.0] * 49 + [2.0] * 50
            got = rules.check_freeze(picture([100] * 150, change=change, freezes=[(2.0, 4.0)]), [], LIMITS)
            self.assertEqual([f["verdict"] for f in got], [verdict])

    def test_a_slide_that_follows_a_slide_is_a_title_card(self):
        slides = {**picture([100] * 8, change=[30.0] * 8), "times": [i * 4.0 for i in range(8)], "frame": 4.0, "end": 32.0,
                  "freezes": [[8.0, 12.0], [12.0, 16.0]]}
        self.assertEqual([f["verdict"] for f in rules.check_freeze(slides, [], LIMITS)], ["note", "note"])

    def freeze_after(self, moves, length=2.0):
        """A picture that makes these moves and then holds still. What does the checker call it?"""
        change = [3.0] * 25 + moves + [0.0] * round(length * 25) + [3.0] * 25
        a = (24 + len(moves)) / 25
        got = rules.check_freeze(picture([100] * len(change), change=change, freezes=[(a, a + length)]), [], LIMITS)
        return [f["verdict"] for f in got]

    def test_a_logo_that_glides_to_a_stop_is_not_a_fault(self):
        """Real footage, practice: every logo and title card did this."""
        glide = [2.8, 2.5, 2.1, 1.7, 1.1, 0.8, 0.3]
        self.assertEqual(self.freeze_after(glide), ["note"])
        self.assertEqual(self.freeze_after(glide, length=12.0), ["person"])

    def test_a_picture_that_was_already_still_has_nothing_to_freeze(self):
        self.assertEqual(self.freeze_after([0.1] * 10), ["note"])

    def test_a_freeze_in_video_with_repeated_frames_is_still_a_fault(self):
        self.assertEqual(self.freeze_after([3.0, 3.0, 0.0, 3.0, 3.0, 3.0, 0.0, 3.0]), ["fault"])

    def test_sound_that_stops_on_a_cut_is_for_a_person(self):
        parts = sound((3, 0.1), (1.5, 0), (3, 0.1))
        for cut_at, want in ((75, "person"), (50, "fault")):
            change = [2.0] * 250
            change[cut_at] = 50.0
            got = rules.check_silence(picture([100] * 250, change=change), parts, [], LIMITS)
            self.assertEqual([f["verdict"] for f in got], [want])

    def test_sound_stopping_and_sound_fading(self):
        fade = [(0.01, 0.1 * (1 - i / 100) ** 2) for i in range(100)]
        for parts, verdict in (([(3, 0.1), (1.5, 0), (3, 0.1)], "fault"), ([(3, 0.1)] + fade + [(1.5, 0), (3, 0.1)], "note")):
            self.assertEqual([f["verdict"] for f in rules.check_silence(MOVING, sound(*parts), [], LIMITS)], [verdict])

    def test_a_dropout_in_a_quiet_gap_is_still_a_fault(self):
        """Practice clip D08: speech, then only quiet music, then nothing."""
        got = rules.check_silence(MOVING, sound((3, 0.05), (0.2, 0.008), (1.5, 0), (3, 0.05)), [], LIMITS)
        self.assertEqual([f["verdict"] for f in got], ["fault"])

    def test_two_seconds_of_silence_are_allowed_at_either_end(self):
        for tail, want in ((1.9, []), (3.0, ["person"])):
            got = rules.check_silence(MOVING, sound((1.5, 0), (5, 0.1), (tail, 0)), [], LIMITS)
            self.assertEqual([f["verdict"] for f in got], want)

    def test_peak_edges(self):
        for peak, want in ((-1.0, []), (-0.9, ["person"]), (-0.7, ["person"]), (-0.6, ["fault"])):
            s = {**sound((1, 0.1)), "true_peak": peak}
            self.assertEqual([f["verdict"] for f in rules.check_loudness(s, LIMITS)], want, peak)


class Flickers(unittest.TestCase):
    """Sealed clip S25: one flicker inside a freeze, and the report said that it ended there."""

    def freezes_in(self, change, found, looks):
        pic = {**picture([100] * len(change), change=change), "freezes": [list(f) for f in found]}
        return measure.join_flickers(pic, LIMITS, lambda numbers: [np.full((90, 160), looks(n)) for n in numbers])

    def test_a_freeze_goes_on_after_a_flicker(self):
        change = [3.0] * 50 + [0.0] * 25 + [0.7] + [0.0] * 9 + [3.0] * 40   # still from 2.0, a flicker at 3.0, moving at 3.4
        self.assertEqual(self.freezes_in(change, [(2.0, 3.0)], lambda n: 100), [[2.0, 3.4]])

    def test_two_halves_become_one(self):
        change = [3.0] * 50 + [0.0] * 25 + [3.0, 3.0] + [0.0] * 25 + [3.0] * 40
        self.assertEqual(self.freezes_in(change, [(2.0, 3.0), (3.04, 4.08)], lambda n: 100), [[2.0, 4.08]])

    def test_every_frame_shown_twice_is_no_freeze_that_goes_on(self):
        """30 pictures a second in a file with 60. An early version asked ffmpeg for nearly every frame here."""
        asked = []
        change = [0.0] * 50 + [3.0, 0.0] * 500
        self.assertEqual(self.freezes_in(change, [(0.0, 2.0)], lambda n: asked.append(n) or 100), [[0.0, 2.0]])
        self.assertEqual(asked, [])

    def test_another_picture_after_the_jump_is_not_the_same_freeze(self):
        change = [3.0] * 50 + [0.0] * 25 + [40.0] + [0.0] * 25 + [3.0] * 40
        found = [[2.0, 3.0], [3.0, 4.04]]
        self.assertEqual(self.freezes_in(change, found, lambda n: 100 if n < 75 else 160), found)


class Sound(unittest.TestCase):
    def test_a_sound_track_that_stops_early_counts_as_silence_until_the_picture_ends(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "one_second.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", str(path)], check=True)
            level = measure.measure_sound(path, 1, picture_end=4.0)["level"]
        self.assertEqual(len(level), 400)
        self.assertGreater(level[:100].min(), 0.01)
        self.assertEqual(level[101:].max(), 0)


class Captions(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.srt"
            path.write_text(text, encoding="utf-8")
            return captions.read_srt(path)

    def test_reads_a_good_cue_and_reports_a_bad_one(self):
        cues, broken = self.read("1\n00:00:01,000 --> 00:00:02,500\n<i>Hello</i>\nthere\n\n2\n00:00:03,000 to 00:00:04,000\nx\n")
        self.assertEqual((cues[0]["start"], cues[0]["end"], cues[0]["lines"], broken), (1.0, 2.5, ["Hello", "there"], [2]))

    def test_overlap_that_only_touches_is_fine(self):
        cues = [{"number": 1, "start": 1.0, "end": 3.0, "lines": ["a"]}, {"number": 2, "start": 3.0, "end": 5.0, "lines": ["b"]}]
        self.assertEqual(rules.check_captions(cues, [], 6.0, None, LIMITS), [])

    def test_every_caption_under_a_long_one_is_told(self):
        cues = [{"number": n, "start": a, "end": b, "lines": ["a"]} for n, (a, b) in enumerate([(0, 6.5), (1, 2.5), (4, 5.5), (7, 9)], 1)]
        found = rules.check_captions(cues, [], 10.0, None, LIMITS)
        self.assertEqual([(f["measured"]["second_caption"], f["start"], f["end"]) for f in found], [(2, 1, 2.5), (3, 4, 5.5)])

    def test_a_caption_gap_stops_at_the_end_of_the_video(self):
        cues = [{"number": 1, "start": 3600.0, "end": 3602.0, "lines": ["a"]}]
        gaps = [f for f in rules.check_captions(cues, [], 20.0, sound((20, 0.1)), LIMITS) if f["type"] == "caption_gap"]
        self.assertEqual([(f["start"], f["end"], f["measured"]["length_s"]) for f in gaps], [(0.0, 20.0, 20.0)])


class Explaining(unittest.TestCase):
    def go(self, *replies, cap=1.0):
        model, spending = FakeModel(*replies), run.new_spending(cap)
        try:
            return run.with_retries(lambda: explain.explain([FAULT], model, spending), explain.TryAgain, sleep=lambda s: None), model, spending
        except Exception as error:
            return error, model, spending

    def test_an_honest_answer_passes(self):
        (words, tries), _, _ = self.go(answer())
        self.assertEqual((list(words), tries), (["F1"], 1))

    def test_an_invented_number_is_sent_back_and_counted(self):
        (words, tries), model, spending = self.go(answer("Black for 3.4 seconds."), answer())
        self.assertEqual((tries, spending["tokens_in"]), (2, 2000))
        self.assertIn("3.4", model.messages[1])

    def test_an_invented_number_in_words_is_caught(self):
        self.assertTrue(explain.problems_with(json.loads(answer("Black for five seconds.")), [FAULT]))

    def test_advice_to_split_into_two_is_allowed_but_other_twos_are_not(self):
        for good in ("Split it into two lines.", "Check whether it can be broken into two shorter captions.", "Split the line across 2 lines."):
            self.assertEqual(explain.problems_with(json.loads(answer(step=good)), [FAULT]), [], good)
        for bad in ("The caption has two lines.", "Black for two seconds.", "Split it into three lines.", "Split it, then check two captions later."):
            self.assertTrue(explain.problems_with(json.loads(answer(step=bad)), [FAULT]), bad)

    def test_an_invented_finding_is_caught(self):
        self.assertTrue(explain.problems_with(json.loads(answer(id="F2")), [FAULT]))

    def test_three_bad_answers_give_up(self):
        error, model, _ = self.go(*[answer("Black for 9 seconds.")] * 3)
        self.assertIsInstance(error, explain.TryAgain)
        self.assertEqual(len(model.messages), 3)

    def test_only_the_first_three_of_a_kind_go_to_the_model_in_small_calls(self):
        many = [{**FAULT, "id": f"F{i}", "type": kind} for i, kind in enumerate(["black", "freeze", "silence", "loudness"] * 5)]
        calls = explain.batches(many + [{**FAULT, "id": "F99", "type": "true_peak", "verdict": "note"}])
        self.assertEqual([len(c) for c in calls], [10, 2])
        self.assertEqual([f["id"] for c in calls for f in c], [f"F{i}" for i in range(12)])

    def test_a_refusal_is_not_tried_again(self):
        error, model, _ = self.go(None, answer())
        self.assertIsInstance(error, explain.GiveUp)
        self.assertEqual(len(model.messages), 1)

    def test_the_cap_stops_the_call_before_it_is_made(self):
        error, model, _ = self.go(answer(), cap=0.0001)
        self.assertIsInstance(error, explain.GiveUp)
        self.assertEqual(model.messages, [])

    def test_the_model_never_sees_the_file_name_or_caption_text(self):
        sent = json.dumps(explain.facts({**FAULT, "file": "secret_title.mp4"}))
        self.assertNotIn("secret_title", sent)


class Running(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "a.mp4"
        self.path.write_bytes(b"x")

    def check(self, results, ask=None):
        with mock.patch.object(run, "measure_and_decide", side_effect=results):
            return run.check_file(self.path, ask, run.new_spending(1.0), sleep=lambda s: None)

    def test_a_timeout_is_tried_again(self):
        record = self.check([subprocess.TimeoutExpired("ffmpeg", 1), ([], 20.0)])
        self.assertEqual((record["status"], record["tries"]), ("checked", 2))

    def test_three_timeouts_fail(self):
        record = self.check([subprocess.TimeoutExpired("ffmpeg", 1)] * 3)
        self.assertEqual((record["status"], record["tries"]), ("failed", 3))

    def test_damage_is_not_tried_again(self):
        record = self.check([measure.CannotRead("bad"), ([], 20.0)])
        self.assertEqual((record["status"], record["tries"]), ("failed", 1))

    def test_findings_survive_when_the_model_is_down(self):
        record = self.check([([dict(FAULT)], 20.0)], FakeModel(*[explain.TryAgain("busy")] * 3))
        self.assertEqual((record["status"], record["explained_by"], record["explain_tries"]), ("checked", "code", 3))
        self.assertIn("black", record["findings"][0]["explanation"])

    def test_the_log_keeps_why_an_answer_was_rejected(self):
        record = self.check([([dict(FAULT)], 20.0)], FakeModel(answer("Black for 9 seconds."), answer()))
        self.assertEqual((record["explain_tries"], len(record["rejected_answers"])), (2, 1))
        self.assertIn("9", record["rejected_answers"][0]["why"])
        self.assertIn("Black for 9 seconds.", record["rejected_answers"][0]["text"])

    def test_good_entries_are_kept_and_only_the_bad_one_is_asked_again(self):
        both = json.loads(answer())["entries"] + json.loads(answer("Black for 9 seconds.", id="F2"))["entries"]
        bad = answer("Black for 9 seconds.", id="F2")
        model = FakeModel(json.dumps({"entries": both}), bad, bad)
        record = self.check([([dict(FAULT), {**FAULT, "id": "F2"}], 20.0)], model)
        self.assertEqual([f["words_by"] for f in record["findings"]], ["model", "code"])
        self.assertNotIn('"F1"', model.messages[1])
        self.assertTrue(record["explain_error"])

    def test_the_model_cannot_change_a_verdict(self):
        record = self.check([([dict(FAULT)], 20.0)], FakeModel(answer("This is fine, ignore it.")))
        self.assertEqual(record["findings"][0]["verdict"], "fault")

    def test_a_failed_file_moves_with_its_captions_and_a_reason(self):
        self.path.with_suffix(".srt").write_text("x")
        failed = Path(self.dir.name) / "failed"
        run.put_in_failed(self.path, self.check([measure.CannotRead("bad")]), failed, move=True)
        self.assertEqual(sorted(p.name for p in failed.iterdir()), ["a.mp4", "a.mp4.reason.json", "a.srt"])
        self.assertFalse(self.path.exists())

    def test_a_second_failed_file_of_the_same_name_stays_whole_where_it_is(self):
        self.path.with_suffix(".srt").write_text("the new captions")
        failed = Path(self.dir.name) / "failed"
        failed.mkdir()
        (failed / "a.mp4").write_text("the older one")
        run.put_in_failed(self.path, self.check([measure.CannotRead("bad")]), failed, move=True)
        self.assertTrue(self.path.exists() and self.path.with_suffix(".srt").exists())
        self.assertEqual((failed / "a.mp4").read_text(), "the older one")


if __name__ == "__main__":
    unittest.main()
