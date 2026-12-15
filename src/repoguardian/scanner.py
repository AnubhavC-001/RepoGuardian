import subprocess
from pathlib import Path

def run_git_command(repo_path,*args):
    """execute the git command in the repo"""
    result=subprocess.run(["git","-C",repo_path,*args],
        capture_output=True
        ,text=True
        ,encoding="utf-8"
        ,errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.rstrip("\r\n")


def scan_repository(repo_path):
    """Scan local repository and return its status."""

    repo_path = Path(repo_path).resolve()

    # Check if directory exists
    if not repo_path.is_dir():
        raise ValueError("Repo dir doesn't exist")

    # Verify that the directory is a Git repository
    run_git_command(repo_path, "rev-parse", "--show-toplevel")

    # Identify current branch
    branch = run_git_command(repo_path, "branch", "--show-current")

    if not branch:
        branch = "Detached HEAD"

    # Get machine-readable Git status using NUL delimiters
    status_output = run_git_command(
        repo_path, "status", "--porcelain=v1", "-z"
    )

    modified = []
    added = []
    deleted = []
    untracked = []
    renamed = []
    conflicted = []

    # Split Git output using NUL characters
    records = status_output.split("\0")

    index = 0

    # Process each Git status record
    while index < len(records):

        record = records[index]
        index += 1

        # Ignore empty records
        if not record:
            continue

        status = record[:2]
        filename = record[3:]

        # Untracked files
        if status == "??":
            untracked.append(filename)

        # Merge conflicts
        elif status in ("DD", "AU", "UD", "UA", "DU", "AA", "UU"):
            conflicted.append(filename)

        # Renamed files
        elif "R" in status:
            renamed.append(filename)

            # Skip the original filename
            index += 1

        # Copied files
        elif "C" in status:
            added.append(filename)

            # Skip the original filename
            index += 1

        # Added files
        elif "A" in status:
            added.append(filename)

        # Deleted files
        elif "D" in status:
            deleted.append(filename)

        # Modified files
        elif "M" in status:
            modified.append(filename)

    return {
        "repository": str(repo_path),
        "branch": branch,
        "modified": modified,
        "added": added,
        "deleted": deleted,
        "untracked": untracked,
        "renamed": renamed,
        "conflicted": conflicted,
        "clean": not bool(status_output)
    }
