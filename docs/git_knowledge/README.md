# Comprehensive Git & Version Control Master Guide
> **Dedicated Knowledge Base for Software Developers, Tech Lead Discussions & Junior Mentorship**

Welcome to the internal Git Knowledge Base. This directory contains deep-dive guides, workflow diagrams, and troubleshooting playbooks tailored specifically to our project architecture (Dual Remotes: CDAC GitLab + Personal GitHub) and industry-standard software engineering practices.

---

## Guide Index

| File | Topic & Target Audience | Key Takeaways |
| :--- | :--- | :--- |
| **[`01_DUAL_REMOTE_ARCHITECTURE.md`](./01_DUAL_REMOTE_ARCHITECTURE.md)** | **Project Architecture & Dual Remotes**<br>*(CDAC GitLab vs Personal GitHub)* | How our Monorepo vs Subtree works, when to push to which remote, office ethernet constraints, and how `push-github.sh` operates under the hood. |
| **[`02_AUTHENTICATION_AND_CREDENTIALS.md`](./02_AUTHENTICATION_AND_CREDENTIALS.md)** | **Security & Authentication**<br>*(SSH Keys, PAT Tokens, Credential Storage)* | Why passwords fail, how Personal Access Tokens (PATs) work, configuring SSH keys, and managing credentials permanently. |
| **[`03_DAILY_DEVELOPER_WORKFLOW.md`](./03_DAILY_DEVELOPER_WORKFLOW.md)** | **Everyday Professional Developer Workflow**<br>*(Staging, Commits, Branches, History)* | Industry-standard Conventional Commits, diffing changes, clean branching strategies, and inspecting history like a senior engineer. |
| **[`04_SENIOR_TROUBLESHOOTING_AND_RESCUE.md`](./04_SENIOR_TROUBLESHOOTING_AND_RESCUE.md)** | **Emergency Rescue & Fixing Mistakes**<br>*(Reset, Revert, Stash, Reflog, Conflict Resolution)* | How to unstage, undo commits, recover deleted branches with `git reflog`, fix merge conflicts, and recover from any Git accident. |
| **[`05_TECH_LEAD_AND_JUNIOR_MENTORSHIP_FAQS.md`](./05_TECH_LEAD_AND_JUNIOR_MENTORSHIP_FAQS.md)** | **Leadership & Mentorship Handbook**<br>*(Explaining Git to Juniors & Answering Tech Leads)* | Visual models (Working Directory ➔ Staging ➔ Local Repo ➔ Remote), Rebase vs Merge debate, and answers to common architectural interview/review questions. |

---

## ⚡ 60-Second Quick Command Cheatsheet

### 1. Pushing to Our Remotes (GitLab & GitHub)
```bash
# Push to Personal GitHub (from home or office via automated subtree split):
cd /home/satyam/gaming-app-analysis
./push-github.sh "feat(dashboard): description of your changes"

# Push to CDAC GitLab (REQUIRES office ethernet connection):
git push origin main

# 🔥 If GitLab rejects push: "[rejected] main -> main (fetch first)":
# (Means teammates pushed commits to origin/main while you were working)
git fetch origin
git log HEAD..origin/main --oneline     # Review teammates' incoming commits
git pull --rebase origin main            # Replays your commit on top of their work (0 merge bubble!)
git push origin main                     # Pushes cleanly to GitLab
```

### 2. Inspecting State & Changes
```bash
# Clean status check
git status

# Compact status check
git status -s

# View exact unstaged line changes
git diff

# View staged changes (ready to commit)
git diff --cached

# Compact, visual commit history
git log --oneline --graph --decorate -n 15
```

### 3. Everyday Staging & Commits
```bash
# Stage specific files (recommended over blind git add .)
git add video-analysis-dashboard/api.py \
        video-analysis-dashboard/frontend/src/components/DashboardView.tsx

# Commit with a structured Conventional Commit message:
git commit -m "feat(api-capture): add network endpoints capture tab and stream validation"

# Temporarily save uncommitted work to switch branches or pull:
git stash push -m "WIP: working on new feature"
git stash pop
```

### 4. Fixing Mistakes & Port Conflicts
```bash
# Change the last commit message or add forgotten files into previous commit:
git commit --amend -m "feat(new-module): updated message"

# Undo last commit but KEEP all files modified in working directory:
git reset --soft HEAD~1

# View history of all Git actions (to recover lost commits/branches):
git reflog

# 🛑 Kill process holding port 8000 or 3000 ([Errno 98] Address already in use):
fuser -k 8000/tcp
fuser -k 3000/tcp
```
