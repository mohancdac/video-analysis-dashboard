# Daily Professional Developer Git Workflow
> **The 4 Areas of Git, Conventional Commits, Diffing, and Branching Strategies**

This guide outlines the standard operating procedures used by senior software engineers in production teams.

---

## 1. The 4 Stages of Git

Every file in a Git project lives in one of four states:

```mermaid
graph LR
    subgraph Local Machine
        WD["1. Working Directory<br/>(Files on Disk)"]
        SA["2. Staging Area (Index)<br/>(Prepared Snapshots)"]
        LR["3. Local Repository<br/>(.git database)"]
    end
    subgraph Remote Server
        RR["4. Remote Repository<br/>(GitLab / GitHub)"]
    end

    WD -->|"git add"| SA
    SA -->|"git commit"| LR
    LR -->|"git push"| RR
    RR -->|"git fetch / pull"| LR
    LR -->|"git checkout / restore"| WD
```

| Area | Command to Move To Next Area | What it Represents |
| :--- | :--- | :--- |
| **1. Working Directory** | `git add <file>` | Real files you edit in VS Code or IDE. |
| **2. Staging Area (Index)** | `git commit -m "..."` | The sandbox staging room preparing the next commit. |
| **3. Local Repository** | `git push <remote> <branch>` | Committed permanently in your local history (`.git`). |
| **4. Remote Repository** | `git fetch` / `git pull` | Stored on GitLab or GitHub server for team sharing. |

---

## 2. Inspecting Changes: Status & Diffs

Before staging or committing, inspect what you changed:

```bash
# See which files are modified, untracked, or staged
git status

# Compact format:
git status -s
# ?? = untracked, M = modified, A = added/staged

# View exact line changes in unstaged files
git diff

# View changes that are STAGED (ready for commit)
git diff --staged
# (or git diff --cached)

# Compare your working branch against another branch
git diff main..feature-branch
```

---

## 3. Writing Standard Commit Messages (Conventional Commits)

Professional teams use the **Conventional Commits** specification. This makes git logs readable, searchable, and allows automated changelog generation.

### Format:
```text
<type>(<scope>): <short description in imperative mood>

[optional body explaining WHY, not WHAT]
[optional footer referencing issue/task ID]
```

### Standard Commit Types:

| Type | When to Use | Example |
| :--- | :--- | :--- |
| **`feat`** | A new feature for the user or system | `feat(reporting): add Annexure I device environment table` |
| **`fix`** | A bug fix | `fix(crawler): prevent duplicate login submit clicks` |
| **`refactor`** | Code refactoring without changing behavior | `refactor(cashier): split network parser into helper classes` |
| **`perf`** | Performance improvement | `perf(ocr): speed up QR code frame scanning with multiprocessing` |
| **`docs`** | Documentation only changes | `docs(git): add dual-remote architecture cheatsheet` |
| **`chore`** | Maintenance, dependencies, build scripts | `chore(deps): update playwright and fastapi dependencies` |
| **`test`** | Adding or correcting unit/integration tests | `test(api): add unit tests for report generation endpoint` |

---

## 4. Modern Branching Workflow

Modern Git uses `git switch` and `git restore` (introduced in Git 2.23 to replace the overloaded `git checkout`).

### Creating & Switching Branches:
```bash
# Create and switch to a new feature branch
git switch -c feat/reporting-v2
# (Older equivalent: git checkout -b feat/reporting-v2)

# Switch back to main
git switch main
# (Older equivalent: git checkout main)
```

### Industry Branch Naming Standards:
- `feat/feature-name` (e.g. `feat/cashier-sniffer`)
- `fix/bug-name` (e.g. `fix/login-popup-dismiss`)
- `refactor/subsystem` (e.g. `refactor/docx-engine`)
- `hotfix/critical-issue` (e.g. `hotfix/crash-on-empty-manifest`)

### Cleaning Up Branches:
```bash
# Delete a local branch after it has been merged
git branch -d feat/old-branch

# Force-delete an unmerged local branch
git branch -D feat/abandoned-branch

# Delete a branch on remote (GitLab or GitHub)
git push origin --delete feat/merged-branch
```

---

## 5. Senior-Level History Inspection

```bash
# Pretty graphical commit tree with branches and tags
git log --oneline --graph --decorate --all -n 20

# View the full diff and changes of a specific commit
git show <commit_hash>

# View who changed each line in a file and when (great for debugging regressions)
git blame engine/generate_docx_report.py
```
