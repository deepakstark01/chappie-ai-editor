import numpy as np
import pyaudio
from src.utils.logger import get_logger

logger = get_logger("audio_monitor")

class AudioMonitor:
    def __init__(self, threshold=0.5, sample_rate=44100, chunk=1024):
        self.threshold = threshold
        self.sample_rate = sample_rate
        self.chunk = chunk
        self.p = pyaudio.PyAudio()
        self.stream = None
        self.is_monitoring = False

    def start_monitoring(self, callback):
        self.stream = self.p.open(
            format=pyaudio._FORMAT_FL16,
            channels=1,
            rate=self.sample_rate,
            input=True,
            frames_per_buffer=self.chunk
        )
        self.is_monitoring = True
        logger.info("Started audio monitoring.")
        
        # Run in a separate thread to avoid blocking
        import threading
        threading.Thread(target=self._monitor_loop, args=(callback,), daemon=True).start()

    def _monitor_loop(self, callback):
        while self.is_monitoring:
            data = self.stream.read(self.chunk)
            audio_data = np.frombuffer(data, dtype=np.int16)
            peak = np.max(np.abs(audio_data))
            
            # Normalize peak to a 0.0 - 1.0 range based on max 16-bit int
            normalized_peak = peak / 32768.0
            
            if normalized_peak > self.threshold:
                logger.warning(f"Shout detected! Level: {normalized_peak:.2f}")
                callback(normalized_peak)

    def stop_monitoring(self):
        self.is_monitoring = False
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
        self.p.terminate()
        logger.info("Stopped audio monitoring.")

if __name__ == "__main__":
    def on_shout(level):
        print(f"SHOUT DETECTED: {level}")

    monitor = AudioMonitor(threshold=0.7)
    monitor.start_monitoring(on_shout)
    
    # Keep main thread alive for testing
    import time
    time.sleep(10)
    monitor.stop_monitoring()
