"""The test clips and their answer key, in one place.

Written before the checker. Each recipe says how a clip is made and what the
checker should find in it. An expected finding is (type, verdict, start, end);
start and end are None for findings about the whole file.

kind:
  clean   nothing wrong, nothing tricky
  fault   has one or more known faults
  hard    looks like a fault but is not one: anything flagged is a false alarm
  person  only a person can decide: "person" is the right verdict
  broken  the file cannot be read: it belongs in the failed folder

Edits are applied in order to the finished frames and sound:
  black a b            picture cut to black
  fade a b c d         fade down from a to b, black until c, fade up until d
  freeze a b           the frame at a is held until b
  card a b             a title card, cut in and cut out
  dissolve_card a b    the same card, dissolved in over 1 second
  fade_card a b        black, the card fades up, holds, fades down
  freeze_end a b       a deliberate freeze frame (same pixels as a freeze)
  logo_black a b       black, but a station logo stays on
  credits a b          small white text rolling on black
  white a b            a white flash
  mute a b             both channels to zero
  mute_left a b / mute_right a b
  sound_fade a b c d   sound fades down a to b, silent to c, fades up to d
  sound_fade_cut a b c fades down a to b, silent to c, returns at once
  quiet a b db         sound turned down by db
  peak t dbfs          a 20 ms tone burst whose peak is exactly this level
"""

F, P = "fault", "person"


def r(id, kind, story, picture="testsrc2", sound="speech", edits=(), expect=(), **more):
    return dict(id=id, kind=kind, story=story, picture=picture, sound=sound,
                edits=list(edits), expect=list(expect), **more)


DEV = [
    # clean
    r("D01", "clean", "Speech over a moving test pattern"),
    r("D02", "clean", "Speech and music at 23.976 frames a second", "mandelbrot", "speech+music", fps="24000/1001"),
    r("D03", "clean", "Mono sound over a very slow moving picture", "gradients", mono=True),
    # faults
    r("D04", "fault", "Picture lost for 1.2 seconds, sound carries on", edits=[("black", 6.0, 7.2)], expect=[("black", F, 6.0, 7.2)]),
    r("D05", "fault", "Two black frames", "mandelbrot", edits=[("black", 9.0, 9.08)], expect=[("black", F, 9.0, 9.08)]),
    r("D06", "fault", "Picture freezes for 3 seconds", edits=[("freeze", 7.0, 10.0)], expect=[("freeze", F, 7.0, 10.0)]),
    r("D07", "fault", "Short freeze, 0.8 seconds", "mandelbrot", edits=[("freeze", 11.0, 11.8)], expect=[("freeze", F, 11.0, 11.8)]),
    r("D08", "fault", "Sound drops out for 1.5 seconds under music", sound="speech+music", edits=[("mute", 8.0, 9.5)], expect=[("silence", F, 8.0, 9.5)]),
    r("D09", "fault", "Right channel dead for the whole file", sound="speech+music", edits=[("mute_right", 0, 20)], expect=[("channel_silent", F, 0, 20)]),
    r("D10", "fault", "Far too loud", sound="music", lufs=-16.0, expect=[("loudness", F, None, None)], captions="music"),
    r("D11", "fault", "Far too quiet", lufs=-30.0, expect=[("loudness", F, None, None)]),
    r("D12", "fault", "One peak close to full scale", edits=[("peak", 5.0, -0.1)], expect=[("true_peak", F, None, None)], pcm=True),
    r("D13", "fault", "No sound track in the file", sound=None, expect=[("no_audio", F, None, None)]),
    r("D14", "fault", "Caption file missing", captions=None, expect=[("captions_missing", F, None, None)]),
    r("D15", "fault", "Two captions on screen at once", captions="overlap", expect=[("caption_overlap", F, None, None)]),
    r("D16", "fault", "Last caption runs 2 seconds past the end", captions="past_end", expect=[("caption_past_end", F, None, None)]),
    r("D17", "fault", "A caption too fast to read", captions="fast", expect=[("caption_speed", F, None, None)]),
    r("D18", "fault", "A caption ends before it starts", captions="backwards", expect=[("caption_format", F, None, None)]),
    r("D19", "fault", "A caption line far too long", captions="wide", expect=[("caption_layout", F, None, None)]),
    r("D20", "fault", "A caption on screen for 0.3 seconds", captions="blink", expect=[("caption_duration", F, None, None)]),
    r("D21", "fault", "Black picture early, sound dropout later", "mandelbrot", "speech+music",
      [("black", 4.0, 5.0), ("mute", 13.0, 14.2)], [("black", F, 4.0, 5.0), ("silence", F, 13.0, 14.2)]),
    # hard: not faults
    r("D22", "hard", "Deliberate fade to black and back up", edits=[("fade", 8.0, 9.0, 10.0, 11.0)]),
    r("D23", "hard", "Title card held for 5 seconds", sound="speech+music", edits=[("card", 6.0, 11.0)]),
    r("D24", "hard", "Night scene, dark but moving", "night"),
    r("D25", "hard", "Three second pause in speech with quiet room sound", pause=(8.0, 11.5)),
    r("D26", "hard", "Loudness off target but inside tolerance", lufs=-22.1, pcm=True),
    r("D27", "hard", "One second of black at the start and the end", edits=[("black", 0.0, 1.0), ("black", 19.0, 20.0)]),
    r("D28", "hard", "Locked off shot: nothing moves but fine grain", "grain"),
    r("D29", "hard", "Title card dissolved in (expected to go wrong)", "mandelbrot", "speech+music", [("dissolve_card", 7.0, 13.0)]),
    r("D30", "hard", "Music fades to silence for 2 seconds and returns", sound="music", edits=[("sound_fade", 7.0, 8.5, 10.5, 12.0)], captions="music"),
    r("D31", "hard", "Deliberate freeze frame (expected to go wrong)", edits=[("freeze_end", 14.0, 17.0)], sound="speech+music"),
    # a person decides
    r("D32", "person", "Hard cut to 3 seconds of black and silence", edits=[("black", 9.0, 12.0), ("mute", 9.0, 12.0)], expect=[("black", P, 9.0, 12.0)]),
    r("D33", "person", "Peak inside the meter's own error", edits=[("peak", 5.0, -0.85)], expect=[("true_peak", P, None, None)], pcm=True),
    r("D34", "person", "Left channel gone for 4 seconds", sound="speech+music", edits=[("mute_left", 6.0, 10.0)], expect=[("channel_silent", P, 6.0, 10.0)]),
    r("D35", "person", "A still held for 12 seconds", sound="speech+music", edits=[("card", 5.0, 17.0)], expect=[("freeze", P, 5.0, 17.0)]),
    r("D36", "person", "Captions stop halfway, sound carries on", captions="stop_half", sound="speech+music", expect=[("caption_gap", P, None, None)]),
    # broken
    r("D37", "broken", "File cut off before its index was written", damage="truncate"),
    r("D38", "broken", "A text file named .mp4", damage="not_video"),
]

