# Video quality checker

Give it a video and its caption file. It finds black picture, frozen picture, bad sound levels and caption problems, says which are faults and which need a person, and explains each one for an operator.

Ordinary code does the measuring and makes every decision. A language model only puts the findings into words.

> **Status, 12/28/2026.** Scored on generated clips, then on 24 real NASA videos, both by 12/24. The code that finds the faults has changed since, so every detection score on this page belongs to older code. The scores on the real videos are from commit `d101a5c`. The five fixes of 12/28 have been tried on made-up clips only. It has not been run on broadcast files or used by a video operator.

## What it does

### Result on real footage

Run on 12/24/2026, after everything below about generated clips. 24 short NASA videos, 12 for practice and 12 sealed, plus copies of them with one known fault planted in each ([plan](docs/REAL_FOOTAGE_PLAN.md), [sources](docs/real_footage_sources.json), [records](real/runs/)). The first practice run went badly, the rules were fixed, and then the sealed videos were scored once:

| Sealed real footage | Before the fixes | After the fixes |
|---|---|---|
| Planted faults caught | 11 of 11 | **11 of 11** |
| False alarms on the 12 untouched videos | 33 | **4**, on 3 videos |
| Extra items handed to a person that did not need one | 0 | 2 |
| Items a person should decide, handed to a person | 0 of 1 | 0 of 1 |
| Untouched videos that came out completely right | 3 of 12 | 7 of 12 |

The "before" column was run afterwards, for comparison only. These counts cover black, frozen, silent, missing sound and dead channels. Time for one file: 2.6 seconds typical, 10.0 slowest, for videos of 38 to 168 seconds at 640 by 360. No model was used for this score, so it cost nothing.

**What real footage showed.** Logos, titles and slow camera moves glide to a stop, and the checker called that a freeze: 16 of its 17 false alarms on the practice videos. None of the generated clips did this. Three rules changed:

1. **A freeze has to stop dead.** If the movement was already dying away, or there was hardly any, it is a note, or a person's decision if it lasts over 10 seconds.
2. **Sudden silence at the moment of a cut** goes to a person. Editors often use shots with no sound.
3. **Sudden silence that lasts to the end of the file** goes to a person. It was a fault before.

**What rule 1 costs.** I asked the rule about 3,426 moments in the 24 videos: if the picture froze here, would you call it a fault? It said no at 326 of them, about 10%, mostly in calm shots. A real freeze there would be in the report as a note, not raised as a fault.

**Every miss on the sealed videos:**

| Video | What happened | Why |
|---|---|---|
| X12, Webb's MIRI instrument | Two false alarms, frozen picture | A diagram slides and then stops dead, exactly like a freeze |
| X11, Apollo 11 | False alarm, frozen picture | The mission badge fades in, then holds |
| X10, swimming robots | False alarm, frozen picture | The closing logo dissolves in, then holds |
| X06, Artemis time-lapse | Called a fault, should go to a person | The sound track is empty, but the captions say "no sound". The checker does not read what captions say |
| X05 and X12 | One extra look each | The music rings out under the closing logo |

**Real errors it found.** In 8 of the 24 videos, NASA's own caption file runs past the end of the video. Three are over by about a tenth of a second. The other five are over by 1.7 seconds or more, and one set of captions starts more than an hour into a 47 second video. A separate script confirmed all 8.

**Loudness is counted apart.** 18 of the 21 videos with sound miss the -23 LUFS target. That target is for European television and these were made for the web, so it says nothing about their quality.

**The model's explanations on real footage** ([every one, with its measurements](real/runs/2026-12-25T030612Z_explanations_claude.json)). Claude Haiku 5.5, one paid run over the same 24 videos:

- **21 of 24 files passed the code's check**, 20 on the first try. That is 123 explanations. On generated clips it was 29 of 29 files.
- **P09, X09 and X12 failed three times each** and got code's plain words. All seven rejected answers were for the number 2. The rejected text was not kept, but the cause is almost certainly the advice "split it into two lines", with 2 not being a measured number. Accepted answers that say "two lines" are all about caption number 2. So the check most likely threw away good answers, and one such phrase loses the whole file's explanations.
- **I read all 123.** Three are wrong or misleading:
  - P01, peak level: "the reading is close to the limit". It is 1.1 dB over, well past the meter's 0.3 dB error.
  - X07, loudness: "a difference of 4.2 LU over the tolerance of 1.2 LU". The 4.2 is the distance from the target, not from the tolerance.
  - X04, caption gap: it says there is sound without captions for 3,697 seconds. The video lasts 47. **The checker made this mistake, not the model:** the gap rule does not stop at the end of the video.
