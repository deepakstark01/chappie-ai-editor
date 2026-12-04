import os
import subprocess
from src.utils.logger import get_logger

logger = get_logger("subtitle_gen")

class SubtitleGenerator:
    def __init__(self, ffmpeg_path: str = "ffmpeg"):
        self.ffmpeg_path = ffmpeg_path

    def extract_audio(self, video_path: str, output_audio_path: str) -> bool:
        try:
            logger.info(f"Extracting audio from {video_path}")
            cmd = [
                self.ffmpeg_path, "-i", video_path,
                "-vn", "-acodec", "libmp3lame", 
                "-q:a", "2", output_audio_path
            ]
            subprocess.run(cmd, check=True, capture_output=True)
            return True
        except Exception as e:
            logger.error(f"Error extracting audio: {e}")
            return False

    def generate_subtitles(self, audio_path: str, output_srt: str, model_size: str = "base"):
        logger.info(f"Generating subtitles for {audio_path} using faster-whisper")
        try:
            model = WhisperModel(model_size, device="cpu", compute_type="int8")
            segments, info = model.transcribe(audio_path, beam_size=5)
            
            with open(output_srt, 'w') as f:
                for i, segment in enumerate(segments):
                    f.write(f"{i+1}\n{segment.start:.3f} --> {segment.end:.3f}\n{segment.text}\n\n")
            return output_srt
        except Exception as e:
            logger.error(f"Whisper transcription error: {e}")
            return None

if __name__ == "__main__":
    gen = SubtitleGenerator()
    # gen.extract_audio("input.mp4", "temp_audio.mp3")
    # gen.generate_placeholder_subtitles("temp_audio.mp3", "subs.srt")
