# Video quality checker

Give it a video and its caption file. It finds black picture, frozen picture, bad sound levels and caption problems, says which are faults and which need a person, and explains each one for an operator.

Ordinary code does the measuring and makes every decision. A language model only puts the findings into words.

> **Status, 12/24/2026.** Built and scored on generated clips only. It has never been run on real footage.

## What it does

### Result on the sealed set

44 generated clips, kept out of the tuning ([the full record](eval/runs/)). Opened first on 12/23 for the detection score, after the fixes were in, and again on 12/24 for the explanations. Measuring, rules and limits did not change in between, and the findings came out identical:

| | Count |
|---|---|
| Faults caught | **23 of 26** |
| False alarms | **7**, on 5 clips |
| Clips with no fault in them that still raised a false alarm | 4 of 19 |
| Items a person should decide, handed to a person | 4 of 4 |
| Extra items handed to a person that did not need one | 1 |
| Unreadable files sent to the failed folder | 2 of 2 |
| Clips that came out completely right | 37 of 44 |
| Time to measure a file (20 seconds of 640 by 360 video, one desktop PC) | 0.66 seconds typical, 0.78 slowest |
| Time per file with the model's explanation | 1.97 seconds typical, 9.25 slowest |
| Model cost per file | **$0.000135** across all 44, or $0.000205 for each of the 29 that needed words |

### The explanations

Claude Haiku 5.5, sealed set, 29 files with 35 findings to explain:

- **29 of 29 answers passed the code's check**, 26 on the first try. All three rejections were for numbers nobody measured, such as playing from 6.5 seconds when the fault starts at 7.0.
- **I then read all 35.** None states a wrong measurement or names a cause as known. Two are misleading:
  - S17: the whole sound track is empty, and it says "the first 20.0 seconds" are silent. The model is not told how long the file is.
  - S16: it suggests the meter's 0.3 dB error might change the result. The peak is 0.6 dB over, so it cannot.
- **A good explanation does not rescue a wrong finding.** All 7 false alarms were explained as clearly as the real faults.
- This reading was done by the AI coding tool that built the checker, not by a video operator.

**Cost, with the arithmetic:** 28,489 tokens in at $0.10 a million is $0.002849. 6,179 tokens out at $0.50 a million is $0.003090. Together $0.005938, for 44 files. All three paid runs, two practice and one sealed, came to $0.014455.

### Every miss

| Clip | What happened | Why | Expected? |
|---|---|---|---|
| S04 | **Missed fault.** Picture lost for 0.6 seconds, called a deliberate fade | The scene was already dimming by itself in the second before. The drop to black was 49.9% of the whole fall, and the rule wants 50% | No. A real flaw in the rule |
| S07 | **Missed fault.** Picture lost, but the station logo stayed on | It looks like a title card: a still that came in on a cut | Yes, written in the key |
| S25 | **Missed fault and one false alarm.** The freeze was found at the right moment but reported as ending 0.5 seconds early | The video stores a full picture every 10 seconds, and that one flickers slightly, which ended the freeze | No |
| S29 | False alarm. A title card that faded up from black was called a freeze | The rule only knows cards that arrive on a cut | No |
| S35 | Three false alarms and one extra look. A very slow zoom was called frozen | After compression most of its frames really are identical | No |
| S37 | False alarm. A title card that dissolved in was called a freeze | Same as S29 | Yes, written in the key |
| S38 | False alarm. A deliberate freeze frame | The pixels are the same as a real freeze. Only a person knows | Yes, written in the key |

### Compared with plain ffmpeg

Same sealed clips, only the faults ffmpeg has a detector for (black, frozen, silent), every event it prints treated as an alarm:

| | Caught, of 13 | False alarms |
|---|---|---|
| ffmpeg detectors, default settings | 6 | 12 |
| ffmpeg detectors, set to this checker's minimum lengths | **12** | 23 |
| This checker | 10 | **7** |

**Read that honestly: tightly set, plain ffmpeg catches two more faults than this checker does.** What the checker buys is about a third of the false alarms, at the price of those two misses. Flagging every file would catch everything and be wrong on all 19 clips with no fault.

On the practice set, which the rules were fitted to, it scores 19 of 19 with 2 false alarms. The sealed score is the one to quote.

## Quick start

Needs Python, `numpy`, and `ffmpeg` with `ffprobe` on the path. `Pillow` and `av` are only for making and verifying the clips, `anthropic` only for the paid explanations. Run so far only on Windows 11 with Python 3.14.4 and ffmpeg 9.0.1 (the Gyan full build). Making the clips needs an ffmpeg built with `flite`, the computer voice; that build has it.

```
python clips/make_clips.py                 # make the 82 test clips (about 250 MB, a few minutes)
python clips/verify_clips.py dev           # check the clips hold what the key says
python -m unittest                         # 29 free tests
python eval/score.py dev --workers 4       # score the practice set
python -m vqc.run clips/media/dev --out work --leave   # check a folder of videos, free
```

A caption file is a `.srt` with the same name as the video. **Files that cannot be read are moved to `work/failed/`.** `--leave`, as above, keeps them where they are.

Explanations by the model cost money and need `ANTHROPIC_API_KEY` set, with a key that belongs to one workspace. `--cap` is the most one run may spend, in dollars:

```
python -m vqc.run clips/media/dev --out work --leave --explain claude --cap 0.05
```

## How it works

