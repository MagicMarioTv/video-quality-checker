"""Step 3: explain. A model rewrites the findings for an operator.

It gets the findings and nothing else: no video, no file name, no caption text.
It gives back words. Its words cannot change a verdict, and code throws the
answer away if it has a number in it that was not measured.
"""
import json
import os
import re

MODEL = "claude-haiku-5-5"
DOLLARS_PER_MILLION = {"input": 0.10, "output": 0.50}  # platform.claude.com, read 12/22/2026
MAX_TOKENS = 4000
SAME_KIND = 3   # the model explains this many of one kind in a file. Code words the rest
AT_ONCE = 10    # findings in one call, so a long list cannot run past MAX_TOKENS

NAMES = {
    "black": "black picture", "freeze": "frozen picture", "silence": "silence",
    "channel_silent": "one silent channel", "loudness": "loudness", "true_peak": "peak level",
    "no_audio": "no sound track", "captions_missing": "missing captions", "caption_format": "broken caption",
    "caption_overlap": "overlapping captions", "caption_past_end": "caption past the end",
    "caption_speed": "caption too fast", "caption_duration": "caption length",
    "caption_layout": "caption layout", "caption_gap": "long stretch without captions",
}
VERDICTS = {"fault": "fault", "person": "a person must decide"}

SYSTEM = """You write short notes for a video operations desk. Software has measured a video file and decided what is wrong with it. You explain each finding to the operator on shift and suggest one next step.

Rules:
- Write one entry for every finding, with its id. Add none and leave none out.
- Use only what the finding says. If you use a number, copy it exactly as it is written there, as digits. Do not round, convert, add up or estimate.
- Do not name a cause as if it were known. You may suggest what to check.
- A fault verdict means a measurement broke a rule. It does not show whether anyone meant it, or how certain it is. Do not say or hint that it was unplanned, accidental, confirmed or certain.
- Keep the meaning of "what_was_seen". "No cut into the held frame" is about how the still began, not how it ended. A line that is too long is one line, not the whole caption.
- Suggest checking whether something is so. Do not tell the operator what they will find.
- When the verdict is "a person must decide", say what the person needs to find out. Do not say it is a fault.
- The next step is something the operator does: look, listen, compare with the source, ask, fix, or send back. Never say a step has been done.
- Plain words, one or two sentences for each part. No dashes as punctuation."""

SCHEMA = {
    "type": "object",
    "properties": {"entries": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "explanation": {"type": "string"}, "next_step": {"type": "string"}},
        "required": ["id", "explanation", "next_step"], "additionalProperties": False}}},
    "required": ["entries"], "additionalProperties": False,
}


class TryAgain(Exception):
    """Something that may work on another try: a busy service, a dropped line, a rejected answer."""


class GiveUp(Exception):
    """Something that will not get better: a refusal, a bad key, no money left."""


def clock(t):
    """75.5 becomes 01:15.50"""
    return f"{int(t // 60):02}:{t % 60:05.2f}"


# Three names that the model once read the wrong way, and what it gets to read instead. The reports keep the short ones.
# "characters" beside a caption number reads like the whole caption, but it is the longest line in it.
# "first caption 10, second caption 9" reads like a mix up, but caption 10 really was up first.
CLEARER = {"characters": "characters_in_longest_line", "first_caption": "caption_on_screen_first",
           "second_caption": "caption_that_came_on_during_it"}


def facts(f):
    """What the model is told about one finding."""
    seen = f["why"] + (", and it is not known if anyone speaks" if f["type"] == "caption_gap" else "")
    out = {"id": f["id"], "problem": NAMES[f["type"]], "verdict": VERDICTS[f["verdict"]], "what_was_seen": seen,
           "measured": {CLEARER.get(k, k): v for k, v in f["measured"].items()}}
    if f["start"] is not None:
        out["starts_at"], out["ends_at"] = clock(f["start"]), clock(f["end"])
    return out


NUMBER_WORDS = {w: n for n, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), 2)}


def numbers_in(text):
    """Every number in a piece of text, as plain values. 01:15.50 counts as 75.5."""
    found = set()
    for minutes, rest in re.findall(r"(\d+):(\d+(?:\.\d+)?)", text):
        found.add(round(int(minutes) * 60 + float(rest), 3))
    for n in re.findall(r"\d+(?:\.\d+)?", re.sub(r"\d+:\d+(?:\.\d+)?", " ", re.sub(r"\bF\d+\b", " ", text))):
        found.add(round(float(n), 3))
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in NUMBER_WORDS:
            found.add(float(NUMBER_WORDS[word]))
    return found


