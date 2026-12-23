"""Score the checker against the answer key.

    python eval/score.py dev
    python eval/score.py sealed --open-sealed "why it is being opened"
    add --explain claude --cap 0.25 to use the real model (this costs money)

A finding is right when its type matches and it starts and ends within
0.25 seconds of the key. Notes are never alarms: nobody is interrupted by one.
"""
import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from clips.recipes import SETS
from vqc import explain, run

NEAR = 0.25
MEDIA = HERE.parent / "clips" / "media"
OPENED = HERE / "sealed_openings.jsonl"


def same(finding, wanted):
    """Is this finding the one the key asks for? The verdict is compared separately."""
    type_, _, start, end = wanted
    if finding["type"] != type_:
        return False
    return start is None or (abs(finding["start"] - start) <= NEAR and abs(finding["end"] - end) <= NEAR)


def score_clip(rec, found):
    """Compare one clip's findings with its key. Notes are left out before this."""
    left = list(found)
    out = {"caught": [], "wrong_verdict": [], "missed": [], "false_alarms": [], "extra_looks": []}
    for wanted in rec["expect"]:
        match = next((f for f in left if same(f, wanted)), None)
        if match is None:
            out["missed"].append(wanted)
            continue
        left.remove(match)
        out["caught" if match["verdict"] == wanted[1] else "wrong_verdict"].append(wanted)
    for f in left:
        out["false_alarms" if f["verdict"] == "fault" else "extra_looks"].append([f["type"], f["verdict"], f["start"], f["end"]])
    return out


def plain_ffmpeg(path, least):
    """What ffmpeg's own detectors print, with every event treated as an alarm.
    least=None keeps their default settings (2 seconds)."""
    d = lambda name: f"{name}=d={least[name]}" if least else name
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf", f"{d('blackdetect')},{d('freezedetect')}",
                           "-af", d("silencedetect"), "-f", "null", "-"], capture_output=True)
    text, found = done.stderr.decode(errors="replace"), []
    for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", text):
        found.append(("black", float(a), float(b)))
    for name, key in (("freeze", "freeze"), ("silence", "silence")):
        starts = [max(0.0, float(x)) for x in re.findall(key + r"_start: (-?[\d.]+)", text)]
        ends = [float(x) for x in re.findall(key + r"_end: ([\d.]+)", text)]
        found += [(name, a, b) for a, b in zip(starts, ends + [20.0])]
    return [{"type": t, "verdict": "fault", "start": a, "end": b} for t, a, b in found]


SAME_LEAST = {"blackdetect": 0.03, "freezedetect": run.LIMITS["freeze_min_s"], "silencedetect": run.LIMITS["silence_min_s"]}
TIMED = {"black", "freeze", "silence"}


def one(job):
    rec, folder, ask, spending = job
    path = next(p for p in sorted(folder.glob(rec["id"] + ".*")) if p.suffix in run.VIDEO)
    record = run.check_file(path, ask, spending)
    alarms = [f for f in record["findings"] if f["verdict"] != "note"]
    result = {"id": rec["id"], "kind": rec["kind"], "story": rec["story"], "status": record["status"], "record": record}
    if rec["kind"] == "broken":
        result["right"] = record["status"] == "failed"
        return result
    result["score"] = score_clip(rec, alarms)
    if record["status"] == "failed":
        result["score"]["missed"] = rec["expect"]
    result["right"] = record["status"] == "checked" and not any(v for k, v in result["score"].items() if k != "caught")
    timed = {**rec, "expect": [e for e in rec["expect"] if e[0] in TIMED]}
    result["plain"] = {name: score_clip(timed, plain_ffmpeg(path, least)) for name, least in (("default", None), ("same_lengths", SAME_LEAST))}
    return result


def count(results, key, where=lambda r: True):
    return sum(len(r["score"][key]) for r in results if "score" in r and where(r))


