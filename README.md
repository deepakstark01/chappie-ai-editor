# CHAPPIE — local AI assistant that turns streams into edited Shorts

Chappie is a personal AI assistant that runs entirely on your own PC. You chat with it
(typing or voice, in Hinglish or English), and it does the work: give it a YouTube stream
link, an OBS recording or a replay-buffer clip, and it finds the best moments and gives
you finished, edited 9:16 Shorts / Reels.

Everything is local and free: **Ollama (Gemma 4)** for the brain, **whisper.cpp** on the GPU
for speech-to-text, **ffmpeg** for editing. No cloud, no API keys, no subscription.

---

## What it does

**Sources**
- YouTube video or ended live stream (only the audio is downloaded first; video is fetched
  only for the chosen clips, so a 3-hour stream does not have to be downloaded)
- A stream that is **live right now** (records the next N minutes)
- A part of a stream (`1:00:00-1:30:00`)
- Your latest OBS recording, any local video file
- **OBS watch mode**: every new replay-buffer save / recording becomes a short automatically

**Automatic editing, per short**
- Facecam detected automatically → **facecam on top, gameplay below** (falls back to a
  blurred-background layout when there is no webcam)
- **Word-by-word captions** (karaoke style), Hindi speech written in **Hinglish (Roman)**
- **Hook title** that slams in for the first 3 seconds
- **Jump cuts**: short pauses removed (long quiet gameplay is kept)
- **Punch-in zooms** on loud moments, shake + flash on the biggest moment
- **Sound effects**: whoosh on zooms, boom on the big moment, pop on the title, tape-stop
  outro, and meme sounds (e.g. a quack on a fail) placed where the AI thinks they fit.
  Effects duck under your voice so speech always stays clear
- Progress bar, loudness normalised to −14 LUFS (YouTube / Instagram standard)
- Picks moments where **you** talk; in-game NPC/cutscene dialogue is filtered out

Finished shorts are saved to `C:\Users\<you>\Videos\Shorts\<date time> — <video title>\`.

**Travel / mountain shorts** (the *Travel vlog* form, or `shorts_clipper\tools\travel_cinematic.py <folder>`): by default every
short gets its own mix of styles — opening, picture layouts, colours, song part and lines. What was used is remembered in
`shorts_clipper\output\travel\style_history.json`, so the next shorts look different and start with unused shots.
Pick *Classic cinematic* (`--style classic`) for the calm crossfade edit, or `--music FILE` for your own song.

---

## Requirements

| Tool | Why | Notes |
|---|---|---|
| Windows 10/11 | | Tested on Windows 11 |
| Python 3.11+ | runs Chappie | tested with 3.13 |
| [Ollama](https://ollama.com) | AI brain | `ollama pull gemma4:12b` (≈8 GB). 16 GB VRAM can use `gemma4:26b-a4b-it-qat` |
| [ffmpeg](https://ffmpeg.org) | cutting, editing | must be on `PATH` (`choco install ffmpeg`) |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | speech-to-text on the GPU | Vulkan build works on AMD and NVIDIA (see below) |
| A GPU | speed | built and tested on an AMD Radeon RX 9060 XT (16 GB) |

---

## Setup

### 1. Get the code and install Python packages
```powershell
git clone <this repo> chappie
cd chappie
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
`pyaudio` is only needed for voice mode; if it fails to install, text mode still works.

### 2. Ollama + Gemma
Install Ollama, then:
```powershell
ollama pull gemma4:12b
```
To keep models off the C: drive, set the model location in the Ollama app settings
(or the `OLLAMA_MODELS` environment variable) before pulling.

### 3. whisper.cpp with GPU (Vulkan)
```powershell
git clone https://github.com/ggml-org/whisper.cpp $HOME\tools\whisper.cpp
```
Build it with Vulkan (needs Visual Studio Build Tools with C++, the Windows SDK, CMake,
Ninja and the Vulkan SDK / `glslc`):
```powershell
cd $HOME\tools\whisper.cpp
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=ON -DWHISPER_BUILD_TESTS=OFF
cmake --build build --config Release -j
```
(Run it from an "x64 Native Tools" prompt so the compiler is found.)
This gives `build\bin\whisper-cli.exe` and `build\bin\whisper-vad-speech-segments.exe`.

