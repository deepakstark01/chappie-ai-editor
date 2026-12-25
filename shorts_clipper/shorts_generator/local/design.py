"""Designs the model writes itself, as HTML + Tailwind on a 360 x 640 page: no templates.

`parse` turns the HTML into a plain tree and lets only harmless things through (no scripts, links or handlers); Html.tsx
draws the tree and moves it. What moves, and on which spoken word, is said in data- attributes."""
import re
from html.parser import HTMLParser
from typing import Callable, Dict, List, Optional

TAGS = {"div", "span", "p", "h1", "h2", "h3", "b", "i", "strong", "em", "button", "ul", "li", "section", "header", "footer", "main", "label",
        "svg", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "g", "obj", "icon", "br"}
SVG_ATTR = {"d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "x2", "y1", "y2", "points", "fill", "stroke", "viewbox", "width", "height", "transform", "opacity",
            "stroke-width", "stroke-linecap", "stroke-linejoin", "fill-opacity", "stroke-opacity", "preserveaspectratio"}
CAMEL = {"viewbox": "viewBox", "preserveaspectratio": "preserveAspectRatio"}
VOID = {"br", "icon", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "obj"}
ENTERS = ("rise", "drop", "left", "right", "zoom", "slam", "flip", "turn", "blur")
LOOPS = ("float", "shake", "pulse", "tilt", "spin", "glitch")


def icon_name(wanted: str) -> Optional[str]:
    """A real Lucide icon for the name the model wrote."""
    import difflib
    import json
    import os

    global _ICONS
    if not _ICONS:
        with open(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "objects3d", "icons.json"), encoding="utf-8") as f:
            _ICONS = json.load(f)
    w = re.sub(r"[^a-z0-9]+", "-", wanted.lower()).strip("-")
    if w in _ICONS:
        return w
    near = difflib.get_close_matches(w, _ICONS, 1, 0.75)
    return near[0] if near else next((x for x in _ICONS if w and x.startswith(w.split("-")[0])), None)


_ICONS: List[str] = []


def _camel(name: str) -> str:
    return CAMEL.get(name) or re.sub(r"-(\w)", lambda m: m.group(1).upper(), name)


