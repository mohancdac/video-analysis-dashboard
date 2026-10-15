# Project Git Architecture: Dual Remote Management
> **Understanding Monorepo Subtrees, CDAC GitLab (origin), and Personal GitHub (github)**

In our enterprise setup, we maintain a dual-remote architecture. Understanding this structure allows you to explain it clearly to tech leads, ensure zero data loss, and mentor junior developers.

---

## 1. High-Level Architecture Overview

Our local repository has two different destinations with different scopes and network requirements:

```mermaid
graph TD
    LocalRepo["Local Monorepo (/home/satyam/gaming-app-analysis)"]
    
    LocalRepo -->|"Full Monorepo (Requires Office Ethernet)"| CDAC["CDAC GitLab (origin)<br/>git-hyd.hyderabad.cdac.in"]
    LocalRepo -->|"Subtree Split: video-analysis-dashboard only<br/>(Works Anywhere: Home / Hotspot / Office)"| GitHub["Personal GitHub (github)<br/>github.com/sahusatyam050"]
```

### The Two Remotes Defined

| Remote Name | Remote URL | Scope | Network Requirement |
| :--- | :--- | :--- | :--- |
| **`origin`** | `https://git-hyd.hyderabad.cdac.in/e-security/gaming-app-analysis.git` | **Full Monorepo** (Contains all apps, root configs, and `video-analysis-dashboard/`) | **CDAC Office Ethernet / Internal Network Only**. Will fail when working from home or mobile hotspot. |
| **`github`** | `https://github.com/sahusatyam050/video-analysis-dashboard.git` | **Standalone App** (Root of repo is `video-analysis-dashboard/`) | **Public Internet** (Works anywhere: home Wi-Fi, mobile hotspot, office). |

---

## 2. Why We Can't Just Run `git push github main`

A common question from juniors: *"Why do we need a special script instead of running `git push github main`?"*

### The Folder Structure Difference:
- On your local machine, `video-analysis-dashboard` is a **subdirectory** inside `gaming-app-analysis`.
- On your personal GitHub, you want `video-analysis-dashboard` to be the **root of the repository** (so that `package.json`, `api.py`, etc., sit at `/`, not inside a nested subfolder).

If you pushed `main` directly to GitHub, GitHub would receive the entire monorepo with nested folders, breaking your standalone GitHub repo structure and history!

---

## 3. How `push-github.sh` Solves This (Subtree Split Under the Hood)

The `./push-github.sh` script automates a technique called **Git Subtree Splitting**:

```mermaid
sequenceDiagram
    participant Dev as You (Local Workspace)
    participant Script as push-github.sh
    participant Git as Local Git Engine
    participant GitHub as Remote GitHub

    Dev->>Script: ./push-github.sh "commit message"
    Script->>Git: git add video-analysis-dashboard/ && git commit
    Script->>Git: git subtree split --prefix="video-analysis-dashboard" -b _gh_sync
    Note over Git: Extracts ONLY commits modifying video-analysis-dashboard<br/>Rewrites filepaths so video-analysis-dashboard becomes root (/)
    Script->>GitHub: git push -f github _gh_sync:main
    GitHub-->>Script: Push Accepted (0e7d893..55df9a1)
    Script->>Git: git branch -D _gh_sync
    Note over Git: Temporary sync branch cleaned up
    Script-->>Dev: SUCCESS: video-analysis-dashboard is synced!
```

### The 4 Crucial Commands Explained:
1. **`git add video-analysis-dashboard && git commit -m "..."`**:
   Records all your latest changes in the local monorepo `main` branch.
2. **`git subtree split --prefix="video-analysis-dashboard" -b _gh_sync`**:
   Git traverses commit history, isolates changes touching `video-analysis-dashboard/`, rewrites root paths, and packages them onto a temporary local branch called `_gh_sync`.
3. **`git push -f github _gh_sync:main`**:
   Pushes the isolated branch `_gh_sync` to the remote branch `main` on your GitHub repository.
4. **`git branch -D _gh_sync`**:
   Deletes the temporary branch to keep your local branch list clean.

---

## 4. How to Push to Each Remote (Step-by-Step)

### Scenario A: Working from Home / Hotspot ➔ Push to GitHub
Since CDAC GitLab is unreachable outside the office network, you push to your personal GitHub:

```bash
# 1. Navigate to repo root
cd /home/satyam/gaming-app-analysis

# 2. Run the push script with a descriptive message
./push-github.sh "update(reporting): overhaul docx template and crawler auth"
```

### Scenario B: In Office on CDAC Ethernet ➔ Push to CDAC GitLab
When you are on the office internal network:

```bash
# 1. Verify you are on office ethernet and check git status
git status

# 2. Check commits ahead of CDAC GitLab
git log --oneline origin/main..main

# 3. Push all committed changes to CDAC GitLab
git push origin main
```

#### 🚨 What If Push Is Rejected: `[rejected] main -> main (fetch first)`?
If teammates (e.g. Vedant, Ajay) pushed commits to `origin/main` while you were coding, GitLab will protect history and reject your push:
```text
To git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git
 ! [rejected]        main -> main (fetch first)
error: failed to push some refs to 'git@git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git'
hint: Updates were rejected because the remote contains work that you do not have locally.
```

**The Senior Developer Solution (Clean Rebase)**:
```bash
# 1. Fetch remote commits to see what colleagues pushed
git fetch origin

# 2. Inspect incoming commits
git log HEAD..origin/main --oneline

# 3. Rebase your new local commits cleanly ON TOP of incoming commits
git pull --rebase origin main

# 4. Push directly to GitLab (now it is a fast-forward!)
git push origin main
```
> **Why `pull --rebase` instead of `pull`?**  
> Plain `git pull` creates an unnecessary, messy merge commit (e.g. *"Merge branch 'main' of git-hyd..."*).  
> Running `git pull --rebase` keeps the project history **100% linear and clean** by lifting your commits and reapplying them directly at the top.

### Scenario C: Syncing Changes Pulling from CDAC GitLab
To pull colleagues' updates when you don't have uncommitted work:

```bash
# Fetch and rebase cleanly in one step
git pull --rebase origin main
```

---

## 5. Verifying Your Remotes

To verify which URLs are configured at any time:
```bash
git remote -v
```
Output:
```text
github    https://github.com/sahusatyam050/video-analysis-dashboard.git (fetch)
github    https://github.com/sahusatyam050/video-analysis-dashboard.git (push)
origin    https://git-hyd.hyderabad.cdac.in/e-security/gaming-app-analysis.git (fetch)
origin    https://git-hyd.hyderabad.cdac.in/e-security/gaming-app-analysis.git (push)
```

To see which branch tracks what:
```bash
git branch -vv
```