# "Split it into two lines" is advice, not a measurement, so its 2 is allowed. Any other 2 still has to be measured.
SPLIT_ADVICE = re.compile(r"\b(?:split|splitting|break|breaking|broken|divide|divided|wrap|wrapped|spread)\b[^.:;]{0,40}?"
                          r"\b(?:into|across|onto|over|on|to|between) (?:two|2)(?: or more)?(?: \w+)? (?:lines|captions|parts)\b", re.I)


# For these two the numbers alone don't say what is wrong. If the model's words don't either, code says it first.
SAYS_IT = {"loudness": r"\btoo (?:loud|quiet)\b",
           "true_peak": r"\b(?:over|above|exceed\w*|higher than|past)\s+(?:by\b|-?\d|(?:(?:the|its)\s+)?(?:(?:allowed|peak|-?\d[\d.]*(?:\s*dBTP)?)\s+)?(?:limit|maximum)\b)"}


def says_the_opposite(f, explanation):
    """Too loud about a file that is too quiet, or a peak under the limit when it is over. "Not too loud but too quiet" is fine."""
    if f["type"] == "true_peak":
        sure = [s for s in re.split(r"(?<=[.!?])\s", explanation) if not re.search(r"\b(?:whether|if|may|might|could)\b", s, re.I)]
        return any(re.search(r"\b(?:is|stays|sits|remains) (?:still |just |well )?(?:under|below|within)\b.{0,25}\blimit\b", s, re.I) for s in sure)
    said = {words.lower() for words in re.findall(SAYS_IT["loudness"], explanation, re.I)}
    return f["type"] == "loudness" and bool(said) and not any(words in f["why"] for words in said)


def takes_the_meter_error(f, explanation):
    """The meter can be wrong by 0.3 dB. That says nothing about how far the peak is over the limit."""
    if f["type"] != "true_peak" or f["measured"].get("over_by_db") == f["measured"]["meter_error_db"]:
        return False
    error = re.escape(str(f["measured"]["meter_error_db"]))
    return bool(re.search(rf"\b(?:difference (?:of|is)|(?:over|above|exceed\w*)\b(?:(?!\. ).){{0,40}}?\bby) (?:only |just |about )?{error}(?!\d)", explanation, re.I))


def with_first_sentence(f, explanation):
    """The file measures -25.8 LUFS becomes: The file is too quiet overall. The file measures -25.8 LUFS"""
    if f["type"] not in SAYS_IT or re.search(SAYS_IT[f["type"]], explanation, re.I):
        return explanation
    return f"{f['why'][0].upper()}{f['why'][1:]}. {explanation}"


def problems_with(answer, findings):
    """Check the model's answer against the measurements. An empty list means it passes."""
    problems = []
    entries = answer.get("entries", [])
    ids = [e["id"] for e in entries]
    if sorted(ids) != sorted(f["id"] for f in findings):
        problems.append("the entries do not match the findings one to one")
    by_id = {f["id"]: f for f in findings}
    for e in entries:
        if e["id"] not in by_id:
            continue
        text = e["explanation"] + " " + e["next_step"]
        invented = numbers_in(SPLIT_ADVICE.sub(" ", text)) - numbers_in(json.dumps(facts(by_id[e["id"]])))
        if invented:
            problems.append(f"{e['id']} uses numbers that were not measured: {sorted(invented)}")
        if not e["explanation"].strip() or not e["next_step"].strip():
            problems.append(f"{e['id']} has an empty part")
        if says_the_opposite(by_id[e["id"]], e["explanation"]):
            problems.append(f"{e['id']} says it the wrong way round: {by_id[e['id']]['why']}")
        if takes_the_meter_error(by_id[e["id"]], e["explanation"]):
            problems.append(f"{e['id']} takes the meter's error for how far the peak is over the limit")
        if by_id[e["id"]]["verdict"] == "person" and re.search(r"\b(is|was) a fault\b", text.lower()):
            problems.append(f"{e['id']} calls it a fault, but a person decides that")
    return problems


