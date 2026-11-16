import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
import gzip
import zipfile
import csv
import sqlite3
from datetime import datetime, timezone
from sqlalchemy import text
from database import engine

EXPORT_DIR = "exports"
os.makedirs(EXPORT_DIR, exist_ok=True)

TABLES_ORDER = ["users", "video_tasks", "analysis_summaries", "video_segments"]

def export_sql_dump():
    """Exports a PostgreSQL compatible .sql and .sql.gz dump."""
    sql_file = os.path.join(EXPORT_DIR, "video_analysis_db_dump.sql")
    gz_file = os.path.join(EXPORT_DIR, "video_analysis_db_dump.sql.gz")
    
    print(f"[*] Generating PostgreSQL SQL dump -> {sql_file}...")
    with engine.connect() as conn, open(sql_file, "w", encoding="utf-8") as f:
        f.write("-- =========================================================\n")
        f.write(f"-- Video Analysis & Forensic Intel Database Backup\n")
        f.write(f"-- Timestamp: {datetime.now(timezone.utc).isoformat()}\n")
        f.write("-- =========================================================\n\n")
        f.write("BEGIN;\n\n")

        # Table DDL
        f.write("""
CREATE TABLE IF NOT EXISTS users (
    id VARCHAR PRIMARY KEY,
    name VARCHAR NOT NULL,
    username VARCHAR NOT NULL,
    email VARCHAR,
    password VARCHAR NOT NULL,
    role VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    joined_date VARCHAR,
    last_login VARCHAR,
    login_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS video_tasks (
    id SERIAL PRIMARY KEY,
    original_filename VARCHAR NOT NULL,
    video_length_seconds DOUBLE PRECISION,
    status VARCHAR NOT NULL DEFAULT 'pending',
    progress DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    processing_time_seconds DOUBLE PRECISION,
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP WITH TIME ZONE,
    complaint_id VARCHAR,
    job_id VARCHAR,
    target_id VARCHAR,
    complaint_date VARCHAR,
    target_url TEXT,
    investigator_name VARCHAR,
    investigator_username VARCHAR
);

CREATE TABLE IF NOT EXISTS analysis_summaries (
    id SERIAL PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES video_tasks(id) ON DELETE CASCADE UNIQUE,
    final_verdict_report_txt TEXT,
    betting_segment_scores JSONB,
    crypto_betting_attribution JSONB,
    metadata_json JSONB
);

CREATE TABLE IF NOT EXISTS video_segments (
    id SERIAL PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES video_tasks(id) ON DELETE CASCADE,
    segment_index INTEGER NOT NULL,
    start_time DOUBLE PRECISION NOT NULL,
    end_time DOUBLE PRECISION NOT NULL,
    qr_detected BOOLEAN NOT NULL DEFAULT FALSE,
    banking_context DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    crypto_context DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    transaction_likely DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    proof_frame_path VARCHAR,
    ai_summary TEXT
);

CREATE INDEX IF NOT EXISTS idx_video_tasks_complaint_id ON video_tasks(complaint_id);
CREATE INDEX IF NOT EXISTS idx_video_tasks_job_id ON video_tasks(job_id);
CREATE INDEX IF NOT EXISTS idx_video_segments_task_id ON video_segments(task_id);

\n""")

        total_rows = 0
        for t in TABLES_ORDER:
            rows = conn.execute(text(f"SELECT * FROM {t} ORDER BY id ASC")).fetchall()
            cols_info = conn.execute(text(f"SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '{t}' ORDER BY ordinal_position")).fetchall()
            col_names = [c[0] for c in cols_info]
            col_list_str = ", ".join(col_names)
            
            f.write(f"-- Dumping table '{t}': {len(rows)} records\n")
            for r in rows:
                row_dict = dict(r._mapping)
                vals = []
                for col in col_names:
                    v = row_dict.get(col)
                    if v is None:
                        vals.append("NULL")
                    elif isinstance(v, (int, float)):
                        vals.append(str(v))
                    elif isinstance(v, bool):
                        vals.append("TRUE" if v else "FALSE")
                    elif isinstance(v, (dict, list)):
                        s = json.dumps(v).replace("'", "''")
                        vals.append(f"'{s}'::jsonb")
                    else:
                        s = str(v).replace("'", "''")
                        vals.append(f"'{s}'")
                vals_str = ", ".join(vals)
                f.write(f"INSERT INTO {t} ({col_list_str}) VALUES ({vals_str});\n")
            f.write("\n")
            total_rows += len(rows)

        # Sync sequences
        f.write("""
SELECT setval('video_tasks_id_seq', COALESCE((SELECT MAX(id) FROM video_tasks), 1), true);
SELECT setval('analysis_summaries_id_seq', COALESCE((SELECT MAX(id) FROM analysis_summaries), 1), true);
SELECT setval('video_segments_id_seq', COALESCE((SELECT MAX(id) FROM video_segments), 1), true);
COMMIT;
""")

    with open(sql_file, "rb") as f_in, gzip.open(gz_file, "wb") as f_out:
        f_out.writelines(f_in)
        
    raw_mb = os.path.getsize(sql_file) / (1024 * 1024)
    gz_mb = os.path.getsize(gz_file) / (1024 * 1024)
    print(f"  [+] SQL Dump: {sql_file} ({raw_mb:.2f} MB)")
    print(f"  [+] Compressed: {gz_file} ({gz_mb:.2f} MB, {total_rows} total rows)")
    return sql_file, gz_file


