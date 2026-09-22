"""
Infrastructure Adapter - OpenCV & PyTesseract Computer Vision Engine.
Implements IVisionEngine protocol.
"""
from typing import List
from domain.interfaces import IVisionEngine
from domain.entities import ProofFrameEntity
from extractframes import extractFrames

class TesseractVisionAdapter(IVisionEngine):
    def extract_and_annotate_frames(
        self,
        video_path: str,
        task_output_dir: str
    ) -> List[ProofFrameEntity]:
        # Triggers extractframes extractFrames pipeline
        extractFrames(video_path, outputDir=task_output_dir)
        
        # Collect extracted proof frames
        proof_frames = []
        frames_dir = f"{task_output_dir}/frames"
        import os, glob
        if os.path.exists(frames_dir):
            frame_imgs = sorted(glob.glob(f"{frames_dir}/*.jpg") + glob.glob(f"{frames_dir}/*.png"))
            for idx, img_p in enumerate(frame_imgs):
                proof_frames.append(ProofFrameEntity(
                    frame_number=idx + 1,
                    timestamp_sec=float(idx * 2),
                    image_path=img_p
                ))
        return proof_frames
