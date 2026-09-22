"""
Infrastructure Adapter - Playwright Stealth Crawler Implementation.
Implements ICrawlerService protocol.
"""
from typing import Optional
from domain.interfaces import ICrawlerService
from crawler import crawl_and_record

class PlaywrightCrawlerAdapter(ICrawlerService):
    async def crawl_and_record(
        self,
        url: str,
        duration: int = 180,
        output_dir: str = "uploads",
        task_id: Optional[int] = None,
        otp_callback=None,
        state_callback=None
    ) -> str:
        return await crawl_and_record(
            url=url,
            duration=duration,
            output_dir=output_dir,
            task_id=task_id,
            otp_callback=otp_callback,
            state_callback=state_callback
        )
