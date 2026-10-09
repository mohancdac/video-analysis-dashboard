# Tech Lead Discussions & Junior Mentorship Guide
> **High-Level Architectural Concepts, Rebase vs Merge, and Plain-English Explanations**

This guide prepares you to speak with authority during architectural reviews with your Tech Lead, and mentor junior engineers entering the project.

---

## 1. How to Explain Git to a Junior Engineer (The Photography Analogy)

When explaining Git to a junior developer or intern, avoid overwhelming them with graph theory. Use the **Photography Studio Analogy**:

```mermaid
graph TD
    A["1. Real World (Working Directory)<br/>Actors changing outfits, props on the floor"] -->|"Posing for the photo<br/>(git add)"| B["2. Camera Viewfinder (Staging Area)<br/>Exact scene framed up for the shot"]
    B -->|"Snap the shutter<br/>(git commit)"| C["3. Local Photo Album (Local Repo)<br/>Permanent snapshot saved with timestamp & note"]
    C -->|"Upload to Instagram/Cloud<br/>(git push)"| D["4. Cloud Gallery (Remote Repo)<br/>Shared with team and clients"]
```

1. **Working Directory = The Stage / Studio Floor**: You can tweak files, break code, experiment. Nothing is tracked permanently yet.
2. **Staging Area (`git add`) = Posing in Front of the Camera**: You select exactly which files are ready to be captured together in this frame.
3. **Local Commit (`git commit`) = Taking the Photo**: The snapshot is frozen in time with an author name, timestamp, and description. It is saved in your local album (`.git`).
4. **Push (`git push`) = Uploading to the Cloud Album**: Your team members on GitLab or GitHub can now see and download the photos.

---

## 2. Classic Tech Lead Questions & How to Answer

### Question 1: *"Why do we use Git Subtree Split instead of Git Submodules?"*
**The Senior Answer:**
> *"Git Submodules only store a pointer to an external commit hash. In our experience, submodules create friction for team members who forget to run `git submodule update --init --recursive`, leading to detached HEAD states and build failures.*
> 
> *Git Subtree, on the other hand, keeps our code directly inside the monorepo for daily development and CI pipelines, while our `./push-github.sh` script extracts a clean, independent slice for external distribution. This gives us the best of both worlds with zero setup overhead for teammates."*

---

### Question 2: *"When should we use `git rebase` vs `git merge`?"*

```text
Feature Branch Merge:                     Feature Branch Rebase:
      D---E (feature)                           D'---E' (feature)
     /                                         /
A---B---C---M (main)                      A---B---C (main)
```

| Strategy | Advantages | Disadvantages | When to Use |
| :--- | :--- | :--- | :--- |
| **`git merge`** | Preserves complete, true historical chronology; non-destructive. | Creates extra merge commits ("Merge branch..."), making git log non-linear. | Merging completed feature branches or pull requests into `main`. |
| **`git rebase`** | Creates a beautiful, clean, perfectly linear commit history. | Rewrites commit hashes; dangerous if used on shared public branches. | Updating your local feature branch with the latest changes from `main` before opening a PR. |

**Rule of Thumb**: *Never rebase a shared public branch. Only rebase your own private local branches.*

---

### Question 3: *"What is the difference between `git fetch` and `git pull`?"*
**The Senior Answer:**
> *"**`git fetch`** downloads commits, files, and refs from the remote repository into your local `.git` cache without altering any of your working files or local branch pointers. It allows you to safely inspect incoming changes with `git log origin/main` before deciding to integrate.*
> 
> *`git pull` is simply a macro: it runs `git fetch` followed immediately by `git merge FETCH_HEAD`.*
> 
> *In production, senior developers prefer running `git fetch` first to inspect diffs and avoid unexpected merge conflicts."*

---

### Question 4: *"A junior accidentally committed an API Key or `.env` file. How do we fix it?"*
**The Senior Answer:**
1. **Immediate removal from Git tracking without deleting local file**:
   ```bash
   git rm --cached .env
   echo ".env" >> .gitignore
   git commit -m "fix(security): remove .env from git tracking"
   ```
2. **If pushed to a public remote**:
   The secret is already compromised in commit history. The API key must be **immediately rotated/revoked** in the respective provider console, and history rewritten using tools like `git-filter-repo` or BFG Repo-Cleaner.

---

### Question 5: *"How do we tag a production release?"*
To tag an official version (e.g. for CDAC or client delivery):

```bash
# 1. Create an annotated tag with release notes
git tag -a v2.4.0 -m "Release v2.4.0: Official MeitY-OGAI Report Format & Cashier Sniffer"

# 2. View tag details
git show v2.4.0

# 3. Push tag to remote
git push origin v2.4.0
# (or push to github: git push github v2.4.0)

# 4. List all tags
git tag -l
```

---

## 3. Top 5 Best Practices to Teach Juniors

1. **Commit Early, Commit Often, Push when Done**:
   Small, atomic commits are easy to understand, easy to review, and easy to revert if a bug is introduced.
2. **Read `git status` Before Every Action**:
   Make running `git status` second nature before adding, committing, or switching branches.
3. **Never Use `git add .` Blindly**:
   Always review what files are being staged to avoid accidentally checking in temporary test files, database backups, or credentials.
4. **Write Intent-Driven Commit Messages**:
   Explain *why* a change was made rather than just stating the code change (e.g. `fix(auth): prevent infinite login loop on mobile screens` instead of `updated auth.py`).
5. **Always Keep Main Deployable**:
   Never develop directly on `main` for experimental features. Branch off, test, and merge when stable.
