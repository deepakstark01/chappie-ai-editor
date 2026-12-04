"""Video workflows.

Shorts are made by the short-clipper project through ShortsSkill (local
whisper.cpp on the GPU + Ollama gemma + ffmpeg). The old scene-detection path
here (first 60 s only, eval() on LLM output) was replaced.
"""
from typing import Optional

from src.core.queue import JobManager, JobStatus
from src.skills.shorts_skill import ShortsSkill
from src.utils.logger import get_logger

logger = get_logger("workflow")


class WorkflowManager:
    def __init__(self):
        self.job_manager = JobManager()
        self.shorts = ShortsSkill(job_manager=self.job_manager)

    def process_video(
        self,
        input_path: str,
        output_name: str = "",
        num_clips: Optional[int] = None,
        section_range: Optional[str] = None,
    ) -> bool:
        """Make shorts from a YouTube link (video / live / ended stream) or a local file. Blocks until done."""
        job_id = self.shorts.make_shorts(
            source=input_path, num_clips=num_clips, section_range=section_range, wait=True
        )
        job = self.job_manager.get_job(job_id)
        ok = bool(job and job.status == JobStatus.COMPLETED)
        if ok:
            logger.info(f"Shorts ready: {job.result.get('folder')}")
        return ok

    def create_short_workflow(self, video_path: str, output_name: str = ""):
        """Legacy name."""
        return self.process_video(video_path, output_name)
