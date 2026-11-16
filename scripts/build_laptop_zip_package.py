import os
import sys
import zipfile

def build_laptop_package():
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    exports_dir = os.path.join(base_dir, "exports")
    os.makedirs(exports_dir, exist_ok=True)
    
    zip_path = os.path.join(exports_dir, "video_analysis_framework_package.zip")
    
    exclude_dirs = {
        "venv", "node_modules", ".next", "outputs", "temp_videos",
        "uploads", "video_projects", "exports", ".git", "__pycache__",
        ".logs", ".pids", ".scratch", "scratch", "test1", "test2", "test3"
    }
    
    archive_prefix = "video-analysis-dashboard"
    count = 0
    
    print(f"[*] Packaging framework from {base_dir} into {zip_path}...")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, dirs, files in os.walk(base_dir):
            # Prune excluded directories
            dirs[:] = [d for d in dirs if d not in exclude_dirs and not d.startswith(".")]
            
            rel_dir = os.path.relpath(root, base_dir)
            if any(part in exclude_dirs for part in rel_dir.split(os.sep)):
                continue
            if "node_modules" in rel_dir or ".next" in rel_dir:
                continue

            for f in files:
                # Exclude media, logs, and large archives
                if f.endswith((".zip", ".tar.gz", ".dump", ".pyc", ".mp4", ".webm", ".avi", ".mov", ".log")):
                    continue
                if f.startswith(".") and f != ".env.example":
                    continue
                if f == "video_analysis.db":
                    # We will explicitly package the clean exported DB
                    continue
                
                fp = os.path.join(root, f)
                rel_path = os.path.relpath(fp, base_dir)
                
                # Double check node_modules / .next
                if "node_modules" in rel_path or ".next" in rel_path:
                    continue
                
                arcname = os.path.join(archive_prefix, rel_path)
                z.write(fp, arcname)
                count += 1
                
        # Package pre-configured .env and standalone SQLite database with 630+ cases
        db_src = os.path.join(exports_dir, "video_analysis_export.db")
        if os.path.exists(db_src):
            z.write(db_src, os.path.join(archive_prefix, "video_analysis.db"))
            z.write(db_src, os.path.join(archive_prefix, "video_analysis_export.db"))
            count += 2
            print("  [+] Bundled zero-config historical database (video_analysis.db with 630 cases)")
            
        env_example = os.path.join(base_dir, ".env.example")
        if os.path.exists(env_example):
            z.write(env_example, os.path.join(archive_prefix, ".env"))
            count += 1
            print("  [+] Bundled pre-configured .env ready for instant run")

    sz_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f"✅ Generated portable package: {zip_path}")
    print(f"   • Total Files: {count}")
    print(f"   • Package Size: {sz_mb:.2f} MB")
    print(f"   • Root Folder: {archive_prefix}/")
    return zip_path

if __name__ == "__main__":
    build_laptop_package()
