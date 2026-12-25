"""Fun layer (FUN_FX=on): screen effects, animated emoji stickers and an occasional reaction GIF.

Gemma reads the lines and picks a few moments; the effects are drawn by Remotion (motion/src/Fun.tsx) in the
same transparent layer as the UI cards, so this adds no extra encode. Stickers:
- animated emoji: Google Noto Animated Emoji (Lottie, CC BY 4.0), downloaded once into assets/stickers/noto
- reaction GIF: GIPHY search (needs GIPHY_API_KEY), at most one per short, only when the moment clearly calls
  for it; downloaded into assets/stickers/giphy
Each short is told which effects the last shorts used, and the same effect never runs twice in a row.
"""
import json
import os
from typing import Dict, List, Optional

from ..config import GIPHY_API_KEY, LOCAL_OUTPUT_DIR, MOTION_DIR

ASSETS = os.path.abspath(os.path.join(MOTION_DIR, "..", "assets"))
HISTORY = os.path.join(LOCAL_OUTPUT_DIR, "fun_history.json")

FX = {
    "impact": "manga impact lines + white flash (a hit, a kill, a shock, a loud reaction)",
    "glitch": "RGB glitch blocks (something breaks, error, lag, sudden confusion, 'ye kya hua')",
    "vhs": "old VHS tape look with REWIND (flashback, 'pehle', 'yaad hai', replaying what just happened)",
    "light-leak": "warm light leak sweep (sweet, cute, wholesome, love, 'meethi', 'aww')",
    "speed-lines": "anime speed lines from the edges (rush, chase, 'bhaag', 'jaldi', hype)",
}
FX_LEN = {"impact": 0.55, "glitch": 0.7, "vhs": 1.6, "light-leak": 1.4, "speed-lines": 1.2}
EMOJI = "😂🤣💀😱🔥😡🤔😍😭😎🤯👀💯😤🥶🤡😅😳🙄🤦👍😏🥺😬🫡🤌"
STICKER_LEN, GIF_LEN = 1.8, 2.2
LOTTIE_SIZE, GIF_MAX = 280, 380  # px on the 1080-wide short
MAX_STICKERS = 2  # per short, GIF included (user: fewer stickers, room for the cards)

PROMPT = """You are the editor of a vertical short from a gaming stream (Hindi/Hinglish streamer).
Below are the spoken lines with their start time in seconds (clip length {duration:.1f}s).

Add a little fun on top, only where the moment clearly calls for it (a joke, a fail, a shock, a win, a cute
line). Fewer, well-placed beats more. Nothing before {not_before:.1f}s or after {last:.1f}s.
- "fx": 0-2 screen effects, each a different one, from:
{fx_list}
- "stickers": 0-2 animated emoji stickers (one emoji each, from: {emoji}), only on a clear emotion in the words
  right then, matching that exact feeling (laugh 😂, fail 💀, shock 😱, win 🔥, anger 😡, thinking 🤔, cute 😍,
  sad 😭, flex 😎, mind blown 🤯, noticing 👀, nervous 😅, annoyed 🙄, facepalm 🤦, salute 🫡, chef's kiss 🤌, …).
  "why" = the exact words from the line that show it (copy them). Two stickers are two different emoji.
  Already on screen in this short as emoji bursts, so NOT these: {avoid}
{gif_rule}
Recently used in the last shorts (pick OTHER ones unless nothing else fits): {recent}
Keep every item at least 2.5 s from the others.

Lines:
{lines}

Return JSON: {{"fx": [{{"t": seconds, "fx": "impact"}}], "stickers": [{{"t": seconds, "emoji": "😂", "why": "exact words"}}]{gif_json}}}"""

GIF_RULE = """- "gif": 0 or 1 reaction GIF, ONLY for the single funniest / most meme-able moment, else leave it out.
  "query" is 2-4 English words for a GIPHY search of a reaction (e.g. "shocked cat", "facepalm", "mind blown")."""


def _history() -> List[Dict]:
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return json.load(f)[-4:]
    except (OSError, ValueError):
        return []


def _remember(used: Dict) -> None:
    try:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        with open(HISTORY, "w", encoding="utf-8") as f:
            json.dump((_history() + [used])[-4:], f, ensure_ascii=False)
    except OSError:
        pass


