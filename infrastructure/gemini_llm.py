"""
Infrastructure Adapter - Google Gemini Vision LLM Client.
Implements ILLMService protocol.
"""
from typing import List
from domain.interfaces import ILLMService
from domain.entities import ProofFrameEntity
from engine.llm_summary import generate_segment_summary

class GeminiLLMAdapter(ILLMService):
    def generate_vision_summaries(
        self,
        frames: List[ProofFrameEntity]
    ) -> List[ProofFrameEntity]:
        for frame in frames:
            if not frame.summary_text and frame.image_path:
                try:
                    summary = generate_segment_summary(
                        segment_idx=frame.frame_number,
                        timestamp=f"{frame.timestamp_sec:.1f}s",
                        ocr_text="",
                        category="Evidence",
                        proof_image_path=frame.image_path
                    )
                    frame.summary_text = summary
                except Exception:
                    frame.summary_text = "Keyframe evidence captured during automated forensic crawl."
        return frames
