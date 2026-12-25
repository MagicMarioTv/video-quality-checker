"""Put one known fault into a copy of a real video. The computer picks the video and the moment.

    python -m real.plant practice

The seed is fixed, so the draw cannot be repeated until it looks good. The only rules: the sound must
be on around the fault, the picture must be moving, and it must not be black there already.
The answers go to real/planted_<set>.json. Nothing here uses the checker's code.
"""
import json
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import av
import numpy as np

HERE = Path(__file__).resolve().parent
KINDS = ["black", "black", "black", "freeze", "freeze", "freeze", "silence", "silence", "silence",
         "channel_silent", "channel_silent", "caption_past_end"]
SEEDS = {"practice": 101, "sealed": 202}
LENGTHS = {"black": (0.1, 1.5), "freeze": (0.7, 3.0), "silence": (1.2, 3.0)}


def traces(path):
    """The slow part, kept in a file beside the video so a second run is quick."""
    kept = path.with_suffix(".npz")
    if not kept.exists():
        found = measure(path)
        if found is None:
            return None
        np.savez(kept, *found)
    with np.load(kept) as z:
        return (float(z["arr_0"]), *(z[f"arr_{i}"] for i in range(1, 5)))


def measure(path):
    """Per frame: light and movement. Per 50 ms: sound level."""
    with av.open(str(path)) as box:
        rate, t, light, moved, last = float(box.streams.video[0].average_rate), [], [], [], None
        for f in box.decode(video=0):
            y = f.to_ndarray(format="gray")[::4, ::4].astype(np.int16)
            t.append(float(f.time)); light.append(y.mean()); moved.append(0 if last is None else np.abs(y - last).mean()); last = y
    with av.open(str(path)) as box:
        if not box.streams.audio:
            return None
        re = av.AudioResampler(format="fltp", rate=48000)
        x = np.concatenate([a.to_ndarray() for f in box.decode(audio=0) for a in re.resample(f)], axis=1)
    n = x.shape[1] // 2400
    db = 20 * np.log10(np.sqrt((x[:, :n * 2400].reshape(len(x), n, 2400) ** 2).mean(axis=2)) + 1e-7)
    return rate, np.array(t), np.array(light), np.array(moved), db


def usable(tr, a, b):
    _, t, light, moved, db = tr
    near = (t >= a - 1) & (t <= b + 1)
    sound = db[:, int((a - 1) * 20): int((b + 1) * 20)]
    return a > 3 and b < t[-1] - 3 and light[near].min() > 15 and np.median(moved[near]) > 0.5 and np.median(sound, axis=1).min() > -45


def make(job):
    name, kind, src, dst, a, b, rate, side = job
    first, last = (None, None) if a is None else (round(a * rate), round(b * rate))
    video, audio = "null", "anull"
    if kind == "black":
        video = f"drawbox=c=black:t=fill:enable='between(n,{first},{last - 1})'"
    if kind == "silence":
        audio = f"volume=0:enable='between(t,{a},{b})'"
    if kind == "channel_silent":
        audio = "pan=stereo|c0=0*c0|c1=c1" if side == "left" else "pan=stereo|c0=c0|c1=0*c1"
    graph = f"[0:v]{video}[v];[0:a]{audio}[a]"
    if kind == "freeze":
        graph = f"[0:v]split[x][y];[x][y]freezeframes=first={first}:last={last - 1}:replace={first - 1}[v];[0:a]anull[a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-threads", "2", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", str(dst)], check=True)
    text = src.with_suffix(".srt").read_text(encoding="utf-8-sig", errors="replace")
    if kind == "caption_past_end":
        head, tail = text.rsplit("-->", 1)
        text = head + "--> " + f"00:{int(b // 60):02d}:{b % 60:06.3f}".replace(".", ",") + "\n" + tail.split("\n", 1)[1]
    dst.with_suffix(".srt").write_text(text, encoding="utf-8")


def main(which):
    folder, out = HERE / "media" / which, HERE / "media" / f"{which}_planted"
    out.mkdir(exist_ok=True)
    sources = sorted(folder.glob("*.mp4"))
    with ProcessPoolExecutor(8) as pool:
        tr = {p.stem: r for p, r in zip(sources, pool.map(traces, sources)) if r}
    rng, jobs, key, used = random.Random(SEEDS[which]), [], {}, []
    for i, kind in enumerate(KINDS, start=1):
        name = f"{which[0].upper()}F{i:02d}"
        for _ in range(5000):
            stem = rng.choice(sorted(tr)); rate, t, *_rest = tr[stem]
            end, side = float(t[-1]) + 1 / rate, rng.choice(["left", "right"])
            low, high = LENGTHS.get(kind, (1, 1))
            first = round(rng.uniform(3, end - 6) * rate); last = first + round(rng.uniform(low, high) * rate)
            a, b = first / rate, last / rate
            if used.count(stem) < 2 and (kind == "caption_past_end" or usable(tr[stem], a, b)):
                break
        else:
            sys.exit(f"no place found for {name}")
        used.append(stem)
        if kind == "channel_silent" and any(k["base"] == stem and k["side"] == side for k in key.values()):
            continue  # the draw repeated itself exactly: the same copy twice would count twice
        if kind == "channel_silent":
            a, b = None, None
        if kind == "caption_past_end":
            a, b = None, end + 2.5
        key[name] = {"base": stem, "expect": [kind, "fault", None if a is None else round(a, 3), None if a is None else round(b, 3)], "side": side if kind == "channel_silent" else None}
        jobs.append((name, kind, folder / f"{stem}.mp4", out / f"{name}.mp4", a, b, rate, side))
    (HERE / f"planted_{which}.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8", newline="\n")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(make, jobs))
    for n, k in key.items():
        print(n, k)


if __name__ == "__main__":
    main(sys.argv[1])
