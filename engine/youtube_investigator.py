"""
engine/youtube_investigator.py

Specialized YouTube Video Downloader, Influencer Attribution & Forensic Link Harvester.
Downloads reported YouTube videos (standard, mobile, and shorts) and extracts deep forensic intelligence:
  - Video Title, Duration, Upload Date, View/Like Counts
  - Channel Name, Handle, URL, Channel ID
  - Full Description Parsing:
      * External Betting & Referral Links (with promo codes)
      * Official / Influencer Telegram Channels & Handles
      * Official WhatsApp Numbers & Click-to-Chat Links
      * Direct APK Download Links & Cloud Drives
  - Merges structured data into crawler_forensics.json so downstream C-DAC Word/HTML reports
    and OG-PRATS callbacks process influencer evidence identically to web crawls.
"""

import os
import re
import sys
import json
import shutil
import tempfile
import logging
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from typing import Optional, Dict, Any, List

import yt_dlp

logger = logging.getLogger("engine.youtube_investigator")

YOUTUBE_DOMAINS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com"
}


def is_youtube_url(url: str) -> bool:
    """Returns True if the given URL is a YouTube video, Short, or share link."""
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    try:
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        parsed = urlparse(url)
        netloc = parsed.netloc.lower().replace("www.", "")
        if netloc in ["youtube.com", "youtu.be", "m.youtube.com"]:
            return True
        if "youtube.com" in netloc or "youtu.be" in netloc:
            return True
    except Exception:
        pass
    return False


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Extracts the 11-character YouTube video ID."""
    if not url:
        return None
    url = url.strip()
    # youtu.be/<id>
    m_short = re.search(r'youtu\.be/([a-zA-Z0-9_-]{11})', url)
    if m_short:
        return m_short.group(1)
    # /shorts/<id>
    m_shorts = re.search(r'youtube\.com/shorts/([a-zA-Z0-9_-]{11})', url)
    if m_shorts:
        return m_shorts.group(1)
    # /watch?v=<id>
    m_watch = re.search(r'[?&]v=([a-zA-Z0-9_-]{11})', url)
    if m_watch:
        return m_watch.group(1)
    # /embed/<id>
    m_embed = re.search(r'youtube\.com/embed/([a-zA-Z0-9_-]{11})', url)
    if m_embed:
        return m_embed.group(1)
    return None


def parse_description_for_forensic_links(description: str) -> Dict[str, List[str]]:
    """
    Parses video description text for betting links, telegram channels,
    whatsapp contact numbers, promo codes, and APK downloads.
    """
    if not description:
        return {
            "all_links": [],
            "telegrams": [],
            "whatsapps": [],
            "referral_links": [],
            "apk_links": [],
            "promo_codes": []
        }

    # 1. Extract all URLs
    raw_urls = re.findall(r'https?://[^\s<>"\')]+', description, re.IGNORECASE)
    cleaned_urls = list(dict.fromkeys([u.rstrip(".,;:") for u in raw_urls]))

    telegrams = set()
    whatsapps = set()
    referral_links = set()
    apk_links = set()

    for u in cleaned_urls:
        u_lower = u.lower()
        if "t.me/" in u_lower or "telegram.me/" in u_lower:
            telegrams.add(u)
        elif "wa.me/" in u_lower or "whatsapp.com/" in u_lower:
            whatsapps.add(u)
        elif u_lower.endswith(".apk") or "/apk" in u_lower or "drive.google.com" in u_lower or "mediafire.com" in u_lower:
            apk_links.add(u)
        else:
            referral_links.add(u)

    # 2. Extract Telegram @handles from text
    tg_handles = re.findall(r'(?<!\w)@([a-zA-Z0-9_]{5,32})\b', description)
    for h in tg_handles:
        if h.lower() not in ["gmail", "yahoo", "hotmail", "outlook"]:
            telegrams.add(f"https://t.me/{h}")

    # 3. Extract WhatsApp / Phone numbers
    phone_matches = re.findall(r'(?:(?:\+91|91)[\s-]?)?[6-9]\d{9}\b', description)
    for p in phone_matches:
        clean_num = re.sub(r'\D', '', p)
        if len(clean_num) == 10:
            whatsapps.add(f"+91 {clean_num}")
        elif len(clean_num) == 12 and clean_num.startswith("91"):
            whatsapps.add(f"+91 {clean_num[2:]}")

    # 4. Extract Promo / Referral Codes
    promo_matches = re.findall(r'(?:code|promo|referral|ref|invite)[\s:=]+([a-zA-Z0-9_-]{3,15})\b', description, re.IGNORECASE)
    promo_codes = list(dict.fromkeys(promo_matches))

    return {
        "all_links": cleaned_urls,
        "telegrams": sorted(list(telegrams)),
        "whatsapps": sorted(list(whatsapps)),
        "referral_links": sorted(list(referral_links)),
        "apk_links": sorted(list(apk_links)),
        "promo_codes": promo_codes
    }


def find_available_cookie_source(task_id: int = 0) -> Optional[Dict[str, Any]]:
    """
    Checks for available YouTube cookie authentication files or browser profiles.
    Returns ydl_opts kwargs dict or None. Uses an isolated temp copy to prevent yt-dlp
    from overwriting and stripping session cookies (LOGIN_INFO, SID).
    """
    import shutil
    import tempfile

    possible_cookie_files = [
        "youtube_cookies_master.txt",
        "cookies.txt",
        "/home/satyam/gaming-app-analysis/video-analysis-dashboard/youtube_cookies_master.txt",
        "/home/satyam/gaming-app-analysis/video-analysis-dashboard/cookies.txt",
        "/home/satyam/softwares/video-analysis-dashboard/youtube_cookies_master.txt",
        "/home/satyam/softwares/video-analysis-dashboard/cookies.txt",
        "youtube_cookies.txt",
        "rules/cookies.txt",
        os.path.expanduser("~/.config/yt-dlp/cookies.txt"),
        os.environ.get("YOUTUBE_COOKIES_PATH", "")
    ]
    valid_candidates = []
    for c_path in possible_cookie_files:
        if c_path and os.path.exists(c_path) and os.path.getsize(c_path) > 10:
            abs_p = os.path.abspath(c_path)
            if abs_p not in valid_candidates:
                valid_candidates.append(abs_p)

    def cookie_priority(p):
        try:
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                if "LOGIN_INFO" in content and "SID" in content:
                    return 0
                if "LOGIN_INFO" in content:
                    return 1
                if "SID" in content:
                    return 2
        except Exception:
            pass
        return 3

    valid_candidates.sort(key=cookie_priority)

    for c_path in valid_candidates:
        logger.info(f"Using YouTube authentication cookies from file: {c_path}")
        temp_copy = os.path.join(tempfile.gettempdir(), f"ytdlp_cookie_{task_id}_{os.getpid()}.txt")
        try:
            shutil.copyfile(c_path, temp_copy)
            return {"cookiefile": temp_copy, "_temp_cookie": temp_copy}
        except Exception:
            return {"cookiefile": c_path}

    # 2. Check installed browser profiles for logged-in YouTube session
    for browser in ["firefox", "chrome", "chromium", "brave", "edge"]:
        try:
            from yt_dlp.cookies import extract_cookies_from_browser
            jar = extract_cookies_from_browser(browser)
            yt_c = [c for c in jar if "youtube.com" in c.domain or "google.com" in c.domain]
            if any(c.name in ["SID", "SSID", "HSID", "LOGIN_INFO"] for c in yt_c):
                logger.info(f"Using YouTube cookies from browser: {browser}")
                return {"cookiesfrombrowser": (browser, None, None, None)}
        except Exception:
            pass

    return None


def fetch_youtube_oembed(youtube_url: str) -> Dict[str, Any]:
    """Fetches public oEmbed metadata for a YouTube URL (works even on age-restricted videos)."""
    try:
        import urllib.request
        req_url = f"https://www.youtube.com/oembed?url={youtube_url}&format=json"
        req = urllib.request.Request(req_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        logger.debug(f"oEmbed fetch failed for {youtube_url}: {e}")
    return {}


def save_fallback_youtube_intelligence(
    task_id: int, 
    youtube_url: str, 
    video_id: str, 
    title: str, 
    author: str, 
    author_url: str
):
    """Saves partial forensic metadata for age-restricted videos when download requires auth."""
    task_out_dir = Path(f"outputs/{task_id}")
    task_out_dir.mkdir(parents=True, exist_ok=True)
    
    yt_intelligence = {
        "platform": "YouTube",
        "video_id": video_id,
        "video_url": youtube_url,
        "video_title": title,
        "channel_name": author,
        "channel_url": author_url,
        "channel_id": "",
        "view_count": 0,
        "like_count": 0,
        "original_duration_seconds": 0,
        "analyzed_duration_seconds": 0,
        "upload_date": "N/A",
        "description": "Age-restricted content - requires cookies.txt for stream download.",
        "extracted_links": [],
        "telegrams": [],
        "whatsapps": [],
        "referral_links": [],
        "apk_links": [],
        "promo_codes": [],
        "age_restricted": True
    }
    with open(task_out_dir / "youtube_intelligence.json", "w", encoding="utf-8") as f:
        json.dump(yt_intelligence, f, indent=2)

    crawler_forensics_data = {
        "task_id": task_id,
        "url": youtube_url,
        "domain": f"youtube.com/{author}",
        "target_type": "Social Media Video / Influencer Promotion (Age-Restricted)",
        "youtube_intelligence": yt_intelligence,
        "apks": [],
        "legal_intelligence": {
            "company_name": f"Promoter / Channel: {author}",
            "official_telegrams": [],
            "official_whatsapps": [],
            "official_emails": [],
            "registration_number": "N/A",
            "jurisdiction": "Social Media Promotion (YouTube)"
        },
        "social_intelligence": {
            "telegrams": [],
            "whatsapps": [],
            "youtubes": [youtube_url],
            "referral_links": []
        },
        "payment_apis": [],
        "deposit_channels": [],
        "network_endpoints": []
    }
    with open(task_out_dir / "crawler_forensics.json", "w", encoding="utf-8") as f:
        json.dump(crawler_forensics_data, f, indent=2)


def download_and_analyze_youtube_video(
    youtube_url: str,
    task_id: int,
    output_dir: str = "uploads",
    max_duration_sec: int = 300,
    progress_callback=None
) -> Dict[str, Any]:
    """
    Downloads the YouTube video (capped to max_duration_sec for rapid AI frame processing)
    and extracts full influencer & promotional link forensic intelligence.
    """
    os.makedirs(output_dir, exist_ok=True)
    venv_bin = os.path.dirname(sys.executable)
    if venv_bin not in os.environ.get("PATH", ""):
        os.environ["PATH"] = f"{venv_bin}:{os.environ.get('PATH', '')}"

    ffmpeg_bin = os.path.join(venv_bin, "ffmpeg")
    if not os.path.exists(ffmpeg_bin):
        ffmpeg_bin = "ffmpeg"

    video_id = extract_youtube_video_id(youtube_url) or f"yt_{task_id}"
    if video_id and not video_id.startswith("yt_"):
        # Canonicalize to standard youtube.com/watch?v= format so domain cookies match perfectly
        target_download_url = f"https://www.youtube.com/watch?v={video_id}"
    else:
        target_download_url = youtube_url

    temp_template = os.path.join(output_dir, f"{task_id}_%(title).50s.%(ext)s")

    ydl_opts = {
        "format": "bestvideo[height<=720]+bestaudio/best[height<=720]/bestvideo+bestaudio/best/bestvideo/best",
        "outtmpl": temp_template,
        "ffmpeg_location": ffmpeg_bin,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "playlistend": 1,
        "remote_components": ["ejs:github"],
    }

    # Automatically attach cookies if available
    cookie_opts = find_available_cookie_source(task_id=task_id)
    temp_cookie_to_clean = None
    if cookie_opts:
        temp_cookie_to_clean = cookie_opts.pop("_temp_cookie", None)
        ydl_opts.update(cookie_opts)

    logger.info(f"Task #{task_id}: Downloading YouTube video {target_download_url} (max {max_duration_sec}s)...")
    if progress_callback:
        progress_callback("current_phase", "Downloading YouTube Video")

    info_dict = {}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info_dict = ydl.extract_info(target_download_url, download=True)
    except Exception as e:
        err_msg = str(e)
        logger.warning(f"Task #{task_id}: yt-dlp download failed: {err_msg}")

        # Automatic fallback: Check if an existing copy of this video was previously downloaded in uploads/
        cached_video = None
        cached_info = None
        for out_dir in Path("outputs").glob("*"):
            if out_dir.is_dir() and out_dir.name != str(task_id):
                y_info = out_dir / "youtube_intelligence.json"
                if y_info.exists():
                    try:
                        with open(y_info, "r", encoding="utf-8") as f_c:
                            prev_d = json.load(f_c)
                            if prev_d.get("video_id") == video_id:
                                for up_f in Path(output_dir).glob(f"{out_dir.name}_*.*"):
                                    if up_f.is_file() and up_f.stat().st_size > 10000:
                                        cached_video = up_f
                                        cached_info = prev_d
                                        break
                    except Exception:
                        pass
            if cached_video:
                break

        if cached_video and cached_info:
            logger.info(f"Task #{task_id}: Recovered previously recorded video {cached_video} for {video_id}. Proceeding with investigation.")
            clean_part = cached_video.name
            if "_" in clean_part:
                clean_part = "_".join(clean_part.split("_")[1:])
            dest_fn = f"{task_id}_{clean_part}"
            reused_dest = os.path.join(output_dir, dest_fn)
            shutil.copyfile(cached_video, reused_dest)

            out_json = Path(f"outputs/{task_id}/youtube_intelligence.json")
            out_json.parent.mkdir(parents=True, exist_ok=True)
            with open(out_json, "w", encoding="utf-8") as f_out:
                json.dump(cached_info, f_out, indent=2)

            return {
                "video_path": reused_dest,
                "intelligence": cached_info
            }
        
        # Detect YouTube Age Gate / Authentication enforcement
        if any(k in err_msg.lower() for k in ["sign in to confirm your age", "age-restricted", "confirm your age"]):
            # Preserve case metadata via oEmbed
            oembed_data = fetch_youtube_oembed(target_download_url)
            oembed_title = oembed_data.get("title") or f"Age-Restricted Video ({video_id})"
            oembed_author = oembed_data.get("author_name") or "Unknown Channel"
            oembed_author_url = oembed_data.get("author_url") or ""
            
            save_fallback_youtube_intelligence(
                task_id, target_download_url, video_id, oembed_title, oembed_author, oembed_author_url
            )
            
            clean_err = (
                f"YouTube Age-Restricted Content: YouTube requires account authentication to download this video (ID: {video_id}). "
                f"Please export your YouTube cookies to 'cookies.txt' in the project directory, upload them via the Web Investigator tab, or attach the downloaded video file directly."
            )
            raise RuntimeError(clean_err)
        raise RuntimeError(f"YouTube extraction failed: {err_msg}")
    finally:
        if temp_cookie_to_clean and os.path.exists(temp_cookie_to_clean):
            try:
                os.remove(temp_cookie_to_clean)
            except Exception:
                pass

    # Locate downloaded mp4
    downloaded_path = None
    if "requested_downloads" in info_dict and info_dict["requested_downloads"]:
        cand = info_dict["requested_downloads"][0].get("filepath")
        if cand and os.path.exists(cand):
            downloaded_path = cand

    if not downloaded_path:
        for f in os.listdir(output_dir):
            if f.startswith(f"{task_id}_") and f.endswith((".mp4", ".webm", ".mkv")):
                downloaded_path = os.path.join(output_dir, f)
                break

    if not downloaded_path or not os.path.exists(downloaded_path):
        raise RuntimeError(f"Failed to download YouTube video for Task #{task_id} from {youtube_url}")

    # Standardize filename
    clean_title = re.sub(r'[^a-zA-Z0-9_-]', '_', info_dict.get("title", f"video_{task_id}"))[:40]
    ext = os.path.splitext(downloaded_path)[1] or ".mp4"
    final_dest_path = os.path.join(output_dir, f"{task_id}_{clean_title}{ext}")
    if downloaded_path != final_dest_path:
        os.rename(downloaded_path, final_dest_path)
        downloaded_path = final_dest_path

    # Extract forensic intelligence
    title = info_dict.get("title") or "YouTube Evidence Video"
    uploader = info_dict.get("uploader") or info_dict.get("channel") or "Unknown Channel"
    uploader_url = info_dict.get("uploader_url") or info_dict.get("channel_url") or ""
    uploader_id = info_dict.get("channel_id") or info_dict.get("uploader_id") or ""
    view_count = info_dict.get("view_count") or 0
    like_count = info_dict.get("like_count") or 0
    duration = info_dict.get("duration") or 0
    upload_date = info_dict.get("upload_date") or ""
    description = info_dict.get("description") or ""

    if upload_date and len(upload_date) == 8:
        formatted_upload_date = f"{upload_date[6:8]}/{upload_date[4:6]}/{upload_date[0:4]}"
    else:
        formatted_upload_date = upload_date

    link_intel = parse_description_for_forensic_links(description)

    # Compile YouTube Forensic Structure
    yt_intelligence = {
        "platform": "YouTube",
        "video_id": video_id,
        "video_url": youtube_url,
        "video_title": title,
        "channel_name": uploader,
        "channel_url": uploader_url,
        "channel_id": uploader_id,
        "view_count": view_count,
        "like_count": like_count,
        "original_duration_seconds": duration,
        "analyzed_duration_seconds": min(duration, max_duration_sec) if duration else max_duration_sec,
        "upload_date": formatted_upload_date,
        "description": description,
        "extracted_links": link_intel["all_links"],
        "telegrams": link_intel["telegrams"],
        "whatsapps": link_intel["whatsapps"],
        "referral_links": link_intel["referral_links"],
        "apk_links": link_intel["apk_links"],
        "promo_codes": link_intel["promo_codes"]
    }

    # Save to outputs/{task_id}/
    task_out_dir = Path(f"outputs/{task_id}")
    task_out_dir.mkdir(parents=True, exist_ok=True)

    with open(task_out_dir / "youtube_intelligence.json", "w", encoding="utf-8") as f:
        json.dump(yt_intelligence, f, indent=2)

    # Format into standard crawler_forensics.json shape so downstream reports ingest cleanly
    crawler_forensics_data = {
        "task_id": task_id,
        "url": youtube_url,
        "domain": f"youtube.com/{uploader}",
        "target_type": "Social Media Video / Influencer Promotion",
        "youtube_intelligence": yt_intelligence,
        "apks": [{"filename": os.path.basename(u), "source": u, "size_mb": 0.0, "sha256": "N/A"} for u in link_intel["apk_links"]],
        "legal_intelligence": {
            "company_name": f"Promoter / Channel: {uploader}",
            "official_telegrams": link_intel["telegrams"],
            "official_whatsapps": link_intel["whatsapps"],
            "official_emails": [],
            "registration_number": f"Channel ID: {uploader_id}" if uploader_id else "N/A",
            "jurisdiction": "Social Media Promotion (YouTube)"
        },
        "social_intelligence": {
            "telegrams": link_intel["telegrams"],
            "whatsapps": link_intel["whatsapps"],
            "youtubes": [youtube_url],
            "referral_links": link_intel["referral_links"]
        },
        "payment_apis": [],
        "deposit_channels": [],
        "network_endpoints": []
    }

    with open(task_out_dir / "crawler_forensics.json", "w", encoding="utf-8") as f:
        json.dump(crawler_forensics_data, f, indent=2)

    logger.info(f"Task #{task_id}: YouTube video ready at {final_dest_path}. Found {len(link_intel['telegrams'])} Telegrams, {len(link_intel['referral_links'])} Referral links.")

    return {
        "video_path": final_dest_path,
        "metadata": yt_intelligence,
        "clean_filename": os.path.basename(final_dest_path),
        "channel_name": uploader,
        "title": title
    }