Download the models (they land in `$HOME\tools\whisper.cpp\models\`):
```powershell
cd $HOME\tools\whisper.cpp
models\download-ggml-model.cmd large-v3-turbo-q5_0   # speech model
models\download-vad-model.cmd silero-v5.1.2          # voice-activity model (pause detection)
```

#### Caption models (optional, better Hinglish captions on gameplay)
Game sound and several voices make the turbo model mishear words. With these files in the same
`models\` folder, the caption words of gameplay shorts are heard by a Whisper trained on Hindi-English
speech (it writes Roman Hinglish itself), and a second Hinglish Whisper hears every line too. Where the
two hear a word differently, the word is not shown (a missing word is better than a wrong one); where the
first one drops a line, the second one's line is used. Word timing comes from the model's alignment
(DTW), so captions stay on the voice. Without these files everything works as before.
```powershell
cd $HOME\tools\whisper.cpp\models
curl.exe -L -O https://huggingface.co/gouravg8/gtm-hi2hing-ggml/resolve/main/ggml-apex-hinglish-q8_0.bin                           # 834 MB
curl.exe -L -O https://huggingface.co/BuilderHelm/Whisper-Hindi2Hinglish-Prime-GGML/resolve/main/ggml-hindi2hinglish-prime-q8_0.bin  # 1.7 GB
curl.exe -L -O https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3.bin                                          # 2.9 GB, optional
```
They are ggml builds of [Oriserve/Whisper-Hindi2Hinglish-Apex](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Apex)
and [Oriserve/Whisper-Hindi2Hinglish-Prime](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Prime) (Apache-2.0).
In `.env`: `CAPTION_CHECK=gemma` lets Gemma listen too and keeps a word two of the three agree on;
`CAPTION_CHECK=off` shows the first model's words as they are; `CAPTION_WORDS=classic` goes back to the old way.

### 4. Face detection model (facecam layout)
Download `face_detection_yunet_2023mar.onnx` from
[OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
to `$HOME\tools\models\`.

### 5. Settings
`configs\config.yaml` → `shorts:` section:

| Key | Meaning |
|---|---|
| `shorts_folder` | where finished shorts are saved |
| `obs_folder` | your OBS recording / replay-buffer folder |
| `num_clips` | shorts per video (default 3) |
| `crop` | `auto` (facecam top + gameplay) · `blur` · `center` · `face` · `raw` (plain cut, no captions / effects) |
| `language` | speech language for whisper (`hi`, `en`, …) |
| `live_minutes` | how long to record when a link is live right now |

Editing options (captions style, sound effects, jump cuts, …) are in
`shorts_clipper\.env.example`. Copy it to `shorts_clipper\.env` and change what you need.
Other paths (whisper.cpp, models) can be changed there too if you put them elsewhere.

### 6. Sound effects (optional)
Put your own sounds in `shorts_clipper\assets\sfx\`. The file name prefix decides where it plays:

| Prefix | Plays |
|---|---|
| `whoosh*` | into each zoom (built-in sound if missing) |
| `boom*` | the biggest moment (built-in if missing) |
| `pop*` | when the title appears (built-in if missing) |
| `outro*` | end of every short |
| `funny*` | a fail / funny moment (AI decides) |
| `meme*` | a "long wait / time passes" moment (AI decides) |

Background music is off by default. To use it, put tracks in `shorts_clipper\assets\bgm\`;
they duck automatically under your voice. Only use sounds you have the rights to,
otherwise YouTube Content ID may claim the short. Sound files are not part of this repo.

---

## Run

Make sure Ollama is running, then double-click **`start_chappie.bat`** (type to chat) or
**`start_chappie_voice.bat`** (talk through the mic). Or from a terminal:
```powershell
.\.venv\Scripts\python.exe chappie.py --text   # type
.\.venv\Scripts\python.exe chappie.py          # voice
```

### Things you can say
```
iss stream ke 3 shorts bana do https://www.youtube.com/watch?v=...
jo link copy kiya hai uske shorts bana do
meri last recording ke shorts bana do
iss video se shorts bana do D:\Videos\my_video.mp4
1:00:00 se 1:30:00 wale part se 5 shorts bana do <link>
OBS folder watch karo            /  watch band karo
kitna hua?                       /  cancel karo
shorts folder kholo
bye
```
Chappie keeps chatting while shorts are made in the background, and tells you (and opens
the folder) when they are ready. Logs per job: `logs\shorts\<job id>.log`.

### Without the assistant
```powershell
cd shorts_clipper
..\.venv\Scripts\python.exe main.py "<YouTube link or video file>" --num-clips 3
..\.venv\Scripts\python.exe main.py "<link>" --section 1:00:00-1:30:00
..\.venv\Scripts\python.exe main.py --watch "C:\Users\<you>\Videos"     # OBS watch mode
```
`--reference <YouTube Short / Instagram Reel link>` follows the style of that edit (also in the web page: 🎯 Reference).
Useful flags: `--crop auto|blur|center|face`, `--language hi|en`, `--no-edit` (plain cuts),
`--live-minutes 20`, `--full-download`.

### How long it takes (RX 9060 XT)
- Speech-to-text: about 1 minute per 4 minutes of audio
- Picking moments: about 1 minute per 20 minutes of stream
- Editing: about 2–3 minutes per short

---

## Project layout
```
chappie.py              entry point (text / voice)
start_chappie*.bat      launchers
configs/config.yaml     settings
src/assistant/          chat loop, voice, intent router (Gemma)
src/skills/shorts_skill.py   runs the shorts engine in the background
src/core/               job queue, memory
shorts_clipper/         the shorts engine
  main.py                 CLI
  shorts_generator/local/ downloader, transcriber, clipper, editor (all the editing)
  assets/fonts, sfx, bgm
```

## Credits
The editing layer adapts code from the MIT-licensed projects
[OpenShorts](https://github.com/mutonby/openshorts) and
[opensource-clipping](https://github.com/NaufalRizqullah/opensource-clipping);
the shorts engine started from an MIT-licensed short-clipper project.
See `shorts_clipper/THIRD_PARTY_NOTICES.md` and `shorts_clipper/LICENSE`.
Fonts (Anton, Montserrat, Mukta) are under the SIL Open Font License.
