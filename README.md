# CHAPPIE - AI Video Editing Agent & Personal Assistant

## Project Overview
CHAPPIE is an autonomous AI video editing agent and personal assistant designed to analyze footage, make editing decisions, and automate professional video production workflows.

## Architecture
- **AI Engine**: Ollama (Gemma 4)
- **Media Processing**: FFmpeg, PySceneDetect
- **Integration**: DaVinci Resolve, OBS Studio
- **Core**: Python (Modular Architecture)

## Roadmap
- Phase 1: Foundation (Current)
- Phase 2: Video Analysis
- Phase 3: Automatic Editing
- Phase 4: DaVinci Resolve Integration
- Phase 5: OBS Automation
- Phase 6: Personal AI & Memory
- Phase 7: Windows Automation
- Phase 8: Advanced Features

## Run
```
.venv\Scripts\python.exe chappie.py          # voice mode — talk to Chappie
.venv\Scripts\python.exe chappie.py --text   # text mode — type / paste YouTube links
```
Needs Ollama running with `gemma4:12b`.

## Skills
### Shorts (engine in `shorts_clipper/`)
Chappie runs its shorts engine `shorts_clipper/` (yt-dlp + whisper.cpp on the AMD GPU + Ollama gemma +
ffmpeg) in the background and announces when shorts are ready. Each short is edited automatically:
facecam on top + gameplay below, word-by-word Hinglish captions, hook title, punch-in zoom,
progress bar, optional background music (`shorts_clipper/assets/bgm/`).
Finished shorts go to `C:\Users\Deepak\Videos\Shorts`. Settings: `configs/config.yaml` → `shorts:`
and `shorts_clipper/.env.example`.

External tools (not in git): Ollama with `gemma4:12b`, ffmpeg, whisper.cpp Vulkan build at
`~/tools/whisper.cpp` (+ `models/ggml-large-v3-turbo-q5_0.bin`, `ggml-silero-v5.1.2.bin`),
YuNet face model at `~/tools/models/face_detection_yunet_2023mar.onnx`.

Things you can say:
- "is stream ke 3 shorts bana do <YouTube link>"   (video, ended live stream, or live right now)
- "jo link copy kiya hai uske shorts bana do"       (reads the clipboard)
- "meri last recording ke shorts bana do"           (newest video in the OBS folder)
- "1 ghante se 1:30 tak wale part se 5 clips bana do <link>"
- "facecam follow karna" → crop=face, default crop=blur (full gameplay)
- "OBS replay buffer dekhte raho" / "watch band karo"
- "kitna hua?" / "cancel karo" / "shorts folder kholo"

Per-job logs: `logs/shorts/<job id>.log`. Without the assistant:
`.venv\Scripts\python.exe run_short_task.py --input "<link or file>" [--clips 3] [--section 1:00:00-1:30:00]`
