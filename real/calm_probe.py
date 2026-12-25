"""What does the "glided to a stop" rule cost? If each video froze at each half second, would it still be called a fault?

    python -m real.calm_probe practice

It only asks the rule about movement that was measured; it does not build the frozen videos.
Moments that are already black, still, or on a cut are skipped.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from vqc import measure, rules, run


def probe(path):
    pic = measure.measure_picture(path, run.LIMITS)
    change, yes, asked = pic["change"], 0, 0
    for i in range(45, len(change) - 45, round(0.5 / pic["frame"])):
        while change[i] == 0 and i < len(change) - 45:  # a freeze starts at a real move, not a repeated frame
            i += 1
        t, normal = pic["times"][i], max(float(np.median(change[i - 30:i])), 1.0)
        if pic["brightest"][i] <= 24 or any(a - 1 <= t <= b + 0.1 for a, b in pic["freezes"]) or max(change[i - 6:i + 1]) > 3 * normal:
            continue
        asked += 1
        yes += rules.stopped_in_one_step(change, i, run.LIMITS)
    return path.stem, yes, asked, float(np.median(change))


if __name__ == "__main__":
    paths = sorted((Path(__file__).parent / "media" / sys.argv[1]).glob("*.mp4"))
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(probe, paths))
    for name, yes, asked, usual in rows:
        print(f"{name}: a freeze would be called a fault at {yes} of {asked} moments (usual movement {usual:.2f})")
    print("all:", sum(r[1] for r in rows), "of", sum(r[2] for r in rows))
