"""Step 1: measure. Nothing in this file decides whether anything is wrong."""
import json
import re
import subprocess

import numpy as np

STEP = 0.01     # sound is measured in steps of 10 milliseconds
RATE = 48000    # samples of sound per second
NOTHING = -120  # what we write, in dB, for a step with no sound at all


class CannotRead(Exception):
    """The file itself is bad. Trying again will not help."""


def run(args, timeout):
    """Run a program. Give back what it printed, and its error text."""
    done = subprocess.run(args, capture_output=True, timeout=timeout)
    return done.returncode, done.stdout, done.stderr.decode(errors="replace").strip()


def probe(path, timeout=30):
    """Ask ffprobe what is in the file."""
    code, out, err = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], timeout)
    if code != 0:
        raise CannotRead("ffprobe cannot open the file")
    streams = json.loads(out)["streams"]
    video = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    if not video:
        raise CannotRead("there is no picture in the file")
    return {"has_audio": bool(audio), "channels": audio[0]["channels"] if audio else 0}


def measure_picture(path, limits, timeout=600):
    """One row of numbers per frame, plus the stretches ffmpeg calls frozen."""
    filters = (
        "format=yuv420p,"
        f"freezedetect=n={limits['freeze_tolerance']}:d={limits['freeze_min_s']},"
        "signalstats,metadata=mode=print:file=-"
    )
    code, out, err = run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-vf", filters, "-f", "null", "-"], timeout)
    if code != 0 or err:
        raise CannotRead("ffmpeg found damage while reading the picture")

    times, average, brightest, change = [], [], [], []
    freezes = []
    for line in out.decode().splitlines():
        if line.startswith("frame:"):
            times.append(float(line.split("pts_time:")[1]))
            continue
        name, value = line.split("=")
        if name == "lavfi.signalstats.YAVG":
            average.append(float(value))
        elif name == "lavfi.signalstats.YMAX":
            brightest.append(float(value))
        elif name == "lavfi.signalstats.YDIF":
            change.append(float(value))
        elif name == "lavfi.freezedetect.freeze_start":
            freezes.append([float(value), None])
        elif name == "lavfi.freezedetect.freeze_end":
            freezes[-1][1] = float(value)
    if len(times) < 2:
        raise CannotRead("the file has fewer than two frames of picture")

    frame = (times[-1] - times[0]) / (len(times) - 1)
    end = times[-1] + frame
    for f in freezes:
        if f[1] is None:  # still frozen when the file ended
            f[1] = end
    pic = {"times": times, "average": average, "brightest": brightest, "change": change,
           "freezes": freezes, "frame": frame, "end": end}
    pic["freezes"] = join_flickers(pic, limits, lambda numbers: small_pictures(path, numbers, timeout))
    return pic


def join_flickers(pic, limits, look):
    """For ffmpeg one flicker ends a freeze. When the picture holds still again right after it, and is the very same
    picture as before, the freeze never ended.

    look gives small pictures for a list of frame numbers."""
    times, freezes = np.array(pic["times"] + [pic["end"]]), pic["freezes"]
    frame_at = lambda time: int(np.argmin(np.abs(times - time)))
    ends = [frame_at(end) for _, end in freezes]
    going_on = {n: still_again(pic, end, limits) for n, end in enumerate(ends)}
    while going_on := {n: piece for n, piece in going_on.items() if piece}:
        firsts = {n: frame_at(freezes[n][0]) for n in going_on}
        wanted = sorted({frame for n, piece in going_on.items() for frame in (firsts[n], *piece)})
        seen = dict(zip(wanted, look(wanted)))
        # Always held against the first frame of the freeze, so a slow move can't creep along from piece to piece.
        same = {n: piece for n, piece in going_on.items()
                if max(np.abs(seen[frame] - seen[firsts[n]]).max() for frame in piece) <= limits["same_picture_levels"]}
        ends = [same[n][1] + 1 if n in same else end for n, end in enumerate(ends)]
        going_on = {n: still_again(pic, ends[n], limits) for n in same}     # there may be a second flicker
    joined = []
    for (start, end), last in zip(freezes, ends):
        if not joined or start >= joined[-1][1]:                            # else it is a part of the one before
            joined.append([start, max(end, float(times[last]))])
    return joined


def still_again(pic, frame, limits):
    """The picture jumped at this frame. Does it hold still again within a flicker's time? Gives the first and the last
    frame of that still piece. A piece of a few frames says nothing: many videos show every frame twice."""
    change, still = pic["change"], limits["freeze_tolerance"] * 255
    if frame >= len(change) or change[frame] <= still:
        return None
    for first in range(frame, min(frame + round(limits["flicker_max_s"] / pic["frame"]) + 1, len(change) - 1)):
        last = first
        while last + 1 < len(change) and change[last + 1] <= still:
            last += 1
        if (last + 1 - first) * pic["frame"] >= limits["still_piece_s"]:
            return first, last
    return None


def small_pictures(path, numbers, timeout):
    """These frames in color, 160 by 90 dots each. Every dot is the average of its part of the picture."""
    pictures = []
    for at in range(0, len(numbers), 500):      # Windows takes a command of 32,000 characters at most
        pick = "+".join(f"eq(n\\,{n})" for n in numbers[at:at + 500])
        code, out, err = run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-vf",
                              f"select={pick},scale=160:90:flags=area,format=rgb24", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], timeout)
        if code != 0 or err:
            raise CannotRead("ffmpeg found damage while looking at single pictures")
        pictures.append(np.frombuffer(out, np.uint8).reshape(-1, 90, 160, 3).astype(int))
    return np.concatenate(pictures)


def measure_sound(path, channels, picture_end, timeout=600):
    """The level of each channel in each 10 ms step, and the whole file's loudness and peak.

    The steps run from the start of the file to the end of the picture. Where the sound track starts late or stops
    early, nobody hears anything, so those steps count as silence.
    """
    code, out, err = run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0",
                          "-ar", str(RATE), "-f", "f32le", "-"], timeout)
    if code != 0 or err:
        raise CannotRead("ffmpeg found damage while reading the sound")
    samples = np.frombuffer(out, np.float32).reshape(-1, channels)
    size = int(RATE * STEP)
    steps = len(samples) // size
    blocks = samples[: steps * size].reshape(steps, size, channels)
    level = np.sqrt((blocks.astype(float) ** 2).mean(axis=1))  # one row per step, one column per channel
    missing = max(0, int(picture_end / STEP) - steps)
    level = np.vstack([level, np.zeros((missing, channels))])

    code, out, err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
                          "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], timeout)
    summary = err[err.rfind("Summary:"):]
    loudness = float(re.search(r"I:\s+(-?[\d.]+|-?inf) LUFS", summary).group(1))
    peak = float(re.search(r"Peak:\s+(-?[\d.]+|-?inf) dBFS", summary).group(1))
    return {"level": level, "loudness": loudness, "true_peak": peak}


def to_db(level):
    """Turn a level between 0 and 1 into decibels."""
    return 20 * np.log10(np.maximum(level, 10 ** (NOTHING / 20)))