class _Tree(HTMLParser):
    def __init__(self, at: Callable[[int], float], picture: Callable[[str, str], Optional[str]]):
        super().__init__(convert_charrefs=True)
        self.root: Dict = {"tag": "div", "cls": "relative w-full h-full", "kids": []}
        self.stack, self.at, self.picture, self.skip = [self.root], at, picture, 0
        self.pictures = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "title"):
            self.skip += 1
            return
        if tag not in TAGS or self.skip:
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        n: Dict = {"tag": tag, "kids": []}
        born = max([x["t"] for x in self.stack if "t" in x] or [0.0])  # nothing inside a box moves before the box is there
        cls = " ".join(c for c in a.get("class", "").split() if "url(" not in c and not re.match(r"(\w+:)*(animate|transition|duration|delay|hidden$|invisible$)", c))
        if tag in ("div", "p", "h1", "h2", "h3") and re.search(r"(^| )flex( |$)", cls) and "flex-col" not in cls and "gap-" not in cls and "space-x" not in cls \
                and "justify-between" not in cls:
            cls += " gap-2"
        # letters that touch, and labels nobody can read on a phone
        cls = " ".join("text-sm" if c == "text-xs" or (re.fullmatch(r"text-\[(\d+)px\]", c) and int(re.search(r"\d+", c).group()) < 13) else c
                       for c in cls.split() if not re.match(r"-?tracking-(tight|tighter|\[-)|-tracking", c))
        if cls:
            n["cls"] = cls
        style = {}
        for part in a.get("style", "").split(";"):
            k, sep, v = part.partition(":")
            k = k.strip().lower()
            if sep and re.fullmatch(r"[a-z-]+", k) and not re.search(r"url\(|expression|javascript|@", v, re.I) and not k.startswith(("animation", "transition")):
                style[_camel(k)] = v.strip()
        if style:
            n["style"] = style
        if tag == "icon":
            name = icon_name(a.get("name", ""))
            if not name:
                return
            n["attrs"] = {"name": name}
        elif tag == "obj":
            file = self.picture(a.get("name", ""), a.get("look", "3d"))
            if not file:
                return
            self.pictures += 1
            n.update(tag="img", attrs={"src": file})
        else:
            at = {_camel(k): v for k, v in a.items() if k in SVG_ATTR and "url(" not in v}
            if at and tag not in ("div", "span"):
                n["attrs"] = at
        if re.fullmatch(r"-?\d+", a.get("data-word", "")):
            n["t"] = self.at(int(a["data-word"]))
            n["enter"] = a.get("data-in") if a.get("data-in") in ENTERS else "rise"
        if a.get("data-loop") in LOOPS:
            n["loop"] = a["data-loop"]
        m = re.fullmatch(r"\s*(-?[\d.]+)\s*[,:]\s*(-?[\d.]+)\s*(?:[,:](.*))?", a.get("data-count", ""))
        if m:
            n["count"] = [float(m.group(1)), float(m.group(2)), "", ""]
            n["from"] = born + 0.25
        for flag in ("type", "draw", "grow"):
            if f"data-{flag}" in a:
                n[flag] = True
                n["from"] = max(born, n.get("t", 0.0)) + 0.2
        if re.fullmatch(r"\d+", a.get("data-click", "")):
            n["click"] = self.at(int(a["data-click"])) + 0.5
        if "data-back" in a:
            n.setdefault("attrs", {})["data-back"] = "1"
        self.stack[-1]["kids"].append(n)
        if tag not in VOID:
            self.stack.append(dict(n, _node=n, _tag=tag))
            self.stack[-1]["kids"] = n["kids"]

    def handle_startendtag(self, tag, attrs):
        depth = len(self.stack)
        self.handle_starttag(tag, attrs)
        del self.stack[depth:]

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "title"):
            self.skip = max(0, self.skip - 1)
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].get("_tag") == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.skip:
            return
        if not data.strip():
            top = self.stack[-1]
            if top["kids"] and top["kids"][-1]["tag"] in ("span", "b", "i", "strong", "em") and data and not re.search(r"\b(flex|grid)\b", top.get("cls", "")):
                top["kids"].append({"tag": "span", "text": " ", "style": {"whiteSpace": "pre"}})  # the gap between two words
            return
        text = re.sub(r"\s+", " ", data)
        owner = self.stack[-1].get("_node", self.root)
        if owner.get("count") and re.search(r"\d", text):
            m = re.search(r"-?[\d,.]*\d", text)
            owner["count"][2:] = [text[:m.start()], text[m.end():]]
        elif not owner["kids"] and "text" not in owner:
            owner["text"] = text
        else:
            owner["kids"].append({"tag": "span", "text": text})


def parse(html: str, at: Callable[[int], float], picture: Callable[[str, str], Optional[str]]) -> Optional[Dict]:
    m = re.search(r"```\w*\n(.*?)```", html, re.S)
    p = _Tree(at, picture)
    p.feed(m.group(1) if m else html)
    p.close()
    for n in p.root["kids"]:  # the page itself cuts off; a clipping outer box would hide what is made to fit
        n["cls"] = " ".join(c for c in n.get("cls", "").split() if not c.startswith("overflow-"))
        for k in n["kids"]:  # plain layers over the whole page are background: they stay full size when the rest is made to fit
            if re.search(r"(^| )inset-0( |$)", k.get("cls", "")) and not texts(k) and "'img'" not in str(k) and "'svg'" not in str(k) and "t" not in k:
                k.setdefault("attrs", {})["data-back"] = "1"
    return p.root if p.root["kids"] else None


def texts(n: Dict) -> List[str]:
    return ([n["text"]] if n.get("text") else []) + [x for k in n.get("kids", []) for x in texts(k)]


def classes(n: Dict) -> List[str]:
    return n.get("cls", "").split() + [x for k in n.get("kids", []) for x in classes(k)]


