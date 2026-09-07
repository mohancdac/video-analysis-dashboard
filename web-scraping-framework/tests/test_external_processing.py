import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from services.external_processing import external_report_filename, send_external_callback


class ExternalCallbackTests(unittest.TestCase):
    def test_report_filename_uses_normalized_target_and_generation_date(self):
        self.assertEqual(
            external_report_filename(
                "https://WWW.Example.com/path",
                generated_at=datetime(2026, 9, 7, tzinfo=timezone.utc),
            ),
            "WebScraping-www.example.com-07-Sep-2026.docx",
        )

    def test_success_callback_uploads_one_combined_docx_with_routing_fields(self):
        response = Mock()
        response.raise_for_status.return_value = None
        payload = {
            "external_job_id": "EXT-42",
            "complaint_id": "CMP-7",
            "target_id": "TGT-9",
            "target": "fairwin247.co",
        }
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "combined.docx"
            report.write_bytes(b"PK-test")
            with patch.dict(os.environ, {"EXTERNAL_CALLBACK_URL": "https://callback.example/endpoint"}), \
                 patch("services.external_processing.requests.post", return_value=response) as post:
                send_external_callback(
                    payload,
                    "COMPLETED",
                    result={"target_url": "https://fairwin247.co", "report_path": str(report)},
                )

        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs["data"]["job_id"], "EXT-42")
        self.assertEqual(kwargs["data"]["complaint_id"], "CMP-7")
        self.assertEqual(kwargs["data"]["target_id"], "TGT-9")
        self.assertEqual(kwargs["data"]["status"], "COMPLETED")
        self.assertEqual(kwargs["data"]["url"], "https://fairwin247.co")
        self.assertIn("file", kwargs["files"])

    def test_failure_callback_does_not_attach_a_report(self):
        response = Mock()
        response.raise_for_status.return_value = None
        payload = {
            "external_job_id": "EXT-42",
            "complaint_id": "CMP-7",
            "target_id": "TGT-9",
            "target": "fairwin",
        }
        with patch.dict(os.environ, {"EXTERNAL_CALLBACK_URL": "https://callback.example/endpoint"}), \
             patch("services.external_processing.requests.post", return_value=response) as post:
            send_external_callback(payload, "FAILED", error="resolution failed")

        self.assertEqual(post.call_args.kwargs["data"]["status"], "FAILED")
        self.assertEqual(post.call_args.kwargs["data"]["error"], "resolution failed")
        self.assertNotIn("files", post.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
