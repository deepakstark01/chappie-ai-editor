"""Download and prepare Chappie's per-emotion sound-effect pack into assets/sfx_pack and write its
manifest.json (file, emotions, hit time, source, licence, priority).

Main library: the owner's own pack (SFX_OWNER_DIR, default ~/Downloads/sound-effects/adityaxsoon MAST SE SFX),
copied and processed, never changed in place (priority 0). Downloaded sounds below are fallbacks (priority 1),
used only for an emotion the owner's pack has nothing for.

    python tools/fetch_sfx.py            # fetch what is missing
    python tools/fetch_sfx.py --force    # download everything again

Sources (all usable in monetised videos without attribution):
- Mixkit sound effects: Mixkit Sound Effects Free License (free for commercial use, no attribution; the
  files may not be redistributed on their own, which is why they are git-ignored and fetched here).
- Freesound: only sounds published under CC0 (public domain). The licence of each one is checked on its
  page before it is kept.

Each sound is trimmed of silence, cut to a short length and brought to one common loudness (loudest 50 ms
at -12 dBFS, peak at most -1 dBFS), so the mix only needs a per-emotion gain (sound.KIND_GAIN).
Needs ffmpeg and curl on PATH (curl because some Python builds lack current CA certificates).
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import tempfile

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SFX_DIR = os.path.join(ROOT, "assets", "sfx_pack")

# sound.py without importing the whole shorts_generator package
_spec = importlib.util.spec_from_file_location("chappie_sound",
                                               os.path.join(ROOT, "shorts_generator", "local", "sound.py"))
sound = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sound)

MIXKIT_SFX_LICENCE = "Mixkit Sound Effects Free License (https://mixkit.co/license/#sfxFree)"
CC0 = "CC0 1.0 (https://creativecommons.org/publicdomain/zero/1.0/)"

# (name, emotions, source, id, title, max seconds)
#   source "mixkit": id = Mixkit sfx id;  "freesound": id = "user/sound id"
SFX = [
    # 💀 died / "gaya": vine-boom style bass hit
    ("dead_drama_boom", ["dead"], "freesound", "modusmogulus/802074", "Drama Boom 02", 2.2),
    ("dead_low_bass_hit", ["dead", "impact"], "freesound", "phluidbox/339437", "super low bass hit kick drum", 1.0),
    ("dead_short_bass_hit", ["dead"], "mixkit", 2299, "Short bass hit", 1.5),
    # 🤡 🤦 😭 😅 fail / facepalm
    ("fail_trombone", ["fail"], "mixkit", 744, "Trombone disappoint", 2.2),
    ("fail_low_tone", ["fail"], "mixkit", 2876, "Funny fail low tone", 1.5),
    ("fail_piano", ["fail"], "mixkit", 473, "Cartoon failure piano", 2.2),
    # 😱 🤯 😳 ! shock: riser into a hit / sting
    ("shock_riser_hit", ["shock"], "freesound", "AudioPapkin/645511", "Riser Hit sfx 032", 3.0),
    ("shock_stab", ["shock"], "freesound", "nomiqbomi/578382", "Shock Stab 12", 2.0),
    ("shock_horror_impact", ["shock"], "mixkit", 773, "Horror impact", 2.0),
    # 🔥 💯 😎 win / great play: air horn, fanfare
    ("win_dj_airhorn", ["win"], "freesound", "neopolitansixth/547020", "DJ Airhorn", 2.0),
    ("win_dj_airhorn_2", ["win"], "freesound", "pfranzen/528807", "DJ airhorn sound", 2.0),
    ("win_horns_fanfare", ["win"], "mixkit", 722, "Successful horns fanfare", 2.5),
    ("win_video_game", ["win"], "mixkit", 2016, "Video game win", 2.0),
    # 😂 🤣 laugh: cartoon laugh / quack
    ("laugh_cartoon_voice", ["laugh"], "mixkit", 2882, "Cartoon laugh voice", 2.0),
    ("laugh_funny_cartoon", ["laugh"], "mixkit", 2874, "Funny cartoon laugh", 1.5),
    ("laugh_monkey_mocking", ["laugh"], "mixkit", 107, "Cartoon monkey mocking laugh", 1.5),
    ("laugh_quack", ["laugh"], "freesound", "Mari0411/791152", "quack", 0.8),
    # 🤔 ? question / confusion: hmm, record scratch
    ("question_hmm", ["question"], "freesound", "esperar/170768", "Hmm question", 1.0),
    ("question_hmm_npc", ["question"], "freesound", "VSE00/867879", "Hmm RTS Select Male NPC", 1.0),
    ("question_record_scratch", ["question"], "mixkit", 702, "Record player vinyl scratch", 1.2),
    ("question_small_scratch", ["question"], "mixkit", 710, "Vinyl record small scratch", 1.0),
    # 😡 😤 angry hit
    ("angry_horror_drum", ["angry"], "mixkit", 565, "Hard horror hit drum", 2.0),
    ("angry_break_impact", ["angry"], "mixkit", 2952, "Break tech impact", 1.5),
    ("angry_glitch_roar", ["angry"], "mixkit", 1033, "Glitch roar", 1.5),
    # 😍 🥺 love / cute: sparkle, chime
    ("love_fairy_sparkle", ["love"], "mixkit", 871, "Fairy magic sparkle", 2.0),
    ("love_wand_sparkle", ["love"], "mixkit", 3062, "Magic wand sparkle", 2.0),
    ("love_gem_sparkle", ["love"], "freesound", "Qvantor/878614", "Gem Sparkle", 2.0),
    # 👀 😏 sus / noticing
    ("sus_ghostly_whoosh", ["sus"], "mixkit", 2623, "Ghostly whoosh passing", 2.0),
    ("sus_clarinet", ["sus"], "mixkit", 742, "Cartoon clarinet suspense", 2.5),
    ("sus_cartoon_suspense", ["sus"], "mixkit", 674, "Cartoon suspense", 2.5),
    # keyword slam
    ("impact_quick_zoom", ["impact"], "mixkit", 772, "Quick zoom impact", 1.2),
    ("impact_fast_blow", ["impact"], "mixkit", 2655, "Fast impact blow", 1.0),
    ("impact_exciting_hit", ["impact"], "mixkit", 2180, "Exciting fast hit", 1.5),
    # punch-ins / jump cuts
    ("whoosh_fast", ["whoosh"], "mixkit", 1490, "Fast whoosh transition", 1.0),
    ("whoosh_cinematic_fast", ["whoosh"], "mixkit", 1492, "Cinematic whoosh fast transition", 1.0),
    ("whoosh_transitions", ["whoosh"], "mixkit", 3115, "Fast transitions swoosh", 1.0),
    ("whoosh_quick_accent", ["whoosh"], "mixkit", 1464, "Quick swoosh accent", 1.0),
    # hook title / GIF without a clear emotion
    ("pop_hard_click", ["pop"], "mixkit", 2364, "Hard pop click", 0.6),
    ("pop_light", ["pop"], "mixkit", 3005, "Explainer video pops whoosh light pop", 1.0),
    # ⏳ waiting
    ("wait_tick_tock", ["wait"], "mixkit", 1059, "Tick tock clock close up", 2.5),
]

# The owner's own pack (copied, never changed in place): (file in the folder, name, emotions, max s, pre s, note)
# Tagged by name. These are preferred; the downloaded sounds above are only used for an emotion with none here.
OWNER_DIR = os.getenv("SFX_OWNER_DIR", os.path.join(os.path.expanduser("~"), "Downloads", "sound-effects",
                                                    "adityaxsoon MAST SE SFX"))
MEME = "meme sound from a game / brand / TV: may get a Content ID claim"
OWNER = [
    ("BRUH - Sound - SR.mp3", "bruh", ["fail"], 1.2, 0, MEME),
    ("Big Disappointment.mp3", "big_disappointment", ["fail"], 2.5, 0, ""),
    ("NGTVST - Downer 1.wav", "downer_1", ["fail"], 2.0, 0, ""),
    ("NGTVST - Downer 2.wav", "downer_2", ["fail"], 2.0, 0, ""),
    ("NGTVST - Downer 3.wav", "downer_3", ["fail"], 2.0, 0, ""),
    ("GTA V Wasted - Sound - SR.mp3", "gta_wasted", ["dead"], 3.0, 0, MEME),
    ("NGTVST - Boom 1.wav", "boom_1", ["dead", "impact"], 2.0, 0, ""),
    ("Anime wow sound effect.mp3", "anime_wow", ["shock"], 2.0, 0, MEME),
    ("Ascending sound effect.mp3", "ascending", ["shock"], 2.5, 0, ""),
    ("NGTVST - Riser 1.wav", "riser_1", ["shock"], 2.6, 2.0, ""),
    ("NGTVST - Riser 2.wav", "riser_2", ["shock"], 2.6, 2.0, ""),
    ("NGTVST - Riser 3.wav", "riser_3", ["shock"], 2.6, 2.0, ""),
    ("NGTVST - Riser 4.wav", "riser_4", ["shock"], 2.6, 2.0, ""),
    ("Bone Crack Sound Effect.mp3", "bone_crack", ["impact", "angry"], 1.5, 0, ""),
    ("Bamboo Hit.mp3", "bamboo_hit", ["impact"], 1.0, 0, ""),
    ("EVO GAAAAAA.mp3", "evo_gaaa", ["angry"], 1.0, 0, MEME),
    ("awww.mp3", "awww", ["love"], 1.8, 0, ""),
    ("Blushing .mp3", "blushing", ["love"], 1.2, 0, ""),
    ("Heavenly Music - Sound - SRmp3.mp3", "heavenly", ["love", "win"], 2.0, 0, ""),
    ("Comical Duck Quack.mp3", "duck_quack", ["laugh"], 1.5, 0, ""),
    ("Taco Bell - Sound - SR.mp3", "taco_bell", ["laugh"], 2.0, 0, MEME),
    ("Cartoon Running - Sound - SR.mp3", "cartoon_running", ["laugh"], 2.0, 0, ""),
    ("Windows Error - Sound - SR.mp3", "windows_error", ["question", "glitch"], 1.4, 0, MEME),
    ("Fast Glitch 1.mp3", "glitch_1", ["glitch"], 1.1, 0, ""),
    ("Fast Glitch 2.mp3", "glitch_2", ["glitch"], 1.1, 0, ""),
    ("Fast Glitch 3.mp3", "glitch_3", ["glitch"], 1.0, 0, ""),
    ("Fast Glitch 4.mp3", "glitch_4", ["glitch"], 1.0, 0, ""),
    ("Digital TV Glitch 3.mp3", "tv_glitch", ["glitch", "question"], 1.1, 0, ""),
    ("Typing on Keyboard - Sound - SR.mp3", "typing", ["question"], 1.5, 0, ""),
    ("UI Data Loading Sound Effect.mp3", "ui_loading", ["question"], 1.5, 0, ""),
    ("Cash Register (Kaching) - Sound Effect (HD).mp3", "kaching", ["win"], 1.8, 0, ""),
    ("Done Bell.mp3", "done_bell", ["win"], 1.8, 0, ""),
    ("Fire Burning - Sound - SR.mp3", "fire", ["win"], 1.5, 0, ""),
    ("Drumroll - Sound - SR.mp3", "drumroll", ["sus"], 2.5, 0, ""),
    ("NGTVST - Heartbeat 1.wav", "heartbeat", ["sus"], 2.0, 0, ""),
    ("NGTVST - Pulse.wav", "pulse", ["sus"], 2.0, 0, ""),
    ("Windows Startup - Sound - SR.mp3", "windows_startup", ["wait"], 2.5, 0, MEME),
    ("pop.mp3", "pop", ["pop"], 0.6, 0, ""),
    ("Shutter Click sound effect (no copyright ).mp3", "shutter_click", ["pop"], 0.9, 0, ""),
    ("pokemon ball sound.mp3", "pokemon_ball", ["pop"], 1.4, 0, MEME),
    ("swipes.mp3", "swipe", ["whoosh"], 0.8, 0, ""),
]


def import_owner(force: bool, old: dict) -> list:
    items = []
    if not os.path.isdir(OWNER_DIR):
        print(f"owner's pack not found ({OWNER_DIR}): only the downloaded sounds")
        return items
    for src, name, emotions, max_len, pre, note in OWNER:
        fname = f"own_{name}.mp3"
        raw = os.path.join(OWNER_DIR, src)
        if not os.path.isfile(raw):
            print(f"  ! missing in the owner's pack: {src}")
            continue
        if not force and fname in old:
            items.append(dict(old[fname], emotions=emotions, priority=0))
            continue
        try:
            info = prepare_sfx(raw, os.path.join(SFX_DIR, fname), max_len, pre)
        except Exception as e:
            print(f"  ! {src}: {e}")
            continue
        items.append({"file": fname, "emotions": emotions, "title": os.path.splitext(src)[0].strip(), **info,
                      "source": "owner's pack", "original": src, "licence": "owner's own library",
                      "attribution_required": False, "priority": 0, **({"note": note} if note else {})})
        print(f"  + {fname:34s} {info['duration']:.2f}s hit@{info['hit']:.2f}s  {emotions}")
    return items


def curl(url: str, out: str = None) -> bytes:
    cmd = ["curl", "-sSL", "--fail", "--retry", "2", "-A", "Mozilla/5.0 (sound-library fetch)", url]
    if out:
        cmd += ["-o", out]
    return subprocess.run(cmd, capture_output=True, check=True, timeout=180).stdout


def sfx_source(src: str, sid) -> tuple:
    """(download url, page url, licence) — Freesound licence checked on the sound page."""
    if src == "mixkit":
        return (f"https://assets.mixkit.co/active_storage/sfx/{sid}/{sid}.wav",
                f"https://mixkit.co/free-sound-effects/download/{sid}/", MIXKIT_SFX_LICENCE)
    user, num = sid.split("/")
    page = f"https://freesound.org/people/{user}/sounds/{num}/"
    html = curl(page).decode("utf-8", "replace")
    if "publicdomain/zero" not in html:
        raise RuntimeError(f"{page} is not CC0")
    m = re.search(r'https://cdn\.freesound\.org/previews/\d+/' + num + r'_\d+-(?:lq|hq)\.mp3', html)
    if not m:
        raise RuntimeError(f"no preview on {page}")
    return m.group(0).replace("-lq.mp3", "-hq.mp3"), page, CC0


def prepare_sfx(raw: str, out: str, max_len: float, pre: float = 0.0) -> dict:
    """Trim silence, keep at most `max_len` s (with `pre`: start that many seconds before the loudest part,
    for long risers), one common loudness, mp3. → {duration, hit}."""
    a = sound.load(raw)
    if a is None:
        raise RuntimeError("cannot decode")
    peak = np.abs(a).max() + 1e-9
    loud = np.nonzero(np.abs(a) > peak * 10 ** (-40 / 20))[0]  # trim silence below -40 dB of the peak
    a = a[max(0, loud[0] - int(0.005 * sound.SR)): loud[-1] + int(0.02 * sound.SR)]
    if pre:
        a = a[max(0, int((sound.hit_time(a) - pre) * sound.SR)):]
    if len(a) > max_len * sound.SR:
        a = a[: int(max_len * sound.SR)]
        fade = min(len(a), int(0.25 * sound.SR))
        a[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    end = min(len(a), int(0.01 * sound.SR))
    a[-end:] *= np.linspace(1, 0, end, dtype=np.float32)
    # common loudness: loudest 50 ms at -12 dBFS, peak ≤ -1 dBFS
    g = 10 ** (-12 / 20) / (sound.short_rms(a).max() + 1e-9)
    g = min(g, 10 ** (-1 / 20) / (np.abs(a).max() + 1e-9))
    a = (a * g).astype(np.float32)
    tmp = out + ".wav"
    sound.write_wav(tmp, a)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-c:a", "libmp3lame", "-q:a", "2", out], check=True)
    os.remove(tmp)
    return {"duration": round(len(a) / sound.SR, 3), "hit": sound.hit_time(a)}


def fetch_sfx(force: bool) -> None:
    os.makedirs(SFX_DIR, exist_ok=True)
    old = {i["file"]: i for i in sound._manifest(SFX_DIR)}
    items = import_owner(force, old)
    for name, emotions, src, sid, title, max_len in SFX:
        fname = f"{name}.mp3"
        out = os.path.join(SFX_DIR, fname)
        if not force and fname in old:
            items.append(dict(old[fname], emotions=emotions, priority=1))
            continue
        try:
            url, page, licence = sfx_source(src, sid)
            with tempfile.TemporaryDirectory() as tmp:
                raw = os.path.join(tmp, "raw" + os.path.splitext(url)[1])
                curl(url, raw)
                info = prepare_sfx(raw, out, max_len)
        except Exception as e:
            print(f"  ! {name}: {e}")
            continue
        items.append({"file": fname, "emotions": emotions, "title": title, **info,
                      "source": "Mixkit" if src == "mixkit" else "Freesound", "url": url, "page": page,
                      "licence": licence, "attribution_required": False, "priority": 1})
        print(f"  + {fname:34s} {info['duration']:.2f}s hit@{info['hit']:.2f}s  {emotions}")
    with open(os.path.join(SFX_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"about": "Chappie per-emotion sound effects. Rebuild: python tools/fetch_sfx.py",
                   "items": items}, f, indent=1, ensure_ascii=False)
    for f in os.listdir(SFX_DIR):  # files no longer in the lists
        if f.endswith(".mp3") and f not in {i["file"] for i in items}:
            os.remove(os.path.join(SFX_DIR, f))
    print(f"sfx_pack: {len(items)} sounds ({sum(1 for i in items if i['priority'] == 0)} from the owner's pack)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fetch Chappie's per-emotion sound-effect pack")
    ap.add_argument("--force", action="store_true", help="download every sound again")
    fetch_sfx(ap.parse_args().force)
