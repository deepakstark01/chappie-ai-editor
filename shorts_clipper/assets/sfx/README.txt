Sound effects, picked by file-name prefix (.wav/.mp3/.ogg/.m4a; random if several):
  whoosh*  - into each punch-in zoom (built-in synth if missing)
  boom*    - the biggest moment, with shake + flash (built-in synth if missing)
  pop*     - when the title lands (built-in synth if missing)
  outro*   - end of every short
  funny*   - a fail / silly moment, chosen by Gemma
  meme*    - "long wait / time passes" moment, chosen by Gemma
Use only sounds you have the rights to; meme clips from TV shows can trigger Content ID.

Per-emotion pack (assets/sfx_pack, SFX_PACK=on): every emoji burst / sticker / ?! mark gets the sound of
its emotion and every keyword an impact (see shorts_generator/local/sound.py). Build it with
  python tools/fetch_sfx.py
which copies the owner's pack (SFX_OWNER_DIR) and adds CC0 / Mixkit fallbacks; manifest.json lists every
file with its emotions, source and licence. SFX_MAX (default 6) and SFX_GAP (0.9 s) keep it tasteful.
Files in this folder (whoosh*, boom*, pop*, ...) still win over the pack for those kinds.
