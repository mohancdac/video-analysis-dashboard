import asyncio
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from crawler import crawl_and_record

async def test_otp():
    async def mock_otp():
        print("MOCK OTP TRIGGERED!")
        return "123456"
        
    await crawl_and_record("https://www.indoplay.io", duration=30, task_id=999, otp_callback=mock_otp)

if __name__ == "__main__":
    asyncio.run(test_otp())
