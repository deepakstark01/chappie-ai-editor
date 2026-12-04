import subprocess
import tempfile
import os
from scenedetect import detect
from scenedetect.detectors import ContentDetector
from src.utils.logger import get_logger

logger = get_logger("video_analyzer")

class VideoAnalyzer:
    def __init__(self, ffmpeg_path: str = "ffmpeg"):
        self.ffmpeg_path = ffmpeg_path

    def detect_scenes(self, video_path: str) -> list:
        logger.info(f"Detecting scenes in {video_path}")
        try:
            is_stream = video_path.startswith(("http://", "https://"))
            
            if is_stream:
                logger.info(f"Streaming URL detected. Downloading a 60-second segment for scene detection.")
                with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
                    tmp_path = tmp.name
                
                clean_url = video_path.split('&t=')[0]
                
                stream_url = clean_url
                try:
                    import yt_dlp
                    ydl_opts = {
                        'format': 'bestvideo+bestaudio/best',
                        'quiet': True,
                        'noplaylist': True,
                    }
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        info = ydl.extract_info(clean_url, download=False)
                        if info and 'url' in info:
                            stream_url = info['url']
                except Exception as e:
                    logger.warning(f"yt-dlp extraction failed, using clean_url: {e}")
                    stream_url = clean_url

                if not stream_url:
                    stream_url = clean_url

                logger.info(f"Attempting to download segment using URL: {stream_url}")
                try:
                    # Use ffmpeg to download just the first 60 seconds to tmp_path
                    cmd = [
                        self.ffmpeg_path, "-ss", "00:00:00", "-i", stream_url,
                        "-t", "60", "-c", "copy", "-y", tmp_path
                    ]
                    subprocess.run(cmd, capture_output=True, text=True, check=True)
                except Exception as e:
                    logger.warning(f"Primary download failed, falling back to basic ffmpeg: {e}")
                    cmd = [
                        self.ffmpeg_path, "-ss", "00:00:00", "-i", clean_url,
                        "-t", "60", "-c", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-y", tmp_path
                    ]
                    subprocess.run(cmd, capture_output=True, text=True, check=True)

                # Detect scenes on the temporary file
                scene_list = detect(tmp_path, ContentDetector(threshold=27.0))
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                return [(scene.start_time, scene.end_time) for scene in scene_list]
            else:
                # Standard file detection
                scene_list = detect(video_path, ContentDetector(threshold=27.0))
                return [(scene.start_time, scene.end_time) for scene in scene_list]
            
        except Exception as e:
            logger.error(f"Error detecting scenes: {e}")
            return []

    def extract_segment(self, video_path: str, start_time: str, end_time: str) -> str:
        """
        Extracts a specific segment from a video or stream and returns the path to the temp file.
        """
        logger.info(f"Extracting segment {start_time} to {end_time} from {video_path}")
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
                tmp_path = tmp.name
            
            # Strip the &t= parameter and get stream URL via yt-dlp
            clean_url = video_path.split('&t=')[0]
            try:
                import yt_dlp
                with yt_dlp.YoutubeDL({'format': 'bestvideo+bestaudio/best', 'quiet': True}) as ydl:
                    info = ydl.extract_info(clean_url, download=False)
                    stream_url = info.get('url')
                    if not stream_url:
                        stream_url = clean_url
                
                logger.info(f"Stream URL: {stream_url}")
                if stream_url == clean_url and "youtube.com" in stream_url:
                    logger.warning("yt-dlp failed to provide a direct stream URL, falling back to YouTube URL.")
            except Exception as e:
                logger.warning(f"Could not get stream URL from yt-dlp, using clean_url: {e}")
                stream_url = clean_url
            
            cmd = [
                self.ffmpeg_path, "-ss", start_time, "-i", stream_url,
                "-t", end_time, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-y", tmp_path
            ]
            subprocess.run(cmd, capture_output=True, text=True, check=True)
            return tmp_path
        except Exception as e:
            logger.error(f"Error extracting segment: {e}")
            if 'tmp_path' in locals() and os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

if __name__ == "__main__":
    analyzer = VideoAnalyzer()
    # Example usage (would need a real file path to run)
    # scenes = analyzer.detect_scenes("test_video.mp4")
    # print(scenes)