SEALED = [
    # clean
    r("S01", "clean", "Speech at 29.97 frames a second", "mandelbrot", fps="30000/1001"),
    r("S02", "clean", "Speech over drifting clouds, mono", "perlin", mono=True),
    r("S03", "clean", "A cut every 1.5 seconds", "cuts", "speech+music"),
    # faults
    r("S04", "fault", "Picture lost for 0.6 seconds", "perlin", edits=[("black", 12.0, 12.6)], expect=[("black", F, 12.0, 12.6)]),
    r("S05", "fault", "One black frame", "perlin", "speech+music", [("black", 7.0, 7.04)], [("black", F, 7.0, 7.04)]),
    r("S06", "fault", "Picture cuts to black, then fades back up", "mandelbrot", "speech+music", [("fade", 5.0, 5.0, 6.5, 7.5)], [("black", F, 5.0, 6.5)]),
    r("S07", "fault", "Picture lost but the station logo stays on (expected to go wrong)", "perlin", edits=[("logo_black", 8.0, 10.0)], expect=[("black", F, 8.0, 10.0)]),
    r("S08", "fault", "Freeze in a very slow moving picture", "gradients", edits=[("freeze", 9.0, 11.0)], expect=[("freeze", F, 9.0, 11.0)]),
    r("S09", "fault", "Short freeze, 0.6 seconds", "perlin", "speech+music", [("freeze", 4.0, 4.6)], [("freeze", F, 4.0, 4.6)]),
    r("S10", "fault", "Freezes and never recovers", "mandelbrot", edits=[("freeze", 16.0, 20.0)], expect=[("freeze", F, 16.0, 20.0)]),
    r("S11", "fault", "Sound drops out during a pause in speech", edits=[("mute", 9.0, 10.4)], pause=(8.5, 11.5), expect=[("silence", F, 9.0, 10.4)]),
    r("S12", "fault", "Sound drops out for 3 seconds in music", "perlin", "music", [("mute", 11.0, 14.0)], [("silence", F, 11.0, 14.0)], captions="music"),
    r("S13", "fault", "Left channel dead for the whole file", "mandelbrot", "speech+music", [("mute_left", 0, 20)], [("channel_silent", F, 0, 20)]),
    r("S14", "fault", "A little too loud", "perlin", lufs=-20.5, pcm=True, expect=[("loudness", F, None, None)]),
    r("S15", "fault", "A little too quiet", "mandelbrot", "speech+music", lufs=-25.5, expect=[("loudness", F, None, None)]),
    r("S16", "fault", "Peak just over the limit", "perlin", edits=[("peak", 13.0, -0.4)], expect=[("true_peak", F, None, None)], pcm=True),
    r("S17", "fault", "Sound track present but empty", edits=[("mute", 0, 20)], expect=[("silence", F, 0, 20)]),
    r("S18", "fault", "Caption file missing", "perlin", "speech+music", captions=None, expect=[("captions_missing", F, None, None)]),
    r("S19", "fault", "Captions overlap by 0.2 seconds", "mandelbrot", captions="overlap_small", expect=[("caption_overlap", F, None, None)]),
    r("S20", "fault", "Last caption ends 1 second after the video", "perlin", captions="past_end_1s", expect=[("caption_past_end", F, None, None)]),
    r("S21", "fault", "A caption a little too fast to read", captions="fast_24", expect=[("caption_speed", F, None, None)]),
    r("S22", "fault", "A caption time that cannot be read", "mandelbrot", captions="bad_time", expect=[("caption_format", F, None, None)]),
    r("S23", "fault", "A caption with three lines", captions="three_lines", expect=[("caption_layout", F, None, None)]),
    r("S24", "fault", "A caption on screen for 9 seconds", "perlin", captions="linger", expect=[("caption_duration", F, None, None)]),
    r("S25", "fault", "Picture freezes and sound drops together", "mandelbrot", "speech+music",
      [("freeze", 8.0, 10.5), ("mute", 8.0, 10.5)], [("freeze", F, 8.0, 10.5), ("silence", F, 8.0, 10.5)]),
    r("S26", "fault", "Three faults: black, too quiet, caption overlap", "perlin", lufs=-28.0, captions="overlap",
      edits=[("black", 15.0, 16.0)], expect=[("black", F, 15.0, 16.0), ("loudness", F, None, None), ("caption_overlap", F, None, None)]),
    # hard: not faults
    r("S27", "hard", "Slow fade to black, 2.5 seconds each way", "mandelbrot", "speech+music", [("fade", 6.0, 8.5, 9.5, 12.0)]),
    r("S28", "hard", "Quick dip to black between scenes", "perlin", edits=[("fade", 10.0, 10.2, 10.28, 10.48)]),
    r("S29", "hard", "Title card fades up from black and down again", sound="speech+music", edits=[("fade_card", 6.0, 13.0)]),
    r("S30", "hard", "Very dark scene, darker than the practice one", "darker_night"),
    r("S31", "hard", "White camera flash", "mandelbrot", edits=[("white", 7.0, 7.08)]),
    r("S32", "hard", "Small credits rolling on black", "perlin", "speech+music", [("credits", 13.0, 19.0)]),
    r("S33", "hard", "Loudness low but inside tolerance", "mandelbrot", lufs=-23.9, pcm=True),
    r("S34", "hard", "Music turned right down for 4 seconds", sound="music", edits=[("quiet", 8.0, 12.0, -30)], captions="music"),
    r("S35", "hard", "Very slow zoom into a still picture", "slow_zoom"),
    r("S36", "hard", "Sound fades to silence, then returns at once", "perlin", "music", [("sound_fade_cut", 6.0, 7.5, 9.5)], captions="music"),
    r("S37", "hard", "Title card dissolved in (expected to go wrong)", "perlin", "speech+music", [("dissolve_card", 5.0, 12.0)]),
    r("S38", "hard", "Deliberate freeze frame to end on (expected to go wrong)", "mandelbrot", "speech+music", [("freeze_end", 17.0, 20.0)]),
    # a person decides
    r("S39", "person", "Hard cut to 2 seconds of black and silence", "perlin", "speech+music", [("black", 6.0, 8.0), ("mute", 6.0, 8.0)], [("black", P, 6.0, 8.0)]),
    r("S40", "person", "Peak inside the meter's own error", "mandelbrot", edits=[("peak", 9.0, -0.9)], expect=[("true_peak", P, None, None)], pcm=True),
    r("S41", "person", "Captions stop two thirds of the way in", "perlin", "speech+music", captions="stop_early", expect=[("caption_gap", P, None, None)]),
    r("S42", "person", "One still picture for the whole file, with speech", "still", expect=[("freeze", P, 0, 20)]),
    # broken
    r("S43", "broken", "Bytes damaged in the middle of the file", "perlin", damage="corrupt_middle"),
    r("S44", "broken", "An empty file", damage="empty"),
]

SETS = {"dev": DEV, "sealed": SEALED}
LENGTH = 20.0