```mermaid
flowchart LR
  FILE["Video and .srt"] --> MEASURE["1. Measure: ffmpeg and code"]
  MEASURE -->|"cannot be read"| FAILED[("failed folder, with the reason")]
  MEASURE --> DECIDE["2. Decide: rules in code"]
  DECIDE --> EXPLAIN["3. Explain: the model writes words"]
  EXPLAIN --> CHECK{"4. Check: any number not measured?"}
  CHECK -->|"yes, up to 3 tries"| EXPLAIN
  CHECK -->|"no"| REPORT["Report and log"]
  CHECK -->|"still bad, or the model is down"| PLAIN["Words written by code"] --> REPORT
```

| File | What it does | Why |
|---|---|---|
| `vqc/measure.py` | Runs ffmpeg and ffprobe, gives back plain numbers | Keeps measuring apart from judging |
| `vqc/captions.py` | Reads the `.srt` | |
| `vqc/rules.py` | Turns numbers into findings: fault, person or note | Every verdict is made here, in code |
| `vqc/limits.json` | Every limit, in one place | A real desk has its own delivery spec |
| `vqc/explain.py` | Asks the model for words, then checks them | The model never sees the file name, caption text or video, so nothing in a file can give it instructions |
| `vqc/run.py` | Retries, failed folder, reports, log, spending cap | |
| `clips/recipes.py` | The clips and their answer key | Committed before the checker existed |
| `eval/score.py` | Scores a set, and refuses to open the sealed one without a reason | `eval/sealed_openings.jsonl` lists every opening |

**What the check on the model does.** The answer must have exactly one entry for each finding. Every number in it, in digits or as a word up to twenty, must appear in that finding's measurements. The verdict is never taken from the model. **What it does not do:** it cannot tell whether the wording is sensible, or catch a wrong claim with no number in it.

**Is it an agent?** Loosely. It is one model call for each file, with a check and retries. The model does not choose tools or decide what to do next, and that is deliberate.

[docs/PLAN.md](docs/PLAN.md) has every check, how it is measured, where each limit comes from, and what QCTools, MediaConch and ffmpeg already do. [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) teaches the code from the start.

## Trade-offs

- **Shape over intent.** A fade falls in small steps and a lost picture falls in one, so the rules look at the steps. That removes false alarms, and it is also what made S04 a miss.
- **Three verdicts.** Black with no sound could be a planned gap or a lost signal. The file cannot say, so a person does.
- **Notes are kept.** S04 was called a note, not dropped: it is still in the report, only not raised as an alarm.
- **Reading the whole file every time.** Slower than sampling, but one black frame is a real fault and sampling would miss it.
- **When the model fails, the report still comes out,** in words written by code. A model outage must not hide a fault.

## Idempotency

Checking the same file again gives the same findings and overwrites its report. It adds a new line to `log.jsonl`, and with `--explain claude` it pays again. A failed file has been moved, so it is not picked up twice. If a file with the same name is already in the failed folder, the new one stays where it is and only its reason is written.

## What broke

- **D08, a missed dropout.** The first version compared the sound just before a silence with the half second before that. The dropout began between two sentences, so it looked like a fade. Now it asks whether the sound was already close to silent. S04 is the same mistake in the picture rule, and I did not carry the fix across.
- **D19, a wrong clip.** Its long caption line was also just over the reading speed limit, so the clip had two faults and the key had one. I shortened the line, and the clip verifier now checks captions too.
- **The first practice score was 34 of 38 clips.** That run's record was deleted before it was committed, so this line is the only trace of it.
- **The model said a freeze "was not planned".** In the first paid practice run, 25 of 25 answers passed the number check, and one still claimed something nobody measured (D07). Others hinted at it. The instructions now say what a fault verdict does not prove, and the second practice run had none of it. Code still cannot catch this kind of mistake.
- **`GiveUp: AuthenticationError`, 25 times.** The first paid run had a bad API key. Every measurement and report still came out, in words written by code, at no cost.
- **`BrokenProcessPool: A process in the process pool was terminated abruptly while the future was running or pending.`** The clip verifier was slow enough to hit a time limit. Turning frames grey took 4.6 seconds a clip; reading the stored brightness takes 0.5.

## Limitations

- **All clips are generated.** Drawn pictures, a computer voice, simple tones, 20 seconds each at 640 by 360. No score here says how it does on real programmes.
- **Sealed is not blind.** The same author wrote both sets and the checker, and knew what was in the sealed clips. While checking that the sealed clips matched the key, before opening the set, I also saw the flicker that later broke S25. I left the checker alone.
- **Small numbers.** 26 faults. One more miss moves the result by 4 points.
- **Not tested:** long files, HD or UHD, interlaced video, HDR, 5.1 sound, variable frame rate. A file still being copied in may be read too early and land in the failed folder.
- **Captions:** no check against what is said, no sync check, and only `.srt` files beside the video.
- **Sound:** no check for distortion that stays under the peak limit. A sound fade shorter than about a third of a second may be called a dropout.
- ffmpeg reporting any error while reading sends the whole file to failed, even if most of it plays.
- It was not compared with QCTools, MediaConch or any commercial checker. None were run.

## Next

1. Tell the model how long the file is, so it stops writing "the first 20 seconds" (S17).
2. Fix S04 by comparing the drop with the frame just before it, as the sound rule now does. Then score on new sealed clips, because these are used.
3. Treat a still that fades or dissolves in as a title card (S29, S37).
4. Bridge a one frame flicker inside a freeze (S25).
