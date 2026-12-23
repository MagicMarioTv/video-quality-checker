"""Make every test clip from its recipe. No real footage: drawn pictures, a
computer voice (flite, built into ffmpeg) and generated tones.

    python clips/make_clips.py            # both sets into clips/media/
    python clips/make_clips.py D04 S12    # only these

Frames and sound are edited as arrays before they are encoded, so a fault
starts on exactly the frame the answer key says it does.
"""
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clips.recipes import LENGTH, SETS

MEDIA = Path(__file__).resolve().parent / "media"
MANIFEST = Path(__file__).resolve().parent / "manifest.json"
W, H, RATE = 640, 360, 48000
BLACK, WHITE = 16, 235

SENTENCES = [
    "The morning ferry leaves from the north pier.",
    "Today the water is calm and the sky is clear.",
    "Two boats are waiting beyond the harbour wall.",
    "The crew checks every rope before they sail.",
    "A small light marks the edge of the channel.",
    "By noon the wind will turn to the west.",
]


def run(args, data=None):
    done = subprocess.run(args, input=data, capture_output=True)
    if done.returncode:
        raise RuntimeError(done.stderr.decode(errors="replace")[-800:])
    return done.stdout


# ---------- picture: brightness frames only, one byte a pixel ----------

def lavfi(source, fps, frames, more=""):
    raw = run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-vf", f"{more}format=yuv420p",
               "-r", fps, "-frames:v", str(frames), "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"])
    return np.frombuffer(raw, np.uint8).reshape(-1, H * 3 // 2, W).copy()


def with_grey(luma):
    """Add neutral colour to brightness-only frames."""
    grey = np.full((len(luma), H // 2, W), 128, np.uint8)
    return np.concatenate([luma.astype(np.uint8), grey], axis=1)


def night(frames, floor, ceiling):
    """A dark scene: soft blobs drifting, everything between floor and ceiling."""
    y, x = np.mgrid[0:H, 0:W]
    out = np.empty((frames, H, W), np.uint8)
    for n in range(frames):
        wave = (np.sin(x / 47 + n / 9) + np.sin(y / 31 - n / 13) + np.sin((x + y) / 60 + n / 7)) / 6 + 0.5
        out[n] = floor + wave * (ceiling - floor)
    return with_grey(out)


def scene():
    """A made up still picture: sky, sun, hills."""
    img = Image.new("L", (W * 2, H * 2), 150)
    d = ImageDraw.Draw(img)
    d.ellipse((880, 90, 1040, 250), fill=225)
    for i, shade in enumerate((110, 85, 55)):
        d.polygon([(0, 720), (0, 420 + 70 * i), (300, 330 + 90 * i), (640, 470 + 60 * i),
                   (980, 360 + 100 * i), (1280, 480 + 50 * i), (1280, 720)], fill=shade)
    return img


def picture(name, fps, frames):
    size = f"s={W}x{H}:r={fps}"
    if name == "testsrc2":
        return lavfi(f"testsrc2={size}", fps, frames)
    if name == "mandelbrot":
        return lavfi(f"mandelbrot={size}", fps, frames)
    if name == "perlin":
        return lavfi(f"perlin={size}:seed=7", fps, frames)
    if name == "gradients":
        return lavfi(f"gradients={size}:speed=0.02:seed=5", fps, frames)
    if name == "night":
        return night(frames, 18, 45)
    if name == "darker_night":
        return night(frames, 17, 31)
    if name == "still":
        return np.repeat(with_grey(np.array(scene().resize((W, H)))[None]), frames, axis=0)
    if name == "grain":
        rng = np.random.default_rng(3)
        base = np.array(scene().resize((W, H)), float)
        return with_grey(np.stack([np.clip(base + rng.normal(0, 2.0, base.shape), 16, 235) for _ in range(frames)]))
    if name == "slow_zoom":
        big, out = scene(), []
        for n in range(frames):
            cut = 1 - 0.04 * n / frames
            w, h = W * 2 * cut, H * 2 * cut
            left, top = (W * 2 - w) / 2, (H * 2 - h) / 2
            out.append(np.array(big.resize((W, H), Image.BICUBIC, box=(left, top, left + w, top + h))))
        return with_grey(np.stack(out))
    if name == "cuts":
        kinds = [picture(k, fps, frames) for k in ("testsrc2", "mandelbrot", "perlin")]
        step = round(1.5 * Fraction(fps))
        return np.stack([kinds[(n // step) % 3][n] for n in range(frames)])
    raise ValueError(name)


def text_image(lines, size, height=H):
    img = Image.new("L", (W, height), BLACK)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size)
    for i, line in enumerate(lines):
        d.text((W / 2, height / 2 + (i - (len(lines) - 1) / 2) * size * 1.6), line, font=font, fill=WHITE, anchor="mm")
    return img


def title_card():
    img = Image.new("L", (W, H), 70)
    d = ImageDraw.Draw(img)
    d.text((W / 2, H / 2), "THE NORTH PIER", font=ImageFont.load_default(48), fill=WHITE, anchor="mm")
    return with_grey(np.array(img)[None])[0]


def black_frame():
    return with_grey(np.full((1, H, W), BLACK))[0]


def mix(a, b, share):
    """share=0 is all a, share=1 is all b."""
    return np.round(a * (1 - share) + b * share).astype(np.uint8)


def edit_picture(v, edits, fps):
    n = lambda t: min(len(v), round(t * Fraction(fps)))
    dark = black_frame()
    for name, *t in edits:
        if name == "black":
            v[n(t[0]):n(t[1])] = dark
        elif name == "fade":
            a, b, c, d = map(n, t)
            for i in range(a, b):
                v[i] = mix(v[i], dark, (i - a + 1) / (b - a + 1))
            v[b:c] = dark
            for i in range(c, d):
                v[i] = mix(dark, v[i], (i - c + 1) / (d - c + 1))
        elif name in ("freeze", "freeze_end"):
            v[n(t[0]):n(t[1])] = v[n(t[0])].copy()
        elif name == "card":
            v[n(t[0]):n(t[1])] = title_card()
        elif name == "dissolve_card":
            a, b, card = n(t[0]), n(t[1]), title_card()
            one = n(1.0)
            for i in range(a, a + one):
                v[i] = mix(v[i], card, (i - a + 1) / (one + 1))
            v[a + one:b] = card
        elif name == "fade_card":
            a, b, one, card = n(t[0]), n(t[1]), n(1.0), title_card()
            half = one // 2
            for i in range(a, a + half):
                v[i] = mix(v[i], dark, (i - a + 1) / (half + 1))
            for i in range(a + half, a + one):
                v[i] = mix(dark, card, (i - a - half + 1) / (half + 1))
            v[a + one:b - one] = card
            for i in range(b - one, b - half):
                v[i] = mix(card, dark, (i - b + one + 1) / (half + 1))
            for i in range(b - half, b):
                v[i] = mix(dark, v[i], (i - b + half + 1) / (half + 1))
        elif name == "logo_black":
            img = Image.new("L", (W, H), BLACK)
            ImageDraw.Draw(img).text((W - 70, 30), "NP TV", font=ImageFont.load_default(20), fill=200, anchor="mm")
            v[n(t[0]):n(t[1])] = with_grey(np.array(img)[None])[0]
        elif name == "credits":
            a, b = n(t[0]), n(t[1])
            lines = ["Written by A. Harbour", "Boats by B. Mooring", "Sound by C. Pier", "Light by D. Beacon"] * 2
            tall = np.array(text_image(lines, 16, H * 2))
            for i in range(a, b):
                top = int((i - a) / (b - a) * H)
                v[i] = with_grey(tall[top:top + H][None])[0]
        elif name == "white":
            v[n(t[0]):n(t[1]), :H] = WHITE
            v[n(t[0]):n(t[1]), H:] = 128
    return v


# ---------- sound: two channels of numbers between -1 and 1 ----------

@lru_cache(None)
def spoken(i):
    raw = run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"flite=text='{SENTENCES[i]}':voice=slt",
               "-ar", str(RATE), "-ac", "1", "-f", "f32le", "-"])
    x = np.frombuffer(raw, np.float32).astype(float)
    loud = np.flatnonzero(np.abs(x) > 0.01)
    return x[loud[0]:loud[-1]]


def speech_plan(pause):
    """Where each sentence starts. A pause pushes the later ones back."""
    plan, t = [], 0.6
    for i in range(len(SENTENCES)):
        length = len(spoken(i)) / RATE
        if pause and t + length > pause[0] and t < pause[1]:
            t = pause[1]
        if t + length > LENGTH - 0.4:
            break
        plan.append((t, t + length, SENTENCES[i]))
        t += length + 0.35
    return plan


def music(samples):
    t = np.arange(samples) / RATE
    out = np.zeros((samples, 2))
    chords = [(220, 277.2, 329.6), (196, 246.9, 293.7), (174.6, 220, 261.6), (196, 246.9, 329.6)]
    for bar in range(int(np.ceil(samples / RATE / 2))):
        a, b = bar * 2 * RATE, min(samples, (bar * 2 + 2) * RATE)
        s = t[a:b] - bar * 2
        shape = 0.55 + 0.45 * np.exp(-1.5 * s)
        for k, f in enumerate(chords[bar % 4]):
            tone = np.sin(2 * np.pi * f * t[a:b]) + 0.3 * np.sin(4 * np.pi * f * t[a:b])
            out[a:b, 0] += tone * shape * (1 - 0.2 * k)
            out[a:b, 1] += tone * shape * (0.6 + 0.2 * k)
    return out / np.abs(out).max()


def loudness(x):
    """BS.1770 loudness, written here so the clips are not levelled with the
    same meter the checker uses. Filters are applied in the frequency domain."""
    if x.ndim == 1:
        x = x[:, None]
    n = len(x)
    z = np.exp(-2j * np.pi * np.fft.rfftfreq(2 * n))
    shelf = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z**2) / (1 - 1.69065929318241 * z + 0.73248077421585 * z**2)
    highpass = (1 - 2 * z + z**2) / (1 - 1.99004745483398 * z + 0.99007225036621 * z**2)
    y = np.fft.irfft(np.fft.rfft(x, 2 * n, axis=0) * (shelf * highpass)[:, None], axis=0)[:n]
    block, hop = int(0.4 * RATE), int(0.1 * RATE)
    power = np.array([(y[i:i + block] ** 2).mean(axis=0).sum() for i in range(0, n - block + 1, hop)])
    level = lambda p: -0.691 + 10 * np.log10(p + 1e-20)
    kept = power[level(power) > -70]
    if not len(kept):
        return -np.inf
    return level(kept[level(kept) > level(kept.mean()) - 10].mean())


def edit_sound(x, edits):
    n = lambda t: min(len(x), round(t * RATE))
    for name, *t in edits:
        if name == "mute":
            x[n(t[0]):n(t[1])] = 0
        elif name == "mute_left":
            x[n(t[0]):n(t[1]), 0] = 0
        elif name == "mute_right":
            x[n(t[0]):n(t[1]), 1] = 0
        elif name == "quiet":
            x[n(t[0]):n(t[1])] *= 10 ** (t[2] / 20)
        elif name in ("sound_fade", "sound_fade_cut"):
            a, b, c = n(t[0]), n(t[1]), n(t[2])
            x[a:b] *= (np.linspace(1, 0, b - a) ** 2)[:, None]
            x[b:c] = 0
            if name == "sound_fade":
                d = n(t[3])
                x[c:d] *= (np.linspace(0, 1, d - c) ** 2)[:, None]
    return x


def make_sound(rec):
    samples = int(LENGTH * RATE)
    if rec["sound"] is None:
        return None, []
    plan = speech_plan(rec.get("pause")) if "speech" in rec["sound"] else []
    x = np.zeros((samples, 2))
    for a, b, text in plan:
        s = spoken(SENTENCES.index(text))
        i = round(a * RATE)
        x[i:i + len(s)] += s[:, None]
    if "music" in rec["sound"]:
        x += music(samples) * (0.12 if plan else 1.0)
    rng = np.random.default_rng(11)
    room = rng.normal(0, 10 ** (-52 / 20), (samples, 1))
    mono = rec.get("mono", False)

    def build(gain):
        y = edit_sound(x * gain + room, rec["edits"])
        for name, *t in rec["edits"]:
            if name == "peak":  # 48 samples a cycle, so a sample lands exactly on the crest
                i, k = round(t[0] * RATE), int(0.02 * RATE)
                y[i:i + k] = (np.sin(2 * np.pi * 1000 * np.arange(k) / RATE) * 10 ** (t[1] / 20))[:, None]
        return y[:, 0] if mono else y

    gain = 1.0
    if any(e[0] == "mute" and e[1] == 0 for e in rec["edits"]):
        return build(gain), plan
    for _ in range(6):  # the edits change the loudness a little, so settle on it
        gain *= 10 ** ((rec.get("lufs", -23.0) - loudness(build(gain))) / 20)
    y = build(gain)
    assert np.abs(y).max() < 1.0, f"{rec['id']}: the sound would clip"
    return y, plan


# ---------- captions ----------

def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def make_captions(style, plan):
    """The .srt text. style names the fault to put in; 'good' puts in none."""
    if style is None:
        return None
    cues = [[a, b + 0.2, t] for a, b, t in plan]
    if style == "music" or not cues:
        cues = [[0.5 + 6 * i, 6.0 + 6 * i, "[gentle music]"] for i in range(3)]
    for c in cues:
        words, lines = c[2].split(), [""]
        for w in words:
            if len(lines[-1]) + len(w) + 1 > 42:
                lines.append("")
            lines[-1] = (lines[-1] + " " + w).strip()
        c[2] = "\n".join(lines)
    if style == "overlap":
        cues[1][0] = cues[0][1] - 0.8
    elif style == "overlap_small":
        cues[2][0] = cues[1][1] - 0.2
    elif style == "past_end":
        cues[-1][1] = LENGTH + 2.0
        cues[-1][0] = max(cues[-1][0], LENGTH - 4.5)
    elif style == "past_end_1s":
        cues[-1][1] = LENGTH + 1.0
        cues[-1][0] = max(cues[-1][0], LENGTH - 4.5)
    elif style == "fast":
        cues[2][1] = cues[2][0] + len(cues[2][2]) / 32
    elif style == "fast_24":
        cues[3][1] = cues[3][0] + len(cues[3][2]) / 24
    elif style == "backwards":
        cues[1][0], cues[1][1] = cues[1][1], cues[1][0]
    elif style == "wide":
        cues[1][2] = "This one caption line is too long to fit now"
    elif style == "blink":
        cues[1][1], cues[1][2] = cues[1][0] + 0.3, "Yes."
    elif style == "three_lines":
        cues[2][2] = "Two boats\nare waiting\nbeyond the wall."
    elif style == "linger":
        cues = cues[:2] + [[cues[2][0], cues[2][0] + 9.0, cues[2][2]]] + [c for c in cues[3:] if c[0] > cues[2][0] + 9.0]
    elif style == "stop_half":
        cues = [c for c in cues if c[1] < 10]
    elif style == "stop_early":
        cues = [c for c in cues if c[1] < 11.5]
    blocks = [f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1)]
    if style == "bad_time":
        blocks[2] = blocks[2].replace(" --> ", " to ")
    return "\n".join(blocks)


# ---------- put it together ----------

def make(rec, folder):
    fps = rec.get("fps", "25")
    frames = round(LENGTH * Fraction(fps))
    pcm = rec.get("pcm", False)
    out = folder / f"{rec['id']}{'.mov' if pcm else '.mp4'}"
    if rec.get("damage") == "not_video":
        out.write_text("This is not a video.\n" * 200)
        return out
    if rec.get("damage") == "empty":
        out.write_bytes(b"")
        return out
    video = edit_picture(picture(rec["picture"], fps, frames), rec["edits"], fps)
    sound, plan = make_sound(rec)
    args = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", fps, "-i", "-"]
    wav = folder / f"{rec['id']}.f64"
    if sound is not None:
        wav.write_bytes(sound.astype("<f8").tobytes())
        args += ["-f", "f64le", "-ar", str(RATE), "-ac", str(1 if sound.ndim == 1 else 2), "-i", str(wav)]
        args += ["-c:a", "pcm_s24le"] if pcm else ["-c:a", "aac", "-b:a", "192k"]
    args += ["-c:v", "libx264", "-crf", "20", "-preset", "medium", "-threads", "1", "-pix_fmt", "yuv420p",
             "-fflags", "+bitexact", "-flags:v", "+bitexact", str(out)]
    run(args, video.tobytes())
    wav.unlink(missing_ok=True)
    captions = make_captions(rec.get("captions", "good"), plan)
    if captions is not None:
        out.with_suffix(".srt").write_text(captions, encoding="utf-8", newline="\n")
    if rec.get("damage") == "truncate":
        out.write_bytes(out.read_bytes()[: out.stat().st_size // 2])
    if rec.get("damage") == "corrupt_middle":
        data = bytearray(out.read_bytes())
        middle, rng = len(data) // 2, np.random.default_rng(1)
        data[middle:middle + 60000] = rng.integers(0, 256, 60000, np.uint8).tobytes()
        out.write_bytes(data)
    return out


def make_one(job):
    """One clip, start to finish. Runs in its own process."""
    set_name, rec = job
    folder = MEDIA / set_name
    for old in folder.glob(rec["id"] + ".*"):
        old.unlink()
    make(rec, folder)
    return rec["id"], {f.name: hashlib.sha256(f.read_bytes()).hexdigest()[:16] for f in sorted(folder.glob(rec["id"] + ".*"))}


def main():
    wanted = set(sys.argv[1:])
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {"clips": {}}
    manifest["ffmpeg"] = run(["ffmpeg", "-version"]).decode().splitlines()[0].split(" Copyright")[0]
    jobs = [(name, rec) for name, recipes in SETS.items() for rec in recipes if not wanted or rec["id"] in wanted]
    for name in SETS:
        (MEDIA / name).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=4) as pool:  # four at once: each holds a few hundred MB of frames
        for clip, hashes in pool.map(make_one, jobs):
            manifest["clips"][clip] = hashes
            print("made", clip, flush=True)
    MANIFEST.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
