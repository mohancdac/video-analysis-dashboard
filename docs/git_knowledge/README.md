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

### 1. Pushing to Our Remotes
```bash
# Push to Personal GitHub (from home or office)
cd /home/satyam/gaming-app-analysis
./push-github.sh "your commit message"

# Push to CDAC GitLab (REQUIRES office ethernet connection)
git push origin main
# Or push feature branch to GitLab:
git push origin feat/your-feature-branch
```

### 2. Inspecting State & Changes
```bash
# Clean status check
git status

# View unstaged code changes
git diff

# View staged code changes (ready to commit)
git diff --cached

# Compact, visual commit history
git log --oneline --graph --decorate -n 15
```

### 3. Everyday Work
```bash
# Stage specific files or entire folder
git add video-analysis-dashboard/

# Commit with a structured message
git commit -m "feat(module): description of changes"

# Temporarily save uncommitted work to switch branches
git stash
git stash pop
```

### 4. Fixing Mistakes
```bash
# Change the last commit message or add forgotten files
git commit --amend

# Undo last commit but KEEP all files modified in working directory
git reset --soft HEAD~1

# View history of all Git actions (to recover lost commits/branches)
git reflog
```