# ---------------------------------------------------------------- the model as designer
FONTS = "Anton, Bebas Neue, Archivo Black, Montserrat, Poppins, Outfit, Sora, Space Grotesk, Inter Tight, Bangers, Luckiest Guy, Permanent Marker"
PANEL = 250  # height of the graphics above the speaker in "split" (page pixels)
SURFACE = {
    "full": """- Fill the page: a rich background on the outer div (absolute inset-0, gradient; glow shapes with blur-3xl marked data-back), ONE clear hero in the
  middle, 60 to 85 percent of the width, and one short line of big text.""",
    "over": """- The page is TRANSPARENT: behind it the speaker is seen dark and blurred. No background on the outer div. ONE clear hero in the middle, 65 to 90 percent
  of the width, and one short line of big text.""",
    "split": """- The page is only {h} px high and 360 px wide: the upper part of the screen, the speaker talks below it. Fill it with a rich background to every edge
  (absolute inset-0). Build it WIDE: the hero on one side, the big words (text-4xl to text-5xl) on the other, or one wide thing across. Everything lies between
  y 26 and {low} px, nothing below.""",
    "wide_full": """- Fill the wide page: a rich background on the outer div (absolute inset-0, gradient; glow shapes with blur-3xl marked data-back). The hero on one side
  or in the middle, the big words beside or under it. Everything between y 20 and 335, x 24 and 616.""",
    "wide_over": """- The page is TRANSPARENT: behind it the speaker is seen dark and blurred. No background on the outer div. ONE hero and one short line of big text, side by side
  or one under the other, between y 30 and 330.""",
    "side": """- The page is TRANSPARENT and the speaker stays clearly visible on the right. Everything lies in the LEFT part only: x 24 to 235, y 50 to 310, nothing else
  anywhere. No page background. Small and elegant: one object or icon (at most w-28) and one or two short lines (text-3xl to text-4xl), or a short list or tag.
  White or bright text with a strong dark shadow.""",
    "words": """- The page is TRANSPARENT, the speaker stays visible. Only the spoken words as moving typography, in the lower part: y 245 to 335, centred, at most 420 px wide.
  No objects, no panels. Contrast of sizes and fonts (text-2xl beside text-5xl), one word in the accent colour, each word its own data-word, strong dark shadow.""",
}
PAGE = """You are a senior motion designer making premium graphics for a vertical short video. Design ONE moment as HTML with Tailwind CSS classes on a page
of 360 x {page_h} px.

Spoken words with numbers: {words}
What to show: {idea}
Hero and helpers, as <obj>: {things}. The hero is large (at least half the height of the page), the helpers clearly smaller.
Your colours for this moment: background {bg}, accent {accent}, text {ink}. Font for the big words: {font}. Use exactly these.
Words on the screen: {screen}
{ref}
Labels you already used elsewhere, never use them again: {used}

How it moves (attributes on any element):
- data-word="N": the element appears when word N is spoken. data-in="rise|drop|left|right|zoom|slam|flip|turn|blur" = how it arrives.
- data-loop="float|shake|pulse|tilt|spin|glitch" = what it keeps doing. The hero always has one, so the picture never stands still.
- data-count="0,100" on an element whose text is the final number: it counts up. Only for numbers that are spoken.
- data-type on an element with text: typed letter by letter. data-draw on an svg path or line: it draws itself. data-grow on a bar: it grows from the bottom.
- data-click="N" on a button: a mouse cursor comes and clicks it at word N.
3D objects, the best way to show a thing: <obj name="Laptop" class="w-40 h-40"></obj>. Names: {names}
Line icons, for buttons, rows and signs: <icon name="shield-alert" class="w-10 h-10 text-red-500"></icon> (any Lucide icon name).

Design rules:
{surface}
- Choose what explains the words best: an app or browser screen, a phone, a chat, a graph that rises, a warning, a big 3D object, a comparison of two sides, a map,
  a list that fills. Not always a card.
- NEVER draw a thing (a lock, a wall, a person, a folder, a shelf, a computer) out of boxes or svg shapes: take a 3D object or a line icon. A cross is <icon name="x">, a tick
  <icon name="check">. Own svg only for a graph line. The hero carries no data-word: it is there at once; words and helpers come in on their words.
- Big words stand on the plain background, never on an object, a line or another text.
- Look expensive: depth, soft shadows, one accent colour plus neutrals, strong contrast, generous spacing. Real interface details where you show a screen.
- Big text: text-5xl to text-7xl, font-black, tight; casual Hinglish in Roman letters, taken from the spoken words, at most 5 words, the strong ones only. No other
  long text. NEVER invent facts, numbers, percentages, prices or names that are not spoken.
- Besides the big words at most three small labels, in casual Hinglish, true to what the speaker says and never the opposite of it. No English slogans.
- Every word must fit inside its box or circle with room around it. Nothing may lie over a text. Small labels at least text-sm, in casual Hinglish, with a meaning;
  no filler like SYSTEM_ERROR, no fake code.
- The hero is big and in the picture from the first moment; no large empty areas.
- Fonts with style="font-family:...": {fonts}.
- No scripts, no images, no css animations.
Return only the HTML."""
CAPTION = """You design the CAPTION style of a vertical talking video with Tailwind CSS, page 360 px wide, over a real video ({seen}).
Mood: {mood}.{ref}
A caption is 2 to 4 words, one of them the strong word. Give this video its OWN look: premium, readable at a glance, not childish. The strong word contrasts by size and
by one idea: gradient text (bg-gradient-to-r .. bg-clip-text text-transparent), an outline, a coloured marker shape behind the word, an underline, a tilt, another
font, letter spacing, a glow.
It lies on the speaker's clothes, average colour {under}: use colours that stand out from it strongly (very light or vivid ones on a dark or middle colour). No coloured
glow, no shade darker than 400.
Styles already used, do something else: {before}
Return JSON: {{"layout": "row" (all words in one flowing line) or "stack" (strong word on its own line),
"strong": "tailwind classes, with text-4xl or text-5xl", "other": "tailwind classes, with text-lg to text-2xl", "strong_font": "", "other_font": "",
"strong_in": "rise|drop|left|right|zoom|slam|flip|blur", "other_in": "", "uppercase": true}}
Fonts: {fonts}; italic only: Kanit, Instrument Serif, Playfair Display (add the class italic)."""
KNOWN = {"anton": "Anton", "bebas neue": "Bebas Neue", "archivo black": "Archivo Black", "montserrat": "Montserrat", "poppins": "Poppins", "outfit": "Outfit", "sora": "Sora",
         "space grotesk": "Space Grotesk", "inter tight": "Inter Tight", "bangers": "Bangers", "luckiest guy": "Luckiest Guy", "permanent marker": "Permanent Marker",
         "kanit": "Kanit", "instrument serif": "Instrument Serif", "playfair display": "Playfair Display", "baloo 2": "Baloo 2"}
