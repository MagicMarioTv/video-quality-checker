# Plan: video quality checker

Written 12/22/2026, before any checker code. The answer key (`clips/recipes.py`) was written next and committed before the checker too.

## What it is

Give it a video and its caption file. Ordinary code measures the picture, the sound and the captions, and ordinary code decides what is wrong. A language model then rewrites those findings for an operator and suggests a next step. The model cannot add a finding, change a verdict, or use a number that code did not measure.

## The three verdicts

| Verdict | Meaning |
|---|---|
| **fault** | The measurement alone is enough to call it wrong |
| **person** | The measurement is real, but whether it is wrong depends on what somebody meant. A person decides |
| **note** | Looks like a fault, but its shape says it was made on purpose. Logged, nobody is interrupted |

A file that cannot be read gets no verdict. It goes to the failed folder with the reason.

## What it checks, and how each is measured

| Check | Measured by | Fault | Person decides | Not a fault |
|---|---|---|---|---|
| Black picture | ffmpeg `signalstats`: the brightest pixel in each frame | Goes black in one step while the sound carries on | Goes black in one step and the sound stops too (a planned gap or a lost signal look the same) | A fade: brightness falls in many small steps. Black at the very start or end, up to 2 seconds |
| Frozen picture | ffmpeg `freezedetect`, plus how much changed on the frame where the hold began | A moving picture stops with no cut into the held frame | A still held longer than 10 seconds, or held from the first frame | A title card: a cut leads into the held frame, up to 10 seconds |
| Sound drops out | Level of each channel in 10 millisecond steps | Falls to nothing in one step, for 1 second or more | Any silence over 5 seconds with a soft start | Silence at the very start or end, up to 2 seconds. A fade down to silence. A quiet room, which is never truly silent |
| One channel dead | The same levels, left against right | Silent for at least half the file while the other plays | Silent for a shorter stretch | |
| Loudness | ffmpeg `ebur128`, whole file | More than 1.2 LU from -23.0 LUFS | | Inside that |
| Peaks | ffmpeg `ebur128`, true peak | Above -0.7 dBTP | -1.0 to -0.7 dBTP, inside the meter's own error | -1.0 or lower |
| No sound track | `ffprobe` | Always | | |
| Captions missing | No `.srt` beside the video | Always | | |
| Caption timing | Reading the `.srt` | Overlaps, runs past the end of the video, ends before it starts, cannot be read | More than 8 seconds of sound with no caption (could be music, could be lost captions) | |
| Caption readability | Reading the `.srt` | Over 20 characters a second, under 5/6 second, over 7 seconds, over 42 characters a line, over 2 lines | | |

Where the limits come from:

- **Loudness and peaks:** EBU R 128 (version 5.0, November 2023), read from the EBU's PDF: target -23.0 LUFS, tolerance 1.0 LU where the target is not practical, 0.2 LU for measuring error, peak limit -1 dBTP with 0.3 dB of measuring error.
- **Captions:** Netflix's public Timed Text Style Guide (general requirements and US English): 5/6 second minimum, 7 seconds maximum, 2 lines, 42 characters, 20 characters a second for adult programmes.
- **Everything else** (2 seconds of black at the ends, 10 second stills, 1 second of silence, 8 seconds without a caption) **is my own choice.** All of them sit in `vqc/limits.json`, so a real desk can put in its own delivery spec.

## What a person decides

- Every "person" item above. The file does not contain intent, so no measurement can settle those.
- Whether any fault is accepted, fixed or sent back. The checker never edits, fixes, rejects or delivers a video.
- The limits.

## What already exists, and what this adds

| Tool | What it already does | What it leaves to you |
|---|---|---|
| ffmpeg detectors | `blackdetect`, `freezedetect` and `silencedetect` print when something black, still or silent starts and stops. `ebur128` measures loudness and peaks | They measure and do not judge: a fade to black and a lost picture come out as the same kind of line |
| QCTools | Graphs of picture and sound measurements for a trained person to read. Its command line tool, `qcli`, writes the same data to a file | On the pages read: no pass or fail, no black or freeze events, no caption checks |
| MediaConch | Checks how a file is built against its format's specification, and against a policy you write (codec, frame rate and so on) | On the pages read: nothing about what the picture shows, how loud it is, or whether captions work |

**This project does not measure anything better than ffmpeg. ffmpeg does the measuring here too.** It adds four things:

1. A decision layer that separates faults from things that only look like faults, using the shape of the change, and hands the undecidable ones to a person.
2. Picture, sound and captions checked against each other in one pass. Black with sound still running means something different from black with silence.
3. An explanation in an operator's words, where code rejects any number that was not measured.
4. A scored test, with the misses listed and compared with plain ffmpeg on the same clips.

Commercial file checkers used in broadcast do far more than this. This is a portfolio build, not a replacement for one, and it was not compared with them. QCTools and MediaConch are described from their public pages (read 12/22/2026); neither was installed or run here.

Pages read: [QCTools](https://mediaarea.net/QCTools), [its filter descriptions](https://mediaarea.net/QCTools/Filter_Descriptions), [its README](https://github.com/bavc/qctools), [MediaConch](https://mediaarea.net/MediaConch), [how to use it](https://mediaarea.net/MediaConch/Documentation/HowToUse), [EBU R 128](https://tech.ebu.ch/publications/r128), [Netflix general requirements](https://partnerhelp.netflixstudios.com/hc/en-us/articles/215758617), [Netflix US English](https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977).

## Out of scope

- Whether captions match what is said, or are in sync with it. That needs speech recognition.
- Captions inside the video file. Only a `.srt` beside it is read.
- Blocky pictures, wrong colours, lip sync, distorted sound that stays under the peak limit.

## The test

- All clips are generated by `clips/make_clips.py`: computer drawn pictures, a computer voice, generated tones. No real footage. (Real footage was added later, on 12/24/2026: see [REAL_FOOTAGE_PLAN.md](REAL_FOOTAGE_PLAN.md).)
- **Practice set:** used while building, run as often as needed.
- **Sealed set:** different clips, different settings, and some situations the practice set does not have. The scorer refuses to open it without a flag, and logs each opening. It is run after the fixes are in.
- "Sealed" means not used for tuning. It does not mean blind: the same author wrote both sets and the checker.
- A finding counts as right when its type matches and it starts and ends within 0.25 seconds of the key.
- Two comparisons on the same clips: ffmpeg's detectors with every event treated as an alarm (at their default settings, and at this checker's minimum lengths), and "flag every file".
- Each set includes cases expected to go wrong: a deliberate freeze frame, a dissolve into a title card, a station logo left over a black picture. They count against the score.