def summary(results, spending):
    checked = [r for r in results if "score" in r]
    faults = lambda r, key, only=None: [e for e in r["score"][key] if e[1] == "fault" and (only is None or e[0] in only)]
    s = {"clips": len(results), "clips_fully_right": sum(r["right"] for r in results)}
    s["faults_in_key"] = sum(len(faults(r, k)) for r in checked for k in ("caught", "wrong_verdict", "missed"))
    s["faults_caught"] = sum(len(faults(r, "caught")) for r in checked)
    s["false_alarms"] = count(results, "false_alarms")
    s["clips_with_a_false_alarm"] = sum(bool(r["score"]["false_alarms"]) for r in checked)
    s["clips_without_a_fault"] = sum(not any(e[1] == "fault" for k in ("caught", "wrong_verdict", "missed") for e in r["score"][k]) for r in checked)
    s["person_items_in_key"] = sum(e[1] == "person" for r in checked for k in ("caught", "wrong_verdict", "missed") for e in r["score"][k])
    s["person_items_right"] = sum(e[1] == "person" for r in checked for e in r["score"]["caught"])
    s["extra_looks"] = count(results, "extra_looks")
    s["broken_files"] = sum(r["kind"] == "broken" for r in results)
    s["broken_files_sent_to_failed"] = sum(r["kind"] == "broken" and r["right"] for r in results)
    for name in ("default", "same_lengths"):
        parts = [r["plain"][name] for r in checked]
        every = [(e, k) for p in parts for k in ("caught", "wrong_verdict", "missed") for e in p[k] if e[1] == "fault"]
        s[f"plain_ffmpeg_{name}"] = {"timed_faults_in_key": len(every), "caught": sum(k == "caught" for _, k in every),
                                     "false_alarms": sum(len(p["false_alarms"]) for p in parts)}
    s["this_checker_on_the_same_timed_faults"] = {
        "timed_faults_in_key": sum(len(faults(r, k, TIMED)) for r in checked for k in ("caught", "wrong_verdict", "missed")),
        "caught": sum(len(faults(r, "caught", TIMED)) for r in checked),
        "false_alarms": sum(e[0] in TIMED for r in checked for e in r["score"]["false_alarms"])}
    seconds = sorted(r["record"]["measure_s"] for r in checked)
    s["measure_s_per_file"] = {"median": seconds[len(seconds) // 2], "slowest": seconds[-1]}
    asked = [r["record"] for r in results if r["record"]["explain_tries"]]
    s["explanations"] = {"files_asked": len(asked), "accepted": sum(r["explained_by"] != "code" for r in asked),
                         "first_try": sum(r["explained_by"] != "code" and r["explain_tries"] == 1 for r in asked)}
    s["dollars"] = {"total": round(spending["dollars"], 6), "per_file": round(spending["dollars"] / len(results), 6) if asked else None,
                    "tokens_in": spending["tokens_in"], "tokens_out": spending["tokens_out"]}
    return s


def main():
    p = argparse.ArgumentParser()
    p.add_argument("set", choices=list(SETS))
    p.add_argument("--open-sealed", metavar="REASON")
    p.add_argument("--explain", choices=["code", "claude"], default="code")
    p.add_argument("--cap", type=float, default=0.10)
    p.add_argument("--workers", type=int, default=1, help="more is faster, but the time per file is then not a fair measure")
    args = p.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=HERE).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "vqc", "clips", "eval/score.py"], capture_output=True, text=True, cwd=HERE.parent).stdout.strip())
    if args.set == "sealed":
        if not args.open_sealed:
            sys.exit("The sealed set stays closed until the fixes are in. Open it with --open-sealed and a reason.")
        if dirty:
            sys.exit("Commit the checker first, so the sealed score belongs to a known version.")
        with open(OPENED, "a", encoding="utf-8") as f:
            f.write(json.dumps({"when": stamp, "commit": commit, "why": args.open_sealed, "explain": args.explain}) + "\n")
    spending = run.new_spending(args.cap)
    ask = explain.ask_claude if args.explain == "claude" else None
    workers = 1 if ask else args.workers
    jobs = [(rec, MEDIA / args.set, ask, spending) for rec in SETS[args.set]]
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, jobs))
    s = summary(results, spending)
    out = HERE / "runs" / f"{stamp}_{args.set}_{args.explain}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"set": args.set, "commit": commit, "uncommitted_changes": dirty, "explain": args.explain, "workers": workers,
                               "summary": s, "clips": results}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("Clips that did not come out fully right:")
    for r in results:
        if not r["right"]:
            print(f"  {r['id']} {r['story']}: {r['record']['error'] or {k: v for k, v in r['score'].items() if v}}")
    print(json.dumps(s, indent=1))
    print(f"written to {out.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
