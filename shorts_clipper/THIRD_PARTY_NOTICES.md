# Third-party notices

Parts of `shorts_generator/local/editor.py` are ported or adapted from the MIT-licensed projects below.

## OpenShorts — https://github.com/mutonby/openshorts
Karaoke ASS captions (subtitles.py), hook pill image (hooks.py), camera inset geometry (camera_inset.py), punch-in envelope (punch_in.py).

```
MIT License

Copyright (c) 2024 OpenShorts

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## opensource-clipping — https://github.com/NaufalRizqullah/opensource-clipping
Background-music ducking filter (clipping/studio/audio_bgm.py), bounce-pop caption animation.

```
MIT License

Copyright (c) 2026 Muhammad Naufal Rizqullah

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Fonts (assets/fonts) — SIL Open Font License 1.1
Anton, Montserrat ExtraBold (copied from OpenShorts), Mukta ExtraBold (Google Fonts). License texts are next to the font files.

## Face detection model
YuNet (face_detection_yunet_2023mar.onnx) from OpenCV Zoo, MIT license, downloaded separately to ~/tools/models.

## Opus Motion Library (motion/src/opus) — MIT
Six motions (comic-burst, hanazi-caption, kinetic-type-slam, word-slam-hook, electric-arcs,
subscribe-like-bell) and the core helpers they import, copied with the library's own `mgl add` from
https://github.com/GovinduSasanka/opus-motion-library (v1.2.0). Copyright (c) 2026 Govindu Sasanka.
License text: motion/src/opus/LICENSE. hanazi-caption has a small change (transparent background, `y`).
Its fonts load from Google Fonts at render time (@remotion/google-fonts, SIL OFL fonts).

- 3D object pictures in `assets/objects3d`: Microsoft Fluent Emoji (MIT). Line icons: Lucide (ISC).
