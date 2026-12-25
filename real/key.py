"""The answer key for the untouched NASA videos: what a careful operator should be told.

Each entry is (type, verdict, start, end). An empty list means nobody needs to be interrupted.
Written from real/evidence.py and from looking at the frames, before the checker ran.

Loudness, peak and caption findings are not in this key. They depend on the standard a
video was made to, so real/score.py counts them on their own.
"""

KEY = {
    "practice": {
        "P01": [],
        "P02": [],  # the camera comes to rest at 39.2 and 72.5: a slow move ending, not a freeze
        "P03": [],
        # Shots edited in without sound. Sudden, so worth a look, but b-roll is often made this way.
        "P04": [("silence", "person", 26.95, 33.45), ("silence", "person", 52.62, 68.47)],
        # No sound track, and its own captions say "[silent]", so somebody meant it.
        "P05": [("no_audio", "person", None, None)],
        # A sound track that holds nothing for the whole file.
        # The title card, the two seconds of black after it, and the black at the end are all editing.
        "P06": [("silence", "fault", 0.0, 70.45)],
        "P07": [],  # animated titles and a logo that come to rest
        "P08": [],  # ends on a logo that holds for four seconds
        "P09": [],  # an interview with quick fades to black between its parts
        "P10": [],  # photographs and title cards held on purpose
        "P11": [],
        "P12": [],  # the music rings out under the closing logo
    },
    "sealed": {},
}