- **It missed the useful point on X04.** All of its captions start more than an hour in, so the whole file's timing is probably off. The model is asked for one entry per finding, and it never connected them.
- **Wrong findings still get clear explanations.** X06 is silent on purpose, and the operator is told to check whether the sound was dropped.
- **Cost: $0.019847**, or $0.000827 a file, about six times the generated clips because real files have more findings. 52,518 tokens in at $0.10 a million is $0.005252, and 29,190 out at $0.50 a million is $0.014595. The three rejected files took $0.007975 of it, 40%. Time per file: 6.4 seconds typical, 35.9 slowest.
- The reading was done by the AI coding tool that built the checker, not by a video operator.

**Fixed after that run:** advice to split something into two lines, captions or parts is now allowed, while any other unmeasured 2 is still rejected. Good explanations are kept and only the rejected ones are asked for again. Rejected answers are saved. The caption gap stops at the end of the video. Every detection score above came out the same afterwards.

**The three failed files, run again after the fixes** ([record](real/runs/2026-12-25T031705Z_explanations_rerun_claude.json)):

- **3 of 3 passed, all 31 explanations.** X09 and X12 passed on the first try. In four places the model again gave the "two lines" or "two captions" advice that the old check would have rejected, which confirms the cause.
- **One rejection, in P09.** The model wrote "It begins as caption 33 ends" about caption 34. That is true, but it comes from another finding, so the check refused it. The other nine explanations in that answer were kept.
- **I read all 31. One is misleading:** P09's peak is 1.1 dB over the limit, and it says to check the 0.3 dB meter error "before deciding anything". P01 above and S16 in the generated clips have the same problem, so this is a pattern.
- **Cost: $0.002838** (8,632 tokens in, 3,949 out), against $0.007975 when the same three files failed.
- These files were chosen because they had failed, so this shows the fixes work on them. It is not a new score. The first run's 21 of 24 stays the result.

**Changed on 12/27, after every score on this page:** the model is now told `characters_in_longest_line` where it used to be told `characters`. In a separate test it had said a whole caption was 43 characters long, when that was one line. On that one caption, asked 20 times each way, 17 answers passed before and 20 after. That is a good sign on one case, not a new score: the explanations above were not run again. Detection is separate code and did not change that day.

Video credit: NASA. The videos are not in this repo, and NASA does not endorse it.

### Result on the sealed set of generated clips

These numbers are from before the real footage fixes. 44 generated clips, kept out of the tuning ([the full record](eval/runs/)). Opened first on 12/23 for the detection score, after the fixes were in, and again on 12/24 for the explanations. Measuring, rules and limits did not change in between, and the findings came out identical:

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
| S04 | **Missed fault.** Picture lost for 0.6 seconds, called a deliberate fade | The scene was already dimming by itself in the second before. The drop to black was 49.9% of the whole fall, and the rule wants 50% | No. A real flaw in the rule, changed on 12/28 |
| S07 | **Missed fault.** Picture lost, but the station logo stayed on | It looks like a title card: a still that came in on a cut | Yes, written in the key |
| S25 | **Missed fault and one false alarm.** The freeze was found at the right moment but reported as ending 0.5 seconds early | The video stores a full picture every 10 seconds, and that one flickers slightly, which ended the freeze | No. Fixed on 12/28 |
| S29 | False alarm. A title card that faded up from black was called a freeze | The rule only knows cards that arrive on a cut | No |
| S35 | Three false alarms and one extra look. A very slow zoom was called frozen | After compression most of its frames really are identical | No |
| S37 | False alarm. A title card that dissolved in was called a freeze | Same as S29 | Yes, written in the key |
| S38 | False alarm. A deliberate freeze frame | The pixels are the same as a real freeze. Only a person knows | Yes, written in the key |

**After the real footage fixes** this set was scored again: still 23 of 26 faults, with 4 false alarms where there were 7. The three on S35 are gone. The other misses are the same.

### Changed on 12/28, after every detection score on this page

The AI coding tool that built the checker fixed five faults, which a separate set of hard test cases had found:

1. **A freeze with a flicker in it** is one freeze now, and no longer ends at the flicker. That was the miss on S25.
2. **A picture that is lost while the scene is getting darker** is a fault now, and no longer called a fade. S04 was a miss of this kind.
3. **A long caption that overlaps two later ones** gives two findings. Only neighbors were compared before.
4. **A slide show with a black slide** no longer stops the check.
5. **A video and its captions** go to the failed folder together, or not at all.

Before that, on 12/25, a sound track that ends early or starts late began to count as silence.

**What these fixes were tried on: made-up clips only.** The real videos were not run again, so the 11 of 11 and the 4 false alarms say nothing about the new code. Neither does the 23 of 26.

- 52 of the 82 generated clips were made again, 38 practice and 14 sealed ones, with ffmpeg 6.1 on Linux. The code before and after these fixes gave the same findings on 51 of them. On S25 the freeze now ends where it should. The practice set gave the same result before and after: 19 of 19 faults, 2 false alarms.
- **S04 itself was not run again.** That ffmpeg cannot draw its picture. A new clip with the same trouble was missed before and is caught now.
- Known to be still wrong: an MPEG-2 file can hide a freeze, a still picture with a small running clock counts as frozen, and a fade right after a cut can be called a lost picture.

### Compared with plain ffmpeg

The generated sealed clips before the real footage fixes, only the faults ffmpeg has a detector for (black, frozen, silent), every event it prints treated as an alarm:

| | Caught, of 13 | False alarms |
|---|---|---|
| ffmpeg detectors, default settings | 6 | 12 |
| ffmpeg detectors, set to this checker's minimum lengths | **12** | 23 |
| This checker | 10 | **7** |

**Read that honestly: tightly set, plain ffmpeg catches two more faults than this checker does.** What the checker buys is about a third of the false alarms, at the price of those two misses. Flagging every file would catch everything and be wrong on all 19 clips with no fault.

On the practice set, which the rules were fitted to, it scores 19 of 19 with 2 false alarms. The sealed score is the one to quote.

## Quick start

Needs Python, `numpy`, and `ffmpeg` with `ffprobe` on the path. `Pillow` and `av` are only for making and verifying the clips, `anthropic` only for the paid explanations. Every score on this page was made on Windows 11 with Python 3.14.4 and ffmpeg 9.0.1 (the Gyan full build). Making the clips needs an ffmpeg built with `flite`, the computer voice; that build has it.

```
python clips/make_clips.py                 # make the 82 test clips (about 250 MB, a few minutes)
python clips/verify_clips.py dev           # check the clips hold what the key says
python -m unittest                         # 48 free tests
python eval/score.py dev --workers 4       # score the practice set
python -m vqc.run clips/media/dev --out work --leave   # check a folder of videos, free
```

The real videos have to be fetched from the links in `docs/real_footage_sources.json` into `real/media/practice` and `real/media/sealed`, named by their `clip` field. Then:

