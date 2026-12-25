"""Evidence for writing the real footage answer key. It shares no code with the checker.

    python -m real.evidence practice C:/some/folder

It reads frames with PyAV instead of ffmpeg's filters, prints stretches worth a look,
and saves a sheet with one picture every two seconds. A person or Claude then looks and writes the key.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent


def runs(flags, times, end, least):
    out, start = [], None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            a, b = times[start], times[i] if i < len(times) else end
            if b - a >= least:
                out.append((round(a, 2), round(b, 2)))
            start = None
    return out


def look(job):
    path, out = job
    lines, tiles = [f"== {path.stem}"], []
    with av.open(str(path)) as box:
        v = box.streams.video[0]
        lines.append(f"{v.width}x{v.height} {float(v.average_rate):.2f} fps, sound streams {len(box.streams.audio)}")
        times, mean, top, moved, last, next_tile = [], [], [], [], None, 0.0
        for frame in box.decode(v):
            y = frame.to_ndarray(format="gray").astype(np.int16)
            t = float(frame.time)
            times.append(t); mean.append(y.mean()); top.append(np.percentile(y, 99.9))
            moved.append(99.0 if last is None else float(np.abs(y - last).mean()))
            last = y
            if t >= next_tile:
                im = frame.to_image().resize((240, 135)); ImageDraw.Draw(im).text((4, 4), f"{t:.1f}", fill="yellow", stroke_width=2, stroke_fill="black")
                tiles.append(im); next_tile += 2.0
    end = times[-1] + (times[-1] - times[0]) / (len(times) - 1)
    lines.append(f"length {end:.2f}")
    lines.append(f"dark (mean under 12 of 255): {runs(np.array(mean) < 12, times, end, 0.03)}")
    lines.append(f"no light at all (99.9% of pixels under 12): {runs(np.array(top) < 12, times, end, 0.03)}")
    lines.append(f"hardly moving (0.25 or less) for 0.4 s: {runs(np.array(moved) <= 0.25, times, end, 0.4)}")
    with av.open(str(path)) as box:
        if box.streams.audio:
            re = av.AudioResampler(format="fltp", rate=48000)
            parts = [a.to_ndarray() for f in box.decode(box.streams.audio[0]) for a in re.resample(f)]
            x = np.concatenate(parts, axis=1); n = x.shape[1] // 2400
            db = 20 * np.log10(np.sqrt((x[:, :n * 2400].reshape(len(x), n, 2400) ** 2).mean(axis=2)) + 1e-7)
            t = [i * 0.05 for i in range(n)]
            lines.append(f"sound length {x.shape[1] / 48000:.2f}, channels {len(x)}, middle level per channel {[round(float(np.median(c)), 1) for c in db]}")
            lines.append(f"quiet under -60 dB on every channel for 0.5 s: {runs(db.max(axis=0) < -60, t, n * .05, 0.5)}")
            for c in range(len(x)):
                lines.append(f"  channel {c} under -60 dB: {runs(db[c] < -60, t, n * .05, 1.0)}")
    rows = (len(tiles) + 7) // 8
    sheet = Image.new("RGB", (8 * 240, rows * 135))
    for i, im in enumerate(tiles):
        sheet.paste(im, (i % 8 * 240, i // 8 * 135))
    sheet.save(Path(out) / f"{path.stem}.jpg", quality=80)
    return "\n".join(lines)


if __name__ == "__main__":
    jobs = [(p, sys.argv[2]) for p in sorted((HERE / "media" / sys.argv[1]).glob("*.mp4"))]
    with ProcessPoolExecutor(6) as pool:
        for text in pool.map(look, jobs):
            print(text, flush=True)