ITALIC = {"Kanit", "Instrument Serif", "Playfair Display"}


def write(prompt: str, temperature: float = 0.7) -> str:
    """Free text from the local model (llm.py always asks for JSON)."""
    import requests

    from ..config import OLLAMA_BASE_URL, OLLAMA_MODEL

    r = requests.post(OLLAMA_BASE_URL.rstrip("/") + "/api/chat", timeout=240, json={
        "model": OLLAMA_MODEL, "stream": False, "think": False, "options": {"temperature": temperature, "num_predict": 5000},
        "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    return r.json()["message"]["content"]


def honest(n: Dict, spoken: str) -> None:
    """Numbers nobody said go: a counted one becomes empty, "120GB" leaves its text (a clock like 9:41 may stay)."""
    said = set(re.findall(r"\d+", spoken))
    if n.get("count") and str(int(n["count"][1])) not in said:
        n.pop("count")
        n["text"] = ""
    if n.get("text"):
        n["text"] = re.sub(r"[₹$€]?\d[\d,.:]*\s?(%|[KMG]B|[KkMm]\b|\+)?", lambda m: m.group(0) if re.sub(r"\D", "", m.group(0)) in said or re.fullmatch(r"\d{1,2}:\d\d", m.group(0).strip())
                           else "", n["text"])
    for k in n.get("kids", []):
        honest(k, spoken)


def crude(n: Dict) -> None:
    """Things the model builds out of thick rotated frames or filled svg shapes look broken: they go. Lines that draw themselves stay."""
    def bad(k) -> bool:
        c = k.get("cls", "")
        if texts(k) or "'img'" in str(k) or "'icon'" in str(k):
            return False
        if re.search(r"rotate-(\[?-?(4|13)5|12)", c) and re.search(r"border-(8|\[\d\d)|h-(2|3|4|6|8|10|12)\b|w-(2|3|4|6|8|10|12)\b", c):
            return True
        return k["tag"] == "svg" and "'draw'" not in str(k) and not re.search(r"(^| )[wh]-(3|4|5|6|7|8|10|12)( |$)", c)
    n["kids"] = [k for k in n.get("kids", []) if not bad(k)]
    for k in n["kids"]:
        crude(k)


def bare_back(n: Dict) -> None:
    """For a transparent page: no background on the outer box, no glow shapes."""
    def cover(x, deep):  # layers over the whole page inside it
        for k in x.get("kids", []):
            c = k.get("cls", "")
            if re.search(r"(^| )(inset-0|h-full|h-screen|h-\[640px\])( |$)", c) and deep < 4 and (re.search(r"(^| )inset-0( |$)", c) or re.search(r"(^| )(w-full|w-\[360px\])( |$)", c)):
                k["cls"] = " ".join(y for y in c.split() if not re.match(r"(bg-(?!clip)|from-|via-|to-|backdrop-)", y))
                for s in ("background", "backgroundColor", "backgroundImage"):
                    k.get("style", {}).pop(s, None)
                cover(k, deep + 1)
    cover(n, 0)
    for k in n["kids"]:
        k["cls"] = " ".join(c for c in k.get("cls", "").split() if not re.match(r"(bg-|from-|via-|to-)", c))
        k.get("style", {}).pop("background", None)
        k.get("style", {}).pop("backgroundColor", None)
        k["kids"] = [c for c in k.get("kids", []) if not (c.get("attrs") or {}).get("data-back")]


def summary(n: Dict) -> str:
    cl = classes(n)
    col = [c for c in cl if re.match(r"(from|to|via|bg)-[a-z]+-\d+", c)]
    pics = []

    def walk(x):
        if x["tag"] == "img":
            pics.append(re.sub(r"big_|_3d\.png", "", x["attrs"]["src"]))
        for k in x.get("kids", []):
            walk(k)
    walk(n)
    return f"colours {' '.join(list(dict.fromkeys(col))[:5])}; objects {', '.join(pics) or 'none'}; words {' '.join(texts(n))[:70]}"


BOARD = """You are the art director of a short talking video. Its words: {text}
Seen in the video: {seen}
{ref}
These moments get their own full-screen graphics:
{list}

Plan them TOGETHER like a storyboard, so that every moment surprises and still all belong to one film.
- "picture": what is seen, very concrete, and what HAPPENS in it, tied to the words. Every moment another kind of picture; never the same kind twice. Think of:
  an app store page, a browser with a mouse cursor, a chat, a phone call, a pop-up storm, a rising graph, a meter, a map, a folder that opens, a price tag, a split
  screen of two sides, a scanner, a lock, a trophy, a calendar, a newspaper, one gigantic word that breaks, a drawing - or something better of your own.
- "background", "accent", "ink": hex colours. The backgrounds differ clearly from moment to moment: light ones, strong saturated ones and dark ones mixed, at most
  a third dark. "ink" is easy to read on "background".
- "font": one of {fonts}. Two for the whole video, that fit its mood (comic fonts only for fun videos). The last videos had {fonts_before}: take others.
- The pictures are built from interface elements, simple drawn shapes and 3D icons of everyday objects: no photos, no real logos, no film effects,
  no people, figures or silhouettes.
- "words": 1 to 4 words written big on the screen, taken ONLY from the words spoken in THIS moment, never from another one; they make sense alone.
- "objects": the 1 to 3 things that ARE the picture, everyday objects that exist as 3D icons: {names}. The first is the hero. Other things in every moment.
Return JSON: {{"moments": [{{"n": 0, "picture": "", "objects": [""], "background": "#", "accent": "#", "ink": "#", "font": "", "words": ""}}]}}"""
FIX = """

You wrote this HTML for the moment:
{html}

It was drawn and checked. These things are wrong:
{faults}
Correct them, change the layout where needed, keep what is good. Return only the complete corrected HTML."""


def lum(colour: str) -> float:
    v = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contrast(a: float, b: float) -> float:
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _near(a: str, b: str) -> bool:
    return sum(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5)) < 90


def own_words(wish: str, spoken: List[str]) -> str:
    """The wished words that are really spoken in this moment, else its longest words in their order."""
    import difflib

    bare = lambda x: re.sub(r"\W", "", x).lower()  # noqa: E731
    keep = [w for w in wish.split() if any(difflib.SequenceMatcher(None, bare(w), bare(x)).ratio() >= 0.8 or (bare(w).isdigit() and bare(w) in bare(x)) for x in spoken) and bare(w)]
    if not any(len(bare(w)) > 2 for w in keep):
        big = sorted(spoken, key=lambda x: -len(bare(x)))[:2]
        keep = [x for x in spoken if x in big]
    return " ".join(keep[:4]).upper()


FILLER = re.compile(r"_|\b(system|critical|error|access|granted|denied|processing|scanning|analy[sz]ing|diagnostics?|override|auth|sequence|next.?gen|integrity|complete|"
                    r"verified|unverified|lorem|status|loading)\b", re.I)


def drop(root: Dict, text: str) -> bool:
    """Takes one text out, with the box around it when nothing else is in that box."""
    def walk(n) -> bool:
        for k in list(n.get("kids", [])):
            if " ".join(texts(k)).strip()[:30] == text.strip()[:30] and "'img'" not in str(k):
                n["kids"].remove(k)
                return True
            if walk(k):
                return True
        return False
    return walk(root)


TRUE = """An Indian creator says in a short video: {text}
Texts that stand on the graphics of this video:
{list}
Which of them must go: they say the opposite of the speaker, claim something the speaker did not say, make no sense for this topic, or are English slogans?
Names of apps, buttons and files that only show an example may stay. Return JSON: {{"remove": [numbers]}}"""


def untrue(ask, pages: List[Dict], spoken: str) -> int:
    """Gemma reads all small texts of the video once more against the spoken words; what is wrong goes."""
    rows = [(s, t.strip()) for s in pages for t in dict.fromkeys(texts(s["page"])) if len(t.strip()) > 2 and t.lower().strip() not in spoken.lower() and "stop" not in t.lower()
            and not set(re.findall(r"\w+", t.lower())) & set(re.findall(r"\w+", s["art"]["screen"].lower()))]
    if not rows:
        return 0
    d = ask(TRUE.format(text=spoken, list="\n".join(f"{i}: {t}" for i, (_, t) in enumerate(rows))))
    gone = [rows[i] for i in d.get("remove") or [] if isinstance(i, int) and 0 <= i < len(rows)]
    for s, t in gone:
        drop(s["page"], t)
    print(f"[design] {len(rows)} small texts read again, taken out: {[t for _, t in gone]}", flush=True)
    return len(gone)


def tidy_page(s: Dict, faults: List[str], spoken: str) -> int:
    """What the model did not repair itself: helper texts that lie on others, are hidden or say nothing go. The big words stay."""
    big = set(re.findall(r"\w+", s["art"]["screen"].lower()))
    helper = lambda t: not (set(re.findall(r"\w+", t.lower())) & big)  # noqa: E731
    gone = 0
    for f in faults:
        for t in re.findall(r'"([^"]+)"', f):
            if t in ("another box", "an object"):
                continue
            if helper(t) and ("on top of" in f or "covered" in f or "hides" in f or "out of" in f or "sticks out" in f):
                gone += drop(s["page"], t)
                break
    for t in texts(s["page"]):
        if FILLER.search(t) and helper(t) and t.lower().strip() not in spoken.lower():
            gone += drop(s["page"], t)
    return gone


def negated(big: str, words: List[Dict], a: int, b: int) -> str:
    """"official source nahi hai" must never stand there as OFFICIAL SOURCE."""
    near = [re.sub(r"\W", "", w["text"]).lower() for w in words[a:b + 3]]
    shown = big.lower().split()
    for no in ("nahi", "nahin", "mat"):
        if no in near and shown and no not in shown:
            k = near.index(no)
            last = max([i for i, w in enumerate(near) if w in [re.sub(r"\W", "", x) for x in shown]] or [-9])
            if no == "mat" and 0 <= last - k <= 2:
                return f"MAT {big}"
            if 0 <= k - last <= 2:
                return f"{big} NAHI"
    return big


def storyboard(ask, scenes: List[Dict], words: List[Dict], seen: str, ref: str, fonts_before: str = "", names: List[str] = (), find: Callable = None) -> None:
    """All moments planned in one go by the model: picture, colours, font and words of each go into s["art"]."""
    rows = "\n".join(f'{n}: "{" ".join(words[i]["text"] for i in range(s["a"], s["b"] + 1))}" ({s["d"]:.1f} s, '
                     + {"full": "graphics only", "over": "graphics over the blurred speaker", "split": "graphics in the upper part, the speaker below"}[s["mode"]]
                     + f'; first idea: {s["idea"]})' for n, s in enumerate(scenes))
    prompt = BOARD.format(text=" ".join(w["text"] for w in words), seen=seen, ref=ref, list=rows, fonts=FONTS, fonts_before=fonts_before or "none", names=", ".join(names))
    hexa = re.compile(r"#[0-9a-fA-F]{6}")
    best, least = {}, 99
    for turn in range(2):
        d = ask(prompt)
        got = {}
        for m in d.get("moments") or []:
            if isinstance(m, dict) and str(m.get("n")).isdigit() and int(m["n"]) < len(scenes) and all(hexa.fullmatch(str(m.get(k))) for k in ("background", "accent", "ink")):
                got[int(m["n"])] = m
        dark = sum(lum(m["background"]) < 0.05 for m in got.values())
        same = [n for n in got if n - 1 in got and _near(got[n]["background"], got[n - 1]["background"])]
        wrong = ([f"{dark} of {len(got)} backgrounds are nearly black, at most {max(1, len(scenes) // 3)} may be"] if dark > max(1, len(scenes) // 3) else []) \
            + ([f"moments {same} have nearly the background of the one before"] if same else []) + ([f"only {len(got)} of {len(scenes)} moments came"] if len(got) < len(scenes) else [])
        bad = len(wrong) + 10 * (len(scenes) - len(got))
        if bad < least:
            best, least = got, bad
        if not wrong:
            break
        print(f"[design] storyboard again: {'; '.join(wrong)}", flush=True)
        prompt = prompt.split("\nYour last plan was refused")[0] + "\nYour last plan was refused: " + "; ".join(wrong) + "."
    for n, s in enumerate(scenes):
        m = best.get(n) or {"background": "#f4f1ea", "accent": "#ff4d2e", "ink": "#14110f"}
        ink = m["ink"] if contrast(lum(m["ink"]), lum(m["background"])) >= 4.5 else "#ffffff" if lum(m["background"]) < 0.18 else "#101014"
        s["art"] = {"bg": m["background"], "accent": m["accent"], "ink": ink, "font": KNOWN.get(str(m.get("font")).lower(), "Archivo Black"),
                    "screen": negated(own_words(str(m.get("words") or ""), [words[i]["text"] for i in range(s["a"], s["b"] + 1)]), words, s["a"], s["b"])}
        things = [find(str(o), names) for o in (m.get("objects") or []) if o] if find else []
        s["art"]["things"] = ", ".join(dict.fromkeys(o for o in things if o)) or "choose what fits"
        if s["mode"] == "over":  # there the dark, soft video is the background
            s["art"].update(bg="none (the dark, soft video shows through)", ink="#ffffff", accent=m["accent"] if lum(m["accent"]) > 0.18 else "#ffd60a")
        if m.get("picture"):
            s["idea"] = str(m["picture"])[:300]
        print(f"[design] plan {n}: {s['art']} | {s['idea'][:130]}", flush=True)


def page(s: Dict, words: List[Dict], used: List[str], ref: str, picture: Callable, names: List[str], faults: Optional[List[str]] = None, wide: bool = False) -> Optional[Dict]:
    """One moment, designed and written by the model; with `faults`, its own page corrected. The HTML itself stays in s["html"]."""
    said = " ".join(f"{i}:{words[i]['text']}" for i in range(s["a"], s["b"] + 1))
    # the first second decides: the opening is there at once
    early = 0.12 if s["a"] == 0 else 1.0

    def at(i: int) -> float:
        i = max(s["a"], min(s["b"], i))
        t = words[i]["start"] - 0.1 - s["t"]
        return max(0.0, min(s["d"] * 0.45, t * early))
    prompt = PAGE.format(words=said, idea=s["idea"], ref=ref, used=", ".join(used[-30:]) or "none yet", names=", ".join(names),
                         surface=SURFACE[s["mode"]].format(h=PANEL, low=PANEL - 14), page_h=PANEL if s["mode"] == "split" else 640, fonts=FONTS, **s["art"])
    if wide:  # long videos (long_edit.py): a 16:9 page
        prompt = prompt.replace("a vertical short video", "a wide 16:9 YouTube video").replace("of 360 x 640 px", "of 640 px wide x 360 px high")
    html = write(prompt + (FIX.format(html=s["html"], faults="\n".join("- " + f for f in faults)) if faults else ""))
    root = parse(html, at, picture)
    if root is None or not (texts(root) or "'img'" in str(root)):
        return None
    crude(root)
    honest(root, " ".join(w["text"] for w in words))
    if s["mode"] in ("over", "side", "words", "wide_over"):
        bare_back(root)
    s["html"] = html
    return root


def labels(root: Dict, spoken: str) -> List[str]:
    """Texts of a page that nobody says."""
    said = set(re.findall(r"\w+", spoken.lower()))
    return [t.strip() for t in texts(root) if len(t.strip()) > 4 and not all(w in said for w in re.findall(r"\w+", t.lower()))]


def caption_style(ask, mood: str, seen: str, ref: str, before: List[str], under: str = "#777777") -> Dict:
    d = ask(CAPTION.format(mood=mood or "clean", seen=seen[:160], ref=ref, under=under, before=" || ".join(before[-12:]) or "none yet", fonts=FONTS))

    def font(v, other):
        return KNOWN.get(str(v or "").strip().strip("'\"").lower(), other)

    def cls(v, other, sizes):
        c = [x for x in str(v or "").split() if re.fullmatch(r"[\w\-/\[\]#.%():,]+", x) and "url" not in x
             and not re.match(r"(animate|transition|absolute|fixed|hidden|opacity-0|w-|h-|max-|min-|overflow|truncate|block|flex|grid|drop-shadow|shadow|text-(center|left|right)|whitespace)", x)]
        size = next((x for x in c if x in sizes), sizes[0])
        if "bg-clip-text" not in c and any(re.fullmatch(r"(bg|from)-(white|((yellow|amber|lime|cyan|green|orange|emerald|teal|sky|pink)-[1-4]00))", x) for x in c):
            c = [x for x in c if not re.fullmatch(r"text-(white|\w+-[1-6]\d?0)", x)] + ["text-black"]  # white letters on a light box cannot be read
        return " ".join([x for x in c if not re.fullmatch(r"text-(xs|sm|base|lg|\dxl|xl|\[\d+px\])", x)] + [size]) if c else other
    for k in ("strong", "other"):
        d[k] = " ".join(c for c in str(d.get(k) or "").split() if not re.match(r"-?tracking-tight", c))
    return {"layout": "row" if d.get("layout") == "row" else "stack", "upper": bool(d.get("uppercase")),
            "strong": cls(d.get("strong"), "text-white font-black text-5xl", ("text-5xl", "text-4xl", "text-6xl")),
            "other": cls(d.get("other"), "text-white font-semibold text-2xl", ("text-2xl", "text-xl", "text-3xl")),
            "strong_font": font(d.get("strong_font"), "Montserrat"), "other_font": font(d.get("other_font"), "Poppins"),
            "strong_in": d.get("strong_in") if d.get("strong_in") in ENTERS and d.get("strong_in") != "slam" else "zoom", "other_in": d.get("other_in") if d.get("other_in") in ENTERS and d.get("other_in") != "slam" else "blur"}


def caption(block: Dict, st: Dict) -> Dict:
    """One caption in the video's style, as a tree."""
    def word(w):
        key = bool(w.get("key"))
        f = st["strong_font" if key else "other_font"]
        if not key and "bg-" not in st["other"]:  # small words without a shape behind them: always light
            st["other"] = re.sub(r"text-(black|(\w+)-[4-9]\d0)\b", "text-white", st["other"])
        shade = "drop-shadow(0 1px 2px rgba(0,0,0,.95)) drop-shadow(0 3px 10px rgba(0,0,0,.75))"
        return {"tag": "span", "t": max(0.0, w["t"] - 0.05), "enter": st["strong_in" if key else "other_in"], "kids": [
            {"tag": "span", "cls": st["strong" if key else "other"] + " inline-block whitespace-nowrap leading-none",
             "style": {"fontFamily": f'"{f}"', "fontStyle": "italic" if f in ITALIC else "normal", "filter": shade, "paddingBottom": "0.08em"},
             "text": w["text"].upper() if key and st["upper"] else w["text"]}]}
    row = "flex flex-row flex-wrap items-baseline justify-center gap-x-2 gap-y-1"
    if st["layout"] == "row":
        lines = [[word(w) for w in block["words"]]]
    else:
        k = next((i for i, w in enumerate(block["words"]) if w.get("key")), 0)
        lines = [[word(w) for w in part] for part in (block["words"][:k], block["words"][k:k + 1], block["words"][k + 1:]) if part]
    return {"tag": "div", "cls": "absolute inset-0 flex flex-col items-center justify-center gap-1", "kids": [{"tag": "div", "cls": row, "style": {"maxWidth": "330px"}, "kids": x} for x in lines]}