```
python -m real.plant practice              # make the copies with planted faults
python -m real.score practice              # score them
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
| `real/` | The same for real footage: evidence, key, planted faults, score | `real/evidence.py` and `real/plant.py` share no code with the checker |
| `eval/score.py` | Scores a set, and refuses to open the sealed one without a reason | `eval/sealed_openings.jsonl` lists every opening |

**What the check on the model does.** The answer must have exactly one entry for each finding. Every number in it, in digits or as a word up to twenty, must appear in that finding's measurements. The one exception is advice to split something into two. The verdict is never taken from the model. **What it does not do:** it cannot tell whether the wording is sensible, or catch a wrong claim with no number in it.

**Long lists.** One real file has 115 findings, 51 of them about caption layout. The model explains the first three of each kind, ten to a call, and code words the rest. Every finding is still in the report. This was added after the paid runs above, for the real footage.

**Is it an agent?** Loosely. It is one model call for each file, with a check and retries. The model does not choose tools or decide what to do next, and that is deliberate.

[docs/PLAN.md](docs/PLAN.md) has every check, how it is measured, where each limit comes from, and what QCTools, MediaConch and ffmpeg already do. Run records quote commit ids from before publishing: [docs/COMMIT_IDS.md](docs/COMMIT_IDS.md) matches them.

## Trade-offs

- **Shape over intent.** A fade falls in small steps and a lost picture falls in one, so the rules look at the steps. That removes false alarms, and it is also what made S04 a miss.
- **Fewer false alarms over catching every freeze.** On real footage the first version raised almost three false alarms a video, and a desk would stop reading them. The price is that a freeze in a calm shot may only be a note.
- **Three verdicts.** Black with no sound could be a planned gap or a lost signal. The file cannot say, so a person does.
- **Notes are kept.** S04 was called a note, not dropped: it is still in the report, only not raised as an alarm.
- **Reading the whole file every time.** Slower than sampling, but one black frame is a real fault and sampling would miss it.
- **When the model fails, the report still comes out,** in words written by code. A model outage must not hide a fault.

## Idempotency

Checking the same file again gives the same findings and overwrites its report. It adds a new line to `log.jsonl`, and with `--explain claude` it pays again. A failed file has been moved, so it is not picked up twice. If a file with the same name is already in the failed folder, the new one stays where it is and only its reason is written.

## What broke

- **17 false alarms on the first 12 real videos.** 19 of 19 on generated practice clips had not hinted at it. My clips had cards that cut, dissolve or fade in, never a logo that slows to a stop.
- **A unit test had to change.** It said three seconds of silence at the end of a file is a fault. Real videos end that way on purpose, so it now expects "a person decides".
- **D08, a missed dropout.** The first version compared the sound just before a silence with the half second before that. The dropout began between two sentences, so it looked like a fade. Now it asks whether the sound was already close to silent. S04 is the same mistake in the picture rule. That fix was not carried across until 12/28.
- **D19, a wrong clip.** Its long caption line was also just over the reading speed limit, so the clip had two faults and the key had one. I shortened the line, and the clip verifier now checks captions too.
- **The first practice score was 34 of 38 clips.** That run's record was deleted before it was committed, so this line is the only trace of it.
- **The model said a freeze "was not planned".** In the first paid practice run, 25 of 25 answers passed the number check, and one still claimed something nobody measured (D07). Others hinted at it. The instructions now say what a fault verdict does not prove, and the second practice run had none of it. Code still cannot catch this kind of mistake.
- **`GiveUp: AuthenticationError`, 25 times.** The first paid run had a bad API key. Every measurement and report still came out, in words written by code, at no cost.
- **`BrokenProcessPool: A process in the process pool was terminated abruptly while the future was running or pending.`** The clip verifier was slow enough to hit a time limit. Turning frames grey took 4.6 seconds a clip; reading the stored brightness takes 0.5.

## Limitations

- **The real footage is one publisher's web videos.** NASA, 26 seconds to 3 minutes, at 640 by 360. No drama, sport, news or broadcast masters.
- **The faults in the real footage were planted.** The sealed videos had one item of their own for the key, so 11 of 11 is about clean planted faults, not messy natural ones. The planted freezes were only put where the picture was moving clearly.
- **I judged the real videos by eye,** from a frame every two seconds and closer looks at the unclear spots. No video operator checked that key.
- **The first 82 clips are generated.** Drawn pictures, a computer voice, simple tones, 20 seconds each at 640 by 360.
- **Sealed is not blind.** The same author wrote both sets and the checker, and knew what was in the sealed clips. While checking that the sealed clips matched the key, before opening the set, I also saw the flicker that later broke S25. I left the checker alone.
- **Small numbers.** 26 faults in the generated sealed set, 11 in the real one.
- **Not tested:** long files, HD or UHD, interlaced video, HDR, 5.1 sound, variable frame rate. A file still being copied in may be read too early and land in the failed folder.
- **Captions:** no check against what is said, no sync check, and only `.srt` files beside the video.
- **Sound:** no check for distortion that stays under the peak limit. A sound fade shorter than about a third of a second may be called a dropout.
- ffmpeg reporting any error while reading sends the whole file to failed, even if most of it plays.
- It was not compared with QCTools, MediaConch or any commercial checker. None were run.

## Next

1. Tell the model how long the file is, so it stops writing "the first 20 seconds" (S17).
2. Score the fixes of 12/28 on new sealed clips and on the real videos. The sealed clips here are used.
3. Treat a still that fades or dissolves in as a title card (S29, S37, and X10 and X11 in the real footage).
4. Stop giving the model the meter's error when the peak is clearly over the limit (S16, P01, P09).
5. Have a video operator read the explanations.
