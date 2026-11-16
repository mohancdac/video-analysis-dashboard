# C-DAC Video Analysis & Forensic Intelligence Framework
## Turnkey Docker Database Hosting Guide (Zero-Maintenance Team Setup)

> **Question**: *"Can anyone host that Docker in case I am not available for the database?"*  
> **Answer**: **YES, absolutely!** Anyone on the team (or a common lab PC/server) can host the entire database using Docker with **just one command**. 

The Docker configuration automatically:
1. Spawns an isolated PostgreSQL 15 server.
2. Auto-creates **both** required databases:
   * **`video_analysis_db`**: All 630+ historical cases, user scorecards, banking intelligence, and court reports.
   * **`similarity`**: All 297+ reference websites, technical fingerprint features, and 248k crawl calls.
3. Automatically restores all records from the pre-bundled compressed dumps (`exports/video_analysis_db_dump.sql.gz` & `exports/similarity_db_dump.sql.gz`).
4. Persists all changes in a dedicated Docker volume (`video_analysis_pgdata`).

---

## 🚀 Two Ways to Deploy

### Option 1: Shared Lab Server Mode (One Host for the Whole Team) — **BEST TEAM WORKFLOW**
One teammate (e.g., Ajay) or a common lab desktop runs the Docker database container. Everyone on the C-DAC office Wi-Fi / LAN connects to it simultaneously.

```
                    ┌──────────────────────────────────────────────┐
                    │   Shared Lab PC / Host Machine (e.g. 10.244.1.80) │
                    │   Runs: docker-compose up -d db              │
                    │   Port: 5432                                 │
                    │   Holds: video_analysis_db + similarity      │
                    └──────────────────────┬───────────────────────┘
                                           │
             ┌─────────────────────────────┼─────────────────────────────┐
             ▼                             ▼                             ▼
┌─────────────────────────┐   ┌─────────────────────────┐   ┌─────────────────────────┐
│ Teammate A Laptop       │   │ Teammate B Laptop       │   │ Satyam's Laptop         │
│ .env pointing to:       │   │ .env pointing to:       │   │ .env pointing to:       │
│ 10.244.1.80:5432        │   │ 10.244.1.80:5432        │   │ 10.244.1.80:5432        │
└─────────────────────────┘   └─────────────────────────┘   └─────────────────────────┘
```

**Why this is the best**:
* **Nobody else needs to install PostgreSQL**.
* Every investigation, report, or case created by any team member is **instantly shared in real-time** across everyone's dashboard!

---

### Option 2: Local Laptop Mode (Independent / Offline)
A team member runs the Docker container locally on their own laptop:
* No native PostgreSQL required.
* Completely self-contained and offline.

---

## 📋 Command-by-Command Host Setup

### Step 1: Start the Docker Database (1 Command)
From the project root:

```bash
# Using the automated helper script:
./scripts/start_database_docker.sh start

# OR using standard docker-compose:
docker-compose up -d db
```

---

### Step 2: Verify Automatic Restoration
Check the initialization logs to verify that both databases were restored:

```bash
docker-compose logs -f db
```
*Expected log output*:
```text
=== Initializing Video Analysis & Similarity Databases ===
[1/3] Creating 'similarity' database...
[2/3] Restoring 'video_analysis_db' (630+ cases)...
  -> video_analysis_db restored successfully from .sql.gz!
[3/3] Restoring 'similarity' database (297 reference websites)...
  -> similarity database restored successfully from .sql.gz!
=== Both Databases Initialized Successfully! ===
```
*(Press `Ctrl+C` to exit log tailing; the database continues running in the background).*

---

### Step 3: Find the Host Machine's IP Address (For Shared Team Mode)
On the machine running Docker, find its local network IP:
```bash
hostname -I | awk '{print $1}'
# Example output: 10.244.1.85 (or 192.168.1.15)
```

---

### Step 4: Configure Teammates' Laptops (`.env`)

#### **If Connecting to the Shared Host (e.g. `10.244.1.85`)**:
In each teammate's `.env` file:
```ini
# --- Connect to Shared Docker Database Host ---
DATABASE_URL=postgresql://postgres:postgres@10.244.1.85:5432/video_analysis_db
COLLECTOR_DATABASE_URL=postgresql://postgres:postgres@10.244.1.85:5432/similarity
```

#### **If Running Locally on Their Own Laptop**:
```ini
# --- Connect to Local Docker Database ---
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/video_analysis_db
COLLECTOR_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/similarity
```

---

## 🛠️ Management & Handy Commands

| Action | Command |
| :--- | :--- |
| **Check container status** | `docker ps --filter "name=video_analysis_postgres"` |
| **View logs** | `docker-compose logs -f db` |
| **Stop container** | `docker-compose stop db` |
| **Restart container** | `docker-compose restart db` |
| **Wipe volume & rebuild clean** | `docker-compose down -v && docker-compose up -d db` |

---

## 🔒 Port Conflict Handling (If Port 5432 is Already Taken)
If the host machine already has a native PostgreSQL service running on port 5432, run:
```bash
POSTGRES_PORT=5433 docker-compose up -d db
```
Teammates simply connect via port `5433`:
```ini
DATABASE_URL=postgresql://postgres:postgres@10.244.1.85:5433/video_analysis_db
COLLECTOR_DATABASE_URL=postgresql://postgres:postgres@10.244.1.85:5433/similarity
```
