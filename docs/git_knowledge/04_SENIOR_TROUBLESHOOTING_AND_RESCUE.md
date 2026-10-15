# Senior Troubleshooting & Git Rescue Playbook
> **How to Recover from Mistakes, Resolve Conflicts, and Never Lose Code**

Every software developer makes mistakes in Git. A senior developer stands out by knowing how to calmly rescue any situation without panicking or losing work.

---

## 1. The Git Reset Matrix (`--soft` vs `--mixed` vs `--hard`)

When you need to undo one or more local commits (`HEAD~1`), understand the three modes:

```text
Commit History:   Commit A ---> Commit B (HEAD)
Goal:             Undo Commit B
```

| Command | Working Directory (Files on Disk) | Staging Area (Index) | Use Case |
| :--- | :--- | :--- | :--- |
| **`git reset --soft HEAD~1`** | **Preserved** | **Preserved (Staged)** | **Most Common & Safest**: You want to change the commit message or split changes into multiple commits. |
| **`git reset --mixed HEAD~1`** *(default)* | **Preserved** | **Unstaged** | You want to re-review your changes before staging them again. |
| **`git reset --hard HEAD~1`** | **DESTROYED** | **DESTROYED** | **Dangerous**: Completely erase the commit and all changes made in it. Only use when code is junk. |

---

## 2. Emergency Scenarios & Solutions

### Scenario 1: "I made a typo in my last commit message or forgot a file"
Don't create a new commit just for a typo! Use amend:
```bash
# To fix just the message:
git commit --amend -m "feat(crawler): correct commit message"

# To add a file you forgot into the previous commit:
git add forgotten_file.py
git commit --amend --no-edit
```

### Scenario 2: "I staged a file by accident and want to unstage it"
```bash
# Unstage a single file (keeps your local file edits intact)
git restore --staged filename.py

# Unstage everything:
git restore --staged .
```

### Scenario 3: "I made unwanted edits in a file and want to discard them back to HEAD"
```bash
# Discard changes in a specific file:
git restore filename.py

# Discard all unstaged changes across entire project:
git restore .
```

### Scenario 4: "Tech lead called for an urgent hotfix, but my feature branch is half-done"
Never commit broken, half-baked code just to switch branches. Use **Stash**:
```bash
# 1. Stash your uncommitted work with a label
git stash push -m "WIP: cashier sniffer refactor"

# 2. Switch to main and fix the urgent bug
git switch main
# ... fix bug, commit, push ...

# 3. Return to your feature branch and restore your work
git switch feat/cashier-sniffer
git stash pop
```
*List stashes: `git stash list` | Clear stashes: `git stash clear`*

### Scenario 5: "I committed changes on `main` by accident instead of a feature branch"
You made 3 commits on `main` before realizing you should be on `feat/new-api`:
```bash
# 1. Create and switch to the new feature branch (it takes all current commits with it)
git switch -c feat/new-api

# 2. Switch back to main
git switch main

# 3. Roll main back by 3 commits (now main is clean again)
git reset --hard HEAD~3

# 4. Switch back to your feature branch to continue work
git switch feat/new-api
```

### Scenario 6: "GitLab rejected my push: `[rejected] main -> main (fetch first)`"
You committed your code on `main`, but someone on your team pushed new commits to GitLab before you:
```text
To git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git
 ! [rejected]        main -> main (fetch first)
error: failed to push some refs...
hint: Updates were rejected because the remote contains work that you do not have locally.
```
**The Fix (Never force push on team branches! Use rebase)**:
```bash
# 1. Inspect what colleagues pushed:
git fetch origin
git log HEAD..origin/main --oneline

# 2. Rebase your commits on top of origin/main:
git pull --rebase origin main

# 3. Push cleanly to GitLab:
git push origin main
```
*Why this works:* Git lifts your local commit, applies the remote commits first, and then replays your commit on top. It avoids messy merge bubble commits.

### Scenario 7: "Port 8000 or 3000 In Use: `[Errno 98] Address already in use`"
When starting `uvicorn api:app` or `npm run dev` and an old background process is still holding the port:
```text
ERROR:    [Errno 98] Address already in use
```
**The 1-Second Fix**:
```bash
# Instantly terminate whatever process is occupying port 8000:
fuser -k 8000/tcp

# For Next.js frontend port 3000:
fuser -k 3000/tcp

# Or find the exact PID and kill:
lsof -i :8000
kill -9 <PID>
```

---

## 3. Resolving Merge Conflicts Like a Pro

Merge conflicts happen when Git cannot automatically decide between two changes to the same line.

### Reading Conflict Markers:
```python
<<<<<<< HEAD (Current branch / Your changes)
login_timeout = 45  # Increased for slow proxy connections
=======
login_timeout = 30  # Standard team timeout
>>>>>>> origin/main (Incoming branch / Colleague's changes)
```

### Step-by-Step Resolution:
1. Open the file in VS Code or your IDE.
2. Decide what the correct logic is (keep your changes, keep incoming, or combine both).
3. **Delete all conflict marker lines** (`<<<<<<<`, `=======`, `>>>>>>>`).
4. Save the file.
5. Stage the resolved file:
   ```bash
   git add filename.py
   ```
6. Complete the merge or rebase:
   ```bash
   git commit -m "merge: resolve login timeout conflict"
   # Or if during a rebase:
   git rebase --continue
   ```

---

## 4. The Ultimate Safety Net: `git reflog`

> **The golden rule of Git**: Unless you explicitly run garbage collection (`git gc`), Git **never loses any commit** for at least 30 days.

Even if you ran `git reset --hard` by accident, or deleted the wrong branch, `git reflog` tracks every single HEAD pointer movement:

### Recovering a "Lost" Commit or Branch:
```bash
# 1. View reflog history
git reflog -n 15
```
Example output:
```text
55df9a1 HEAD@{0}: commit: update(Framework): Task Id 394...
e9f77a9 HEAD@{1}: reset: moving to ef1023b
ef1023b HEAD@{2}: commit (amend): Task Id : 307...
cf9affc HEAD@{3}: commit: feat(reporting): overhaul official template...
```

To resurrect your code back to any exact moment in time:
```bash
# Create a new branch pointing directly to that lost moment:
git branch recovery-branch HEAD@{3}
git switch recovery-branch
```
*All your lost code is instantly restored!*

---

## 5. `git revert`: Safe Undos on Shared Public Branches

When a commit has **already been pushed** to a shared team branch (like `origin/main` on CDAC GitLab), you should **NEVER use `git reset --hard` and force push** because it destroys history for your colleagues.

Instead, use **`git revert`**:
```bash
# Creates a NEW commit that applies the exact opposite diff of <commit_hash>
git revert <commit_hash>
git push origin main
```
This safely rolls back the bug while preserving an honest, traceable audit trail for your team.