def _get(url: str, path: str, timeout: int = 30) -> bool:
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return True
    try:
        import requests

        r = requests.get(url, timeout=timeout)
        if r.status_code != 200 or not r.content:
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(r.content)
        os.replace(path + ".part", path)
        return True
    except Exception:
        return False


def emoji_lottie(emoji: str) -> str:
    """Animated Noto emoji (Lottie JSON) for one emoji, as a path under assets/ ("" when it can't be had)."""
    cp = "_".join(f"{ord(c):x}" for c in emoji if ord(c) not in (0xFE0F, 0x200D))
    rel = f"stickers/noto/{cp}.json"
    ok = _get(f"https://fonts.gstatic.com/s/e/notoemoji/latest/{cp}/lottie.json", os.path.join(ASSETS, rel))
    return rel if ok else ""


GIPHY_LOG = os.path.join(LOCAL_OUTPUT_DIR, "giphy_calls.json")
GIPHY_CACHE = os.path.join(LOCAL_OUTPUT_DIR, "giphy_cache.json")
GIPHY_PER_HOUR = 80  # the free key allows 100 calls an hour: keep a margin (other runs, retries)


def _giphy_search(kind: str, query: str) -> List[Dict]:
    """One GIPHY search, cached per (kind, query) and counted: never more than GIPHY_PER_HOUR calls in any
    hour, across all runs (the count is kept in a file). Over the limit → [] (the short uses Noto emoji)."""
    import time

    import requests

    key = f"{kind}:{query.lower()}"
    try:
        with open(GIPHY_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    if key in cache:
        return cache[key]
    now = time.time()
    try:
        with open(GIPHY_LOG, encoding="utf-8") as f:
            calls = [t for t in json.load(f) if now - t < 3600]
    except (OSError, ValueError):
        calls = []
    if len(calls) >= GIPHY_PER_HOUR:
        print(f"[fun] GIPHY: {len(calls)} calls in the last hour, skipping (limit {GIPHY_PER_HOUR})", flush=True)
        return []
    calls.append(now)
    try:
        os.makedirs(LOCAL_OUTPUT_DIR, exist_ok=True)
        with open(GIPHY_LOG, "w", encoding="utf-8") as f:
            json.dump(calls, f)
    except OSError:
        pass
    try:
        r = requests.get(f"https://api.giphy.com/v1/{kind}/search", timeout=20, params={
            "api_key": GIPHY_API_KEY, "q": query, "limit": 8, "rating": "pg-13", "lang": "en"})
        if r.status_code == 429:
            print("[fun] GIPHY: rate limit reached, skipping", flush=True)
            return []
        data = r.json().get("data", []) if r.status_code == 200 else []
    except Exception as e:
        print(f"[fun] giphy {kind} search failed: {str(e)[:120]}", flush=True)
        return []
    slim = [{"id": g.get("id"), "img": (g.get("images") or {}).get("fixed_height") or {}} for g in data]
    cache[key] = slim
    try:
        with open(GIPHY_CACHE, "w", encoding="utf-8") as f:
            json.dump(dict(list(cache.items())[-300:]), f)
    except OSError:
        pass
    return slim


def giphy(query: str, avoid: List[str]) -> Optional[Dict]:
    """First good GIPHY result for a reaction search, downloaded; None without a key or a result.
    Stickers first (transparent, sit on the video like a cut-out), a normal GIF only when no sticker fits."""
    if not GIPHY_API_KEY or not query:
        return None
    for kind in ("stickers", "gifs"):
        for g in _giphy_search(kind, query):
            img = g.get("img") or {}
            if not img.get("url") or g.get("id") in avoid:
                continue
            rel = f"stickers/giphy/{g['id']}.gif"
            if _get(img["url"], os.path.join(ASSETS, rel)):
                return {"src": rel, "id": g["id"], "cut": kind == "stickers",
                        "w": int(img.get("width") or 200), "h": int(img.get("height") or 200)}
    return None


PAD = 36  # px kept free around every sticker (tilt, slap-in overshoot, glow)
CARD_BOX = {  # gaming fallbacks in motion/src/Cards.tsx: (left, top offset, width, height, anchor)
    "info": (44, 120, 880, 200, "game"), "list": (1080 - 44 - 720, 120, 720, 460, "game"),
    "sticker": (1080 - 50 - 640, -70, 640, 170, "game"), "tag": (60, 110, 960, 130, "caption"),
    "comment": (60, 110, 960, 140, "caption"),
}


def _occupied(layout: Dict, cards: List[Dict], spans: List[tuple]) -> List[tuple]:
    """Everything else on screen as (t0, t1, x0, y0, x1, y1), from the same numbers the Remotion layer uses."""
    W, H = layout.get("width", 1080), layout.get("height", 1920)
    gt, gh, cy = layout.get("gameTop", 0), layout.get("gameHeight", H), layout.get("captionY", int(H * 0.77))
    ky = layout.get("keywordY") or gt + gh * 0.16
    occ = [(-1.0, 1e9, 0, cy - 175, W, cy + 75, "captions")]  # karaoke captions: always
    for k in layout.get("keywords", []):  # big word, centred, 1.1 s (font size as in Overlay.tsx KeywordPop)
        n = len(str(k.get("text", "")))
        size = min(160, int(W * 0.86 / max(4, n * 0.55)))
        v = k.get("variant") or "spring"
        # slam dust / stamp ink / glitch split reach past the word; stamp ink also above and below it
        side = 85 if v in ("slam", "stamp", "glitch") else 40
        vert = 80 if v == "stamp" else 30
        half = (n * 0.55 * size) / 2 + side
        occ.append((k["t"], k["t"] + 1.1, W / 2 - half, ky - vert, W / 2 + half, ky + size * 1.1 + vert, "keyword"))
    full = gh > H * 0.9
    for i, e in enumerate(layout.get("emojis", [])):  # big emoji at the captions + small ones floating up, 1.4 s
        if full:
            x0 = 0 if i % 2 == 0 else W * 0.74
            occ.append((e["t"], e["t"] + 1.4, x0, cy - 760, x0 + W * 0.26, cy, "emoji burst"))
        else:
            occ.append((e["t"], e["t"] + 1.4, W * 0.08, cy - 760, W * 0.92, cy, "emoji burst"))
    for i, m in enumerate(layout.get("marks", [])):  # three big ? / ! beside the action, 1.3 s
        side = -1 if i % 2 else 1
        for fx, fy, size in ((0.17, 0.42, 250), (0.83, 0.30, 190), (0.74, 0.62, 140)):
            x = W * (fx if side > 0 else 1 - fx)
            y = gt + gh * fy
            occ.append((m["t"], m["t"] + 1.3, x - size * 0.45, y - size * 0.6 - 50, x + size * 0.45, y + size * 0.6,
                        "?/! marks"))
    for c in cards:
        x, dy, w, h, anchor = CARD_BOX.get(c.get("kind"), (44, 120, 900, 300, "game"))
        y = (gt if anchor == "game" else cy) + dy
        occ.append((c["t"], c["t"] + c.get("d", 2.5), x, y, x + w, y + h, "card"))
    for a, b in spans:  # face effects: on the webcam (stack layout: above the gameplay), else the whole frame
        occ.append((a, b, 0, 0, W, gt, "face effect") if not full else (a, b, 0, 0, W, H, "face effect"))
    return occ


def _spot(t: float, d: float, w: int, h: int, layout: Dict, occ: List[tuple], prefer_right: bool,
          blockers: Optional[set] = None) -> Optional[Dict]:
    """Free place for a w x h sticker on screen from t to t+d, or None. Sides of the gameplay band first
    (top to bottom, above the captions, every 40 px), then below the captions; smaller (75 %, 60 %) if
    nothing fits. What stood in the way goes into `blockers`."""
    W, H = layout.get("width", 1080), layout.get("height", 1920)
    gt, gh, cy = layout.get("gameTop", 0), layout.get("gameHeight", H), layout.get("captionY", int(H * 0.77))
    live = [o for o in occ if o[0] < t + d + 0.2 and o[1] > t - 0.2]
    for scale in (1.0, 0.75, 0.6):
        sw, sh = int(w * scale), int(h * scale)
        ys = list(range(int(gt + 40), int(cy - 175 - PAD - sh) + 1, 40)) + [cy - 175 - PAD - sh, cy + 75 + PAD]
        for y in ys:
            if y < gt + 20 or y + sh > H - 260:
                continue
            for right in ((True, False) if prefer_right else (False, True)):
                x = W - 50 - sw if right else 50
                box = (x - PAD, y - PAD, x + sw + PAD, y + sh + PAD)
                hit = [o for o in live if not (box[2] <= o[2] or box[0] >= o[4] or box[3] <= o[3] or box[1] >= o[5])]
                if not hit:
                    return {"x": int(x), "y": int(y), "size": sw}
                if blockers is not None:
                    blockers.update(o[6] if len(o) > 6 else "other" for o in hit)
    return None


def plan(words: List[Dict], duration: float, not_before: float, busy: List[float], end_card: float = 2.4,
         layout: Optional[Dict] = None, cards: Optional[List[Dict]] = None,
         spans: Optional[List[tuple]] = None, avoid: Optional[List[str]] = None,
         keep_clear: Optional[List[tuple]] = None) -> Dict:
    """{"fx": [{t, fx, d}], "stickers": [{t, d, kind, src, w, h, x, y, size}]} — empty lists when nothing fits.
    With `layout` (the overlay props: captions, keywords, emoji bursts, marks), `cards` and `spans` (face
    effects), every sticker gets a screen place where it touches nothing else. `keep_clear`: more areas
    in the form of _occupied (talking head: the face, b-roll)."""
    from .llm import call_local_llm
    from .motion import _lines, grounded, history as emoji_history

    out: Dict[str, List[Dict]] = {"fx": [], "stickers": []}
    last = duration - end_card - 0.6
    if not words or last <= not_before + 1:
        return out
    hist = _history()
    recent_fx = [f for h in hist for f in h.get("fx", [])]
    recent = ", ".join(dict.fromkeys(recent_fx + [e for h in hist for e in h.get("emoji", [])] + emoji_history()
                                     + [q for h in hist for q in h.get("gif", [])])) or "nothing yet"
    prompt = PROMPT.format(
        duration=duration, not_before=not_before, last=last, lines=_lines(words), emoji=" ".join(EMOJI),
        fx_list="\n".join(f'  "{k}": {v}' for k, v in FX.items()), recent=recent, avoid=" ".join(avoid or []) or "none",
        gif_rule=GIF_RULE if GIPHY_API_KEY else "", gif_json=', "gif": {"t": seconds, "query": "..."}' if GIPHY_API_KEY else "")
    try:
        data = json.loads(call_local_llm(prompt))
    except Exception as e:
        print(f"[fun] plan failed: {str(e)[:120]}", flush=True)
        return out

    # this layer's own items: screen effects 2.5 s apart, stickers 2.5 s apart; a sticker and a screen
    # effect (a half-second flash) only need 1 s
    fx_at: List[float] = []
    taken: List[float] = []  # sticker times
    last_short = set(hist[-1].get("fx", [])) if hist else set()
    occ = _occupied(layout, cards or [], spans or []) + list(keep_clear or []) if layout else None

    def free(t) -> Optional[float]:
        try:
            t = float(t)
        except (TypeError, ValueError):
            return None
        # other layers (cards, face effects) only need a little room: they sit elsewhere on screen.
        # A clash moves the item a little (nearest free time within 1.5 s) instead of dropping it.
        for shift in (0.0, -0.5, 0.5, -1.0, 1.0, -1.5, 1.5):
            c = t + shift
            if not_before <= c <= last and all(abs(c - x) >= 2.5 for x in fx_at) \
                    and all(abs(c - x) >= 1.0 for x in busy + taken):
                return round(c, 2)
        return None

    shifts = [0.0] + [s * k * 0.25 for k in range(1, 9) for s in (1, -1)]

    def place(t, d: float, w: int, h: int, why: List[str]) -> Optional[tuple]:
        """(time, screen spot) for a sticker: the asked time or the nearest one (within 2 s, later first)
        where it has a free place on screen. Without a layout: the time rule only. When nothing fits,
        `why` gets the reasons."""
        try:
            t = float(t)
        except (TypeError, ValueError):
            why.append("bad time")
            return None
        timing, blockers = set(), set()
        for shift in shifts:
            c = round(t + shift, 2)
            if not (not_before <= c <= last - d + 1.0):
                timing.add("outside the short (hook / end card)")
                continue
            if any(abs(c - x) < 2.5 for x in taken):
                timing.add("next to the other sticker")
                continue
            if any(abs(c - x) < 1.0 for x in fx_at):
                timing.add("on a screen effect")
                continue
            if occ is None:
                if all(abs(c - x) >= 1.0 for x in busy):
                    return c, {}
                timing.add("on a face effect")
                continue
            spot = _spot(c, d, w, h, layout, occ, prefer_right=len(out["stickers"]) % 2 == 0, blockers=blockers)
            if spot:
                return c, spot
        why.extend(sorted(timing) + [f"screen taken by {', '.join(sorted(blockers))}"] if blockers else sorted(timing))
        return None

    def keep(s: Dict) -> None:
        out["stickers"].append(s)
        taken.append(s["t"])
        if occ is not None and "x" in s:  # later stickers keep clear of this one too
            sh = int(s["size"] * (s.get("h") or 1) / (s.get("w") or 1)) if s["kind"] == "gif" else s["size"]
            occ.append((s["t"], s["t"] + s["d"], s["x"], s["y"], s["x"] + s["size"], s["y"] + sh, "sticker"))

    for item in data.get("fx") or []:
        kind, t = str(item.get("fx") or "").strip().lower(), free(item.get("t"))
        # never the same effect twice in a short, nor one the previous short just used
        if kind in FX and t is not None and kind not in last_short and all(f["fx"] != kind for f in out["fx"]):
            out["fx"].append({"t": t, "fx": kind, "d": FX_LEN[kind]})
            fx_at.append(t)
        else:
            why = ("unknown effect" if kind not in FX else "no free time" if t is None else
                   "used in the last short" if kind in last_short else "already used")
            print(f"[fun] dropped {kind or '?'}@{item.get('t')}: {why}", flush=True)
        if len(out["fx"]) >= 2:
            break
    # the reaction GIF is for the single funniest moment: it gets its place before the emoji stickers
    gif = data.get("gif") if isinstance(data.get("gif"), dict) else None
    if gif and GIPHY_API_KEY:
        query = " ".join(str(gif.get("query") or "").split()[:4])
        got = giphy(query, [i for h in hist for i in h.get("gif_ids", [])])
        if got:
            gw = GIF_MAX if got["w"] >= got["h"] else int(GIF_MAX * got["w"] / got["h"])  # longest side GIF_MAX
            why: List[str] = []
            where = place(gif.get("t"), GIF_LEN, gw, int(gw * got["h"] / got["w"]), why)
            if where:
                keep({"t": where[0], "d": GIF_LEN, "kind": "gif", "label": query, **got, **where[1]})
            else:
                print(f"[fun] dropped gif '{query}'@{gif.get('t')}: {'; '.join(why) or 'no free place'}", flush=True)
        else:
            print(f"[fun] dropped gif '{query}': nothing found", flush=True)
    for item in data.get("stickers") or []:
        emo = str(item.get("emoji") or "").replace("️", "").strip()
        if not (emo and emo in EMOJI) or len(out["stickers"]) >= MAX_STICKERS:
            continue
        # the sticker must fit what is said right then, and not repeat a burst or another sticker
        at = grounded(words, item.get("t"), item.get("why"))
        if at is None or emo in (avoid or []) or any(s.get("label") == emo for s in out["stickers"]):
            print(f"[fun] dropped {emo}@{item.get('t')}: "
                  f"{'words do not match the moment' if at is None else 'same emoji already in this short'}"
                  f" (why: {str(item.get('why') or '')[:40]!r})", flush=True)
            continue
        why = []
        where = place(at, STICKER_LEN, LOTTIE_SIZE, LOTTIE_SIZE, why)
        src = emoji_lottie(emo) if where else None
        if src:
            keep({"t": where[0], "d": STICKER_LEN, "kind": "lottie", "src": src, "label": emo, **where[1]})
        elif not where:
            print(f"[fun] dropped {emo}@{item.get('t')}: {'; '.join(why) or 'no free place'}", flush=True)
    out["stickers"].sort(key=lambda s: s["t"])
    print(f"[fun] Gemma: {len(data.get('fx') or [])} fx, {len(data.get('stickers') or [])} stickers"
          f"{', gif' if data.get('gif') else ''} -> kept {len(out['fx'])} fx, {len(out['stickers'])} stickers", flush=True)
    _remember({"fx": [f["fx"] for f in out["fx"]],
               "emoji": [s["label"] for s in out["stickers"] if s["kind"] == "lottie"],
               "gif": [s["label"] for s in out["stickers"] if s["kind"] == "gif"],
               "gif_ids": [s["id"] for s in out["stickers"] if s["kind"] == "gif"]})
    return out