def batches(findings):
    """Pick what the model explains, and split it into calls."""
    picked, seen = [], {}
    for f in findings:
        seen[f["type"]] = seen.get(f["type"], 0) + 1
        if f["verdict"] != "note" and seen[f["type"]] <= SAME_KIND:
            picked.append(f)
    return [picked[i:i + AT_ONCE] for i in range(0, len(picked), AT_ONCE)]


def dollars(tokens_in, tokens_out):
    return tokens_in * DOLLARS_PER_MILLION["input"] / 1e6 + tokens_out * DOLLARS_PER_MILLION["output"] / 1e6


def ask_claude(system, message):
    """One call to the real model. Gives back (text, tokens in, tokens out)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise GiveUp("ANTHROPIC_API_KEY is not set")
    import anthropic  # here and not at the top, so the free mode never needs it
    client = anthropic.Anthropic(max_retries=0, timeout=60)  # our own retries, so the log counts every try
    try:
        reply = client.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=system,
            messages=[{"role": "user", "content": message}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}})
    except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError) as e:
        raise TryAgain(type(e).__name__)
    except anthropic.APIStatusError as e:
        if e.status_code >= 500:
            raise TryAgain(type(e).__name__)
        raise GiveUp(type(e).__name__)
    used = (reply.usage.input_tokens, reply.usage.output_tokens)
    if reply.stop_reason == "refusal":
        return None, *used
    return "".join(b.text for b in reply.content if b.type == "text"), *used


def explain(findings, ask, spending):
    """One try. Adds what it cost to `spending`, then checks the answer.
    Good entries go in spending["kept"], so another try asks only for the rest."""
    kept = spending.setdefault("kept", {})
    findings = [f for f in findings if f["id"] not in kept]
    message = "Findings:\n" + json.dumps([facts(f) for f in findings], indent=1)
    if spending.get("last_problems"):
        message += "\n\nYour last answer was rejected: " + "; ".join(spending["last_problems"])
    most = dollars(len(SYSTEM + message), MAX_TOKENS)  # a token is at least one character, so this is a safe high guess
    if spending["dollars"] + most > spending["cap"]:
        raise GiveUp("the spending cap was reached")
    text, tokens_in, tokens_out = ask(SYSTEM, message)
    spending["dollars"] += dollars(tokens_in, tokens_out)
    spending["tokens_in"] += tokens_in
    spending["tokens_out"] += tokens_out
    if text is None:
        raise GiveUp("the model refused")
    try:
        answer = json.loads(text)
    except json.JSONDecodeError:
        spending.setdefault("rejected", []).append({"why": "the answer was not readable JSON", "text": text})
        raise TryAgain("the answer was not readable JSON")
    problems = problems_with(answer, findings)
    by_id = {f["id"]: f for f in findings}
    if sorted(e["id"] for e in answer["entries"]) == sorted(by_id):
        for e in answer["entries"]:
            if not problems_with({"entries": [e]}, [by_id[e["id"]]]):
                kept[e["id"]] = {"explanation": with_first_sentence(by_id[e["id"]], e["explanation"]), "next_step": e["next_step"]}
    if problems:
        spending["last_problems"] = problems
        spending.setdefault("rejected", []).append({"why": "; ".join(problems), "text": text})
        raise TryAgain("rejected: " + "; ".join(problems))
    return kept


UNITS = {"_characters_per_s": "characters a second", "_lufs": "LUFS", "_dbtp": "dBTP", "_lu": "LU", "_db": "dB", "_s": "seconds"}


def with_unit(name, value):
    """length_s, 1.2 becomes 'length 1.2 seconds'"""
    for ending, unit in UNITS.items():
        if name.endswith(ending):
            return f"{name[:-len(ending)].replace('_', ' ')} {value} {unit}"
    return f"{name.replace('_', ' ')} {value}"


def plain_words(f):
    """The explanation when no model is used. Written by code, so it is always there."""
    where = "" if f["start"] is None else f" From {clock(f['start'])} to {clock(f['end'])}."
    numbers = ", ".join(with_unit(k, v) for k, v in f["measured"].items())
    text = f["why"][0].upper() + f["why"][1:] + "." + where + (f" Measured: {numbers}." if numbers else "")
    step = "Check the file here and compare it with the source." if f["verdict"] == "fault" else "Find out whether this was meant."
    return {"explanation": text, "next_step": step}
