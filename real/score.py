"""Score the checker on real footage.

    python -m real.score practice
    python -m real.score sealed --open-sealed "why it is being opened"

Untouched videos: every finding that is not in the key is an alarm.
Copies with a planted fault: was the fault caught, and did the copy raise any alarm its original did not?
Loudness, peak and caption findings on untouched videos are counted apart: they depend on the standard.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from eval.score import same, score_clip
from real.key import KEY
from vqc import run

HERE = Path(__file__).resolve().parent
STANDARD = {"loudness", "true_peak", "captions_missing", "caption_format", "caption_past_end", "caption_duration",
            "caption_speed", "caption_layout", "caption_overlap", "caption_gap"}


def check(path):
    return run.check_file(path)


def alarms(record):
    return [f for f in record["findings"] if f["verdict"] != "note"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("set", choices=list(KEY))
    p.add_argument("--open-sealed", metavar="REASON")
    args = p.parse_args()
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, cwd=HERE.parent).stdout.strip()
    stamp, commit = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ"), git("rev-parse", "--short", "HEAD")
    dirty = bool(git("status", "--porcelain", "vqc", "real", "eval/score.py"))
    if args.set == "sealed":
        if not args.open_sealed or dirty or not KEY["sealed"]:
            sys.exit("The sealed set needs a reason, a finished key and a committed checker.")
        with open(HERE / "sealed_openings.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"when": stamp, "commit": commit, "why": args.open_sealed}) + "\n")
    planted = json.loads((HERE / f"planted_{args.set}.json").read_text(encoding="utf-8"))
    names = list(KEY[args.set]) + list(planted)
    paths = [HERE / "media" / (args.set if n in KEY[args.set] else f"{args.set}_planted") / f"{n}.mp4" for n in names]
    with ProcessPoolExecutor(6) as pool:
        records = dict(zip(names, pool.map(check, paths)))

    total, standard, clips = Counter(), Counter(), {}
    for n, wanted in KEY[args.set].items():
        r = records[n]
        core = [f for f in alarms(r) if f["type"] not in STANDARD]
        s = score_clip({"expect": wanted}, core)
        s["standard"] = dict(Counter(f"{f['type']} {f['verdict']}" for f in alarms(r) if f["type"] in STANDARD))
        standard.update(s["standard"].keys())
        total["failed_files"] += r["status"] != "checked"
        total["key_items"] += len(wanted)
        for k in ("caught", "wrong_verdict", "missed", "false_alarms", "extra_looks"):
            total[k] += len(s[k])
        total["videos_fully_right"] += r["status"] == "checked" and not any(s[k] for k in ("wrong_verdict", "missed", "false_alarms", "extra_looks"))
        clips[n] = s
    for n, k in planted.items():
        mine, base = alarms(records[n]), alarms(records[k["base"]])
        type_, verdict, a, b = k["expect"]
        hit = [f for f in mine if same(f, (type_, verdict, a, b)) and (k["side"] is None or k["side"] in f["why"])]
        old = lambda f: any(g["type"] == f["type"] and (g["start"] is None or abs(g["start"] - f["start"]) < 0.5) for g in base)
        new = [[f["type"], f["verdict"], f["start"], f["end"]] for f in mine if f not in hit and not old(f)]
        result = "caught" if any(f["verdict"] == verdict for f in hit) else "wrong_verdict" if hit else "missed"
        total["planted"] += 1
        total[f"planted_{result}"] += 1
        total["planted_new_alarms"] += len(new)
        clips[n] = {**k, "result": result, "found_as": [[f["verdict"], f["why"], f["start"], f["end"]] for f in hit], "new_alarms": new}
    out = {"set": args.set, "commit": commit, "uncommitted_changes": dirty, "summary": dict(total),
           "untouched_videos_with_each_standard_finding": dict(standard), "clips": clips, "records": records}
    path = HERE / "runs" / f"{stamp}_{args.set}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    for n, c in clips.items():
        print(n, records[n]["status"], records[n]["error"] or "", {k: v for k, v in c.items() if v and k not in ("standard", "side")})
    print(json.dumps(out["summary"], indent=1), json.dumps(out["untouched_videos_with_each_standard_finding"], indent=1))
    print("written to", path.relative_to(HERE.parent))


if __name__ == "__main__":
    main()
