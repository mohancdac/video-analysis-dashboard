import os
import sys
import csv
import sqlite3
import psycopg2
import zipfile

def export_similarity_data():
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    exports_dir = os.path.join(base_dir, "exports")
    os.makedirs(exports_dir, exist_ok=True)
    
    csv_sites_path = os.path.join(exports_dir, "similarity_reference_298_websites.csv")
    csv_links_path = os.path.join(exports_dir, "similarity_top_matches.csv")
    sqlite_db_path = os.path.join(exports_dir, "similarity.db")
    zip_pkg_path = os.path.join(exports_dir, "similarity_database_package.zip")
    
    print("[*] Connecting to PostgreSQL similarity database...")
    conn = psycopg2.connect("postgresql://postgres:postgres@localhost:5432/similarity")
    cur = conn.cursor()
    
    # 1. Export 298 Reference Sites CSV
    print(f"[*] Exporting 298 reference websites to {csv_sites_path}...")
    cur.execute("""
        SELECT 
            s.id, 
            s.domain, 
            s.title, 
            s.first_seen_at, 
            s.last_seen_at,
            COALESCE(string_agg(DISTINCT a.domain, ', '), '') AS aliases,
            COUNT(DISTINCT sv.value_id) AS distinct_feature_values
        FROM features.site s
        LEFT JOIN features.alias a ON a.site_id = s.id
        LEFT JOIN features.site_value sv ON sv.site_id = s.id
        GROUP BY s.id, s.domain, s.title, s.first_seen_at, s.last_seen_at
        ORDER BY s.id ASC;
    """)
    sites_rows = cur.fetchall()
    
    with open(csv_sites_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ID", "Domain", "Title", "First Seen At", "Last Seen At", "Aliases", "Feature Values Count"])
        for r in sites_rows:
            writer.writerow(r)
    print(f"✅ Exported {len(sites_rows)} reference websites to CSV.")

    # 2. Export Top Matches & Cross-Site Linkages CSV
    print(f"[*] Exporting top site similarity linkages to {csv_links_path}...")
    cur.execute("""
        SELECT 
            sa.domain AS site_a,
            sb.domain AS site_b,
            sl.tier,
            sl.operator_score,
            sl.template_score,
            sl.scored_at
        FROM features.site_link sl
        JOIN features.site sa ON sl.site_a = sa.id
        JOIN features.site sb ON sl.site_b = sb.id
        WHERE sl.operator_score > 0 OR sl.template_score > 0
        ORDER BY sl.operator_score DESC, sl.template_score DESC
        LIMIT 5000;
    """)
    links_rows = cur.fetchall()
    with open(csv_links_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Site A", "Site B", "Tier", "Operator Match Score", "Software Match Score", "Scored At"])
        for r in links_rows:
            writer.writerow(r)
    print(f"✅ Exported {len(links_rows)} similarity links to CSV.")

    # 3. Export to Standalone SQLite Database (similarity.db)
    print(f"[*] Exporting features schema to SQLite database: {sqlite_db_path}...")
    if os.path.exists(sqlite_db_path):
        os.remove(sqlite_db_path)
    sq_conn = sqlite3.connect(sqlite_db_path)
    sq_cur = sq_conn.cursor()

    # DDL for SQLite
    sq_cur.execute("""
        CREATE TABLE site (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT UNIQUE NOT NULL,
            title TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        );
    """)
    sq_cur.execute("""
        CREATE TABLE alias (
            domain TEXT PRIMARY KEY,
            site_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """)
    sq_cur.execute("""
        CREATE TABLE site_capture (
            capture_id INTEGER PRIMARY KEY,
            site_id INTEGER,
            status TEXT,
            extractor_version TEXT,
            processed_at TEXT
        );
    """)
    sq_cur.execute("""
        CREATE TABLE value (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            value TEXT NOT NULL,
            UNIQUE(kind, value)
        );
    """)
    sq_cur.execute("""
        CREATE TABLE site_value (
            site_id INTEGER NOT NULL,
            value_id INTEGER NOT NULL,
            first_seen_at TEXT,
            last_seen_at TEXT,
            last_capture_id INTEGER,
            sources TEXT,
            PRIMARY KEY (site_id, value_id)
        );
    """)
    sq_cur.execute("""
        CREATE TABLE site_link (
            site_a INTEGER NOT NULL,
            site_b INTEGER NOT NULL,
            tier TEXT NOT NULL,
            operator_score REAL NOT NULL,
            template_score REAL NOT NULL,
            evidence TEXT,
            scored_at TEXT NOT NULL,
            PRIMARY KEY (site_a, site_b)
        );
    """)
    sq_cur.execute("CREATE INDEX idx_site_domain ON site(domain);")
    sq_cur.execute("CREATE INDEX idx_site_link_a ON site_link(site_a);")
    sq_cur.execute("CREATE INDEX idx_site_link_b ON site_link(site_b);")

    # Populate site
    cur.execute("SELECT id, domain, title, first_seen_at, last_seen_at FROM features.site;")
    for r in cur.fetchall():
        sq_cur.execute("INSERT INTO site VALUES (?, ?, ?, ?, ?);", (r[0], r[1], r[2], str(r[3]), str(r[4])))

    # Populate alias
    cur.execute("SELECT domain, site_id, reason, created_at FROM features.alias;")
    for r in cur.fetchall():
        sq_cur.execute("INSERT INTO alias VALUES (?, ?, ?, ?);", (r[0], r[1], r[2], str(r[3])))

    # Populate site_capture
    cur.execute("SELECT capture_id, site_id, status, extractor_version, processed_at FROM features.site_capture;")
    for r in cur.fetchall():
        sq_cur.execute("INSERT INTO site_capture VALUES (?, ?, ?, ?, ?);", (r[0], r[1], r[2], r[3], str(r[4])))

    # Populate value
    cur.execute("SELECT id, kind, value FROM features.value;")
    for r in cur.fetchall():
        sq_cur.execute("INSERT INTO value VALUES (?, ?, ?);", (r[0], r[1], r[2]))

    # Populate site_value
    import json
    cur.execute("SELECT site_id, value_id, first_seen_at, last_seen_at, last_capture_id, sources FROM features.site_value;")
    for r in cur.fetchall():
        src_str = json.dumps(r[5]) if r[5] else "[]"
        sq_cur.execute("INSERT INTO site_value VALUES (?, ?, ?, ?, ?, ?);", (r[0], r[1], str(r[2]), str(r[3]), r[4], src_str))

    # Populate site_link
    cur.execute("SELECT site_a, site_b, tier, operator_score, template_score, evidence, scored_at FROM features.site_link;")
    for r in cur.fetchall():
        ev_str = json.dumps(r[5]) if r[5] else "[]"
        sq_cur.execute("INSERT INTO site_link VALUES (?, ?, ?, ?, ?, ?, ?);", 
                       (r[0], r[1], r[2], r[3], r[4], ev_str, str(r[6])))



    sq_conn.commit()
    sq_conn.close()
    conn.close()
    sq_size_mb = os.path.getsize(sqlite_db_path) / (1024 * 1024)
    print(f"✅ Exported SQLite similarity database ({sq_size_mb:.2f} MB)")

    # 4. Create ZIP package
    print(f"[*] Packaging into {zip_pkg_path}...")
    with zipfile.ZipFile(zip_pkg_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(csv_sites_path, "similarity_reference_298_websites.csv")
        z.write(csv_links_path, "similarity_top_matches.csv")
        z.write(sqlite_db_path, "similarity.db")
        sql_gz = os.path.join(exports_dir, "similarity_db_dump.sql.gz")
        if os.path.exists(sql_gz):
            z.write(sql_gz, "similarity_db_dump.sql.gz")
            
    zip_size_mb = os.path.getsize(zip_pkg_path) / (1024 * 1024)
    print(f"✅ Generated Similarity Database Package: {zip_pkg_path} ({zip_size_mb:.2f} MB)")

if __name__ == "__main__":
    export_similarity_data()