def export_sqlite_db():
    """Exports a self-contained SQLite .db file ready for DB Browser / portable deployment."""
    sqlite_file = os.path.join(EXPORT_DIR, "video_analysis_export.db")
    if os.path.exists(sqlite_file):
        os.remove(sqlite_file)
        
    print(f"[*] Generating portable SQLite database -> {sqlite_file}...")
    sq_conn = sqlite3.connect(sqlite_file)
    sq_cur = sq_conn.cursor()

    sq_cur.executescript("""
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    username TEXT NOT NULL,
    email TEXT,
    password TEXT NOT NULL,
    role TEXT NOT NULL,
    status TEXT NOT NULL,
    joined_date TEXT,
    last_login TEXT,
    login_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS video_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_filename TEXT NOT NULL,
    video_length_seconds REAL,
    status TEXT NOT NULL DEFAULT 'pending',
    progress REAL NOT NULL DEFAULT 0.0,
    processing_time_seconds REAL,
    error_message TEXT,
    created_at TEXT,
    completed_at TEXT,
    complaint_id TEXT,
    job_id TEXT,
    target_id TEXT,
    complaint_date TEXT,
    target_url TEXT,
    investigator_name TEXT,
    investigator_username TEXT
);

CREATE TABLE IF NOT EXISTS analysis_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL UNIQUE,
    final_verdict_report_txt TEXT,
    betting_segment_scores TEXT,
    crypto_betting_attribution TEXT,
    metadata_json TEXT,
    FOREIGN KEY (task_id) REFERENCES video_tasks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS video_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    segment_index INTEGER NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    qr_detected INTEGER NOT NULL DEFAULT 0,
    banking_context REAL NOT NULL DEFAULT 0.0,
    crypto_context REAL NOT NULL DEFAULT 0.0,
    transaction_likely REAL NOT NULL DEFAULT 0.0,
    proof_frame_path TEXT,
    ai_summary TEXT,
    FOREIGN KEY (task_id) REFERENCES video_tasks(id) ON DELETE CASCADE
);
""")

    with engine.connect() as pg_conn:
        for t in TABLES_ORDER:
            rows = pg_conn.execute(text(f"SELECT * FROM {t} ORDER BY id ASC")).fetchall()
            if not rows:
                continue
            cols_info = pg_conn.execute(text(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{t}' ORDER BY ordinal_position")).fetchall()
            col_names = [c[0] for c in cols_info]
            placeholders = ", ".join(["?"] * len(col_names))
            col_names_str = ", ".join(col_names)
            
            insert_batch = []
            for r in rows:
                d = dict(r._mapping)
                vals = []
                for c in col_names:
                    v = d.get(c)
                    if isinstance(v, (dict, list)):
                        vals.append(json.dumps(v))
                    elif isinstance(v, datetime):
                        vals.append(v.isoformat())
                    elif isinstance(v, bool):
                        vals.append(1 if v else 0)
                    else:
                        vals.append(v)
                insert_batch.append(vals)

            sq_cur.executemany(f"INSERT INTO {t} ({col_names_str}) VALUES ({placeholders})", insert_batch)
            sq_conn.commit()

    sq_conn.close()
    db_mb = os.path.getsize(sqlite_file) / (1024 * 1024)
    print(f"  [+] Portable SQLite Database: {sqlite_file} ({db_mb:.2f} MB)")
    return sqlite_file


def export_csv_bundle():
    """Exports each table as CSV packed into a zip archive for Excel / Sheets analysis."""
    zip_path = os.path.join(EXPORT_DIR, "video_analysis_tables_csv.zip")
    print(f"[*] Generating CSV spreadsheet package -> {zip_path}...")
    
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf, engine.connect() as pg_conn:
        for t in TABLES_ORDER:
            rows = pg_conn.execute(text(f"SELECT * FROM {t} ORDER BY id ASC")).fetchall()
            cols_info = pg_conn.execute(text(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{t}' ORDER BY ordinal_position")).fetchall()
            col_names = [c[0] for c in cols_info]
            
            csv_str_lines = []
            output_io = []
            
            # Write header
            import io
            s_buf = io.StringIO()
            writer = csv.writer(s_buf)
            writer.writerow(col_names)
            for r in rows:
                d = dict(r._mapping)
                row_vals = []
                for c in col_names:
                    v = d.get(c)
                    if isinstance(v, (dict, list)):
                        row_vals.append(json.dumps(v))
                    else:
                        row_vals.append(v)
                writer.writerow(row_vals)
            
            zipf.writestr(f"{t}.csv", s_buf.getvalue())

    zip_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f"  [+] CSV Package (ZIP): {zip_path} ({zip_mb:.2f} MB)")
    return zip_path


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 Video Analysis Platform - Database Exporter")
    print("=" * 60)
    export_sql_dump()
    export_sqlite_db()
    export_csv_bundle()
    print("=" * 60)
    print("✅ All database exports completed successfully in the ./exports/ folder!")
