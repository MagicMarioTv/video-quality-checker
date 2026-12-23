"""Check that each clip really holds what the answer key says, without the checker.

    python clips/verify_clips.py dev|sealed

Decodes with PyAV instead of the ffmpeg filters, and measures loudness with the
meter in make_clips.py. It prints only clips whose contents differ from the key.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import av
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clips.make_clips import MEDIA, loudness
from clips.recipes import LENGTH, SETS


def runs(flags, least):
    edge = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(flags, int), [0]])))
    return [(a, b) for a, b in zip(edge[::2], edge[1::2]) if b - a >= least]


def caption_faults(path):
    """The caption faults really in a .srt, worked out here with separate code."""
    if not path.exists():
        return {"captions_missing"}
    faults, last_end = set(), 0.0
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        _, line, *text = block.split("\n")
        if " --> " not in line:
            faults.add("caption_format")
            continue
        a, b = (sum(float(x) * k for x, k in zip(t.replace(",", ".").split(":"), (3600, 60, 1))) for t in line.split(" --> "))
        if b <= a:
            faults.add("caption_format")
            continue
        faults |= {name for name, wrong in (
            ("caption_overlap", a < last_end - 1e-6), ("caption_past_end", b > LENGTH),
            ("caption_duration", not 5 / 6 <= b - a <= 7), ("caption_speed", len("".join(text)) / (b - a) > 20),
            ("caption_layout", len(text) > 2 or max(map(len, text)) > 42), ("caption_gap", a - last_end > 8)) if wrong}
        last_end = max(last_end, b)
    return faults | ({"caption_gap"} if LENGTH - last_end > 8 else set())


def verify(job):
    set_name, rec = job
    bad = []
    if rec["kind"] == "broken":
        return rec["id"], bad
    path = next(p for p in (MEDIA / set_name).glob(rec["id"] + ".*") if p.suffix in (".mp4", ".mov"))
    top, still, last = [], [], None
    with av.open(str(path)) as box:
        fps = float(box.streams.video[0].average_rate)
        for frame in box.decode(video=0):
            plane = frame.planes[0]  # the brightness values exactly as stored, so black is 16
            y = np.frombuffer(plane, np.uint8).reshape(-1, plane.line_size)[::2, :frame.width:2].astype(np.int16)
            top.append(y.max())
            still.append(last is not None and np.abs(y - last).mean() < 0.25)
            last = y
    # Each stored full picture (one every 250 frames here) flickers slightly and can
    # split a freeze in two, so a freeze also counts if one flicker is bridged.
    bridged = [s or (0 < i < len(still) - 1 and still[i - 1] and still[i + 1]) for i, s in enumerate(still)]
    sound = None
    with av.open(str(path)) as box:
        if box.streams.audio:
            parts = [f.to_ndarray() for f in box.decode(audio=0)]
            if parts[0].dtype.kind == "f":  # .mp4: one row a channel
                sound = np.concatenate(parts, axis=1).T.astype(float)
            else:                           # .mov: whole numbers, channels taking turns
                sound = np.concatenate([p.reshape(-1, box.streams.audio[0].channels) for p in parts]) / 2**31
    if abs(len(top) / fps - LENGTH) > 0.05:
        bad.append(f"length {len(top) / fps:.2f}")
    near = lambda got, want: any(abs(a / got[1] - want[0]) < 0.06 and abs(b / got[1] - want[1]) < 0.06 for a, b in got[0])
    dark = np.array(top) <= 22
    for type_, verdict, a, b in rec["expect"]:
        if type_ == "black" and not any(e[0] == "logo_black" for e in rec["edits"]) and not near((runs(dark, 1), fps), (a, b)):
            bad.append(f"black not at {a} to {b}: {[(round(x / fps, 2), round(y / fps, 2)) for x, y in runs(dark, 1)]}")
        if type_ == "freeze" and not any(near(([(x - 1, y) for x, y in runs(f, 10)], fps), (a, b)) for f in (still, bridged)):
            bad.append(f"freeze not at {a} to {b}: {[(round((x - 1) / fps, 2), round(y / fps, 2)) for x, y in runs(still, 10)]}")
        if type_ == "silence" and not near((runs((np.abs(sound) < 1e-3).all(axis=1), 24000), 48000), (a, b)):
            bad.append(f"silence not at {a} to {b}")
        if type_ == "channel_silent" and not any(near((runs(np.abs(sound[:, c]) < 1e-3, 24000), 48000), (a, b)) for c in (0, 1)):
            bad.append(f"no silent channel at {a} to {b}")
    if sound is not None and not any(e[1] == 0 and e[0] == "mute" for e in rec["edits"]):
        level = loudness(sound)
        if abs(level - rec.get("lufs", -23.0)) > 0.3:
            bad.append(f"loudness {level:.2f}, wanted {rec.get('lufs', -23.0)}")
        peaks = [e[2] for e in rec["edits"] if e[0] == "peak"]
        top_peak = 20 * np.log10(np.abs(sound).max())
        if peaks and abs(top_peak - peaks[0]) > 0.1 or not peaks and top_peak > -1.5:
            bad.append(f"highest sample {top_peak:.2f} dBFS")
    wanted = {e[0] for e in rec["expect"] if e[0].startswith("caption")}
    really = caption_faults(path.with_suffix(".srt"))
    if really != wanted:
        bad.append(f"captions hold {sorted(really)}, the key says {sorted(wanted)}")
    return rec["id"], bad


if __name__ == "__main__":
    name = sys.argv[1]
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(verify, [(name, rec) for rec in SETS[name]]))
    for clip, bad in results:
        if bad:
            print(clip, "; ".join(bad))
    print(f"{sum(not b for _, b in results)} of {len(results)} clips match the key")
