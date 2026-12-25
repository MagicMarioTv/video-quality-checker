# Real footage: the plan

Written 12/24/2026, before any of this footage was downloaded or measured. The generated clip results stay as they are; these are reported separately.

## The footage

24 short videos from NASA's public library (images.nasa.gov), 12 for practice and 12 sealed. They come in 12 pairs of the same kind (two interviews, two time-lapses and so on), and a fixed random seed (20261225) decided which one of each pair is sealed. We use NASA's "small" copies and its own caption files. The exact links are in `real_footage_sources.json`.

NASA says its video is generally not under copyright in the United States and should be credited to NASA. Music or clips from another owner inside a video can still be protected. So the videos stay out of the repo: it holds the links, the answer key and the results. Any video with a third party credit on screen is dropped and named.

## The answer key

1. Written before the checker runs on that video, from looking at frames and sound levels, not from the checker's output.
2. Real videos may hold few faults. So copies of some get one known fault each: black, freeze, silence, a dead channel, or a broken caption. Untouched videos and copies are scored separately.
3. The same author writes the key and the checker, so "sealed" means not used for tuning. It does not mean blind.

## Loudness and caption rules

The checker's loudness target is a European broadcast level (-23 LUFS). NASA made these for the web, so many will miss it. That says the video was made to another standard, not that it is broken. The same goes for caption style limits. Both are counted on their own, apart from black, freeze, silence and channel faults.

## The order

1. Practice set: key, run, list every miss and false alarm.
2. Fix only what the practice set shows, and only where the fix makes sense in general. Rerun the generated practice clips to catch anything the fix breaks.
3. Commit, then write the sealed key, then open the sealed set once. That score is reported whatever it is.
