import { Config } from "@remotion/cli/config";

// Fonts come from the shorts engine's own assets folder (same fonts as the captions).
Config.setPublicDir("../assets");
// Transparent layer: PNG frames → ProRes 4444 with alpha, composited by ffmpeg in editor.py.
Config.setVideoImageFormat("png");
Config.setCodec("prores");
Config.setProResProfile("4444");
Config.setPixelFormat("yuva444p10le");
