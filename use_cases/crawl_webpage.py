"""
Application Layer Use Case - Crawl Webpage & Record Evidence.
Orchestrates the multi-phase stealth crawler and updates task persistence.
"""
import logging
from typing import Optional
from domain.interfaces import ICrawlerService, ITaskRepository
from domain.entities import VideoTaskEntity

logger = logging.getLogger("CrawlWebpageUseCase")

class CrawlWebpageUseCase:
    def __init__(self, crawler_service: ICrawlerService, task_repo: ITaskRepository):
        self.crawler_service = crawler_service
        self.task_repo = task_repo

    async def execute(
        self,
        task_id: int,
        target_url: str,
        duration: int = 180,
        otp_callback=None,
        state_callback=None
    ) -> str:
        """
        Executes the stealth crawling workflow and records video evidence.
        """
        logger.info(f"Executing CrawlWebpageUseCase for Task #{task_id} - URL: {target_url}")
        self.task_repo.update_task_status(task_id, "crawling", 10.0)

        try:
            video_path = await self.crawler_service.crawl_and_record(
                url=target_url,
                duration=duration,
                output_dir="uploads",
                task_id=task_id,
                otp_callback=otp_callback,
                state_callback=state_callback
            )
            self.task_repo.update_task_status(task_id, "crawl_completed", 40.0)
            return video_path
        except Exception as e:
            logger.error(f"CrawlWebpageUseCase error for Task #{task_id}: {e}")
            self.task_repo.update_task_status(task_id, "error", 0.0, error_message=str(e))
            raise e
