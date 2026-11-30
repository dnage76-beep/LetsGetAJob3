"""Create an editable job-search folder and locate possible résumés."""

import os
import re
import unicodedata
from pathlib import Path


FOLDER_NAME = "lets get a job"
LEGACY_FOLDERS = ("LetsGetAJob3 Job Search", "LetsGetAJob2 Job Search")
PROFILE_NAME = "Profile.md"
PREFERENCES_NAME = "Job Preferences.md"
DOCUMENT_TYPES = {".pdf", ".docx", ".doc", ".rtf", ".txt", ".md", ".pages", ".odt"}
RESUME_NAME = re.compile(r"resume|résumé|curriculum[ _-]*vitae|(?<![a-z])cv(?![a-z])", re.I)

PROFILE = """# Profile

Review: Pending

Edit this file in any text editor, or ask Claude to update it. Leave unknowns
blank. Keep the source beside each section so you can check it later.

## Contact and links

- Name:
- City and region:
- Preferred application email:
- Phone:
- LinkedIn:
- Portfolio or GitHub:
- Sources:

## Experience

Add the organization, role, dates, and a few accomplishments for each position.

## Education and credentials

Add the school, program, dates, and any certifications you want to list.

## Skills and projects

Add tools, skills, or project examples you can discuss in an interview.

## Open questions

List conflicting or missing facts for your next review.
"""

PREFERENCES = """# Job Preferences

Edit these answers whenever your search changes. Write Undecided where needed.

- Roles or industries:
- Type of work (full-time, internship, contract, etc.):
- Preferred locations:
- Remote, hybrid, or on-site:
- Relocation or commute limits:
- Earliest start date or target season:
- Must-haves:
- Dealbreakers:
- Nice-to-haves:
"""


def workspace_path(desktop):
    return desktop / FOLDER_NAME


def legacy_workspace(desktop):
    folders = (desktop / name for name in LEGACY_FOLDERS)
    return next((folder for folder in folders if folder.is_dir() and not folder.is_symlink()
                 and any((folder / name).is_file() for name in (PROFILE_NAME, PREFERENCES_NAME))), None)


def save_if_missing(path, contents):
    if path.is_symlink():
        raise ValueError(f"Use a local file for {path.name}.")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if not path.is_file():
            raise ValueError(f"Expected a regular file: {path}") from None
        return
    with os.fdopen(fd, "wb") as handle:
        handle.write(contents)


def resume_candidates(desktop):
    candidates = []
    for folder, directories, files in os.walk(desktop):
        depth = len(Path(folder).relative_to(desktop).parts)
        directories[:] = [
            name for name in directories
            if depth < 2 and not name.startswith(".")
            and name not in {FOLDER_NAME, *LEGACY_FOLDERS}
        ]
        for name in files:
            path = Path(folder) / name
            if (name.startswith(".") or path.suffix.lower() not in DOCUMENT_TYPES
                    or not RESUME_NAME.search(unicodedata.normalize("NFC", path.stem))
                    or path.is_symlink() or not path.is_file()):
                continue
            try:
                candidates.append((path.stat().st_mtime, path))
            except FileNotFoundError:
                continue
    return [str(path) for _, path in sorted(candidates, reverse=True)[:10]]


def create_workspace(desktop):
    desktop = Path(desktop).expanduser().resolve()
    if not desktop.is_dir():
        raise ValueError(f"Desktop folder not found: {desktop}. Use --desktop PATH.")
    folder = workspace_path(desktop)
    resumes = folder / "Resumes"
    applications = folder / "Applications"
    for directory in (folder, resumes, applications):
        if directory.is_symlink():
            raise ValueError(f"Choose a folder without symbolic links: {directory}")
        directory.mkdir(mode=0o700, exist_ok=True)

    previous = legacy_workspace(desktop)
    profile = folder / PROFILE_NAME
    preferences = folder / PREFERENCES_NAME
    for path, contents in ((profile, PROFILE), (preferences, PREFERENCES)):
        if path.is_file() and not path.is_symlink():
            continue
        old = previous / path.name if previous else None
        saved = old.read_bytes() if old and not old.is_symlink() and old.is_file() else contents.encode()
        save_if_missing(path, saved)

    old_resumes = previous / "Resumes" if previous else None
    if old_resumes and old_resumes.is_dir() and not old_resumes.is_symlink():
        for original in old_resumes.iterdir():
            if original.suffix.casefold() in DOCUMENT_TYPES and not original.is_symlink() and original.is_file():
                if not (resumes / original.name).exists():
                    save_if_missing(resumes / original.name, original.read_bytes())
    save_if_missing(
        applications / "Tracker.md",
        b"# Applications\n\n| Employer | Role | Stage | Next step |\n| --- | --- | --- | --- |\n",
    )

    return {
        "folder": str(folder),
        "profile": str(profile),
        "job_preferences": str(preferences),
        "resumes": str(resumes),
        "applications": str(applications),
        "resume_candidates": resume_candidates(desktop),
    }
