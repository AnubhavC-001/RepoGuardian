
"""
RepoGuardian - Git Diff Extractor

Responsibilities:
- Extract staged, unstaged and untracked changes.
- Detect renames and preserve old/new paths.
- Calculate added and deleted line counts.
- Detect likely binary files.
- Recover complete file snapshots from Git objects.
- Redact common secrets from generated reports.
- Never modify repository files.

Security note:
Secret detection is best-effort. It cannot guarantee that every
credential or sensitive value will be detected.
"""

import os
import re
import stat
import subprocess

from pathlib import Path


# =========================================================
# CONFIGURATION
# =========================================================

MAX_FILE_SIZE = 2 * 1024 * 1024
MAX_DIFF_SIZE = 5 * 1024 * 1024
MAX_RECOVERY_SIZE = 2 * 1024 * 1024

REDACTED = "[REDACTED]"


# =========================================================
# GIT COMMAND EXECUTION
# =========================================================

def validate_repository(repo_path):
    """Validate and return the absolute repository path."""

    repo_path = Path(repo_path).resolve()

    if not repo_path.is_dir():
        raise ValueError("Repository directory doesn't exist.")

    result = subprocess.run(
        ["git", "-C", str(repo_path), "rev-parse", "--show-toplevel"],
        capture_output=True
    )

    if result.returncode != 0:
        raise ValueError("The directory is not a valid Git repository.")

    return repo_path


def run_git_bytes(repo_path, *args):
    """
    Run Git and return raw bytes.

    Byte output preserves trailing newlines and avoids lossy
    decoding of filenames during Git metadata processing.
    """

    result = subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True
    )

    if result.returncode != 0:
        error = result.stderr.decode(
            "utf-8",
            errors="replace"
        ).strip()

        raise RuntimeError(error or "Git command failed.")

    return result.stdout


def run_git_text(repo_path, *args):
    """Run Git and decode its output."""

    return run_git_bytes(
        repo_path,
        *args
    ).decode("utf-8", errors="surrogateescape")


def literal_pathspec(path):
    """
    Make a Git literal pathspec.

    This prevents characters such as *, ?, and [ in filenames
    from being interpreted as pathspec wildcards.
    """

    return ":(literal)" + path


# =========================================================
# DIFF COLLECTION
# =========================================================

def get_staged_diff(repo_path):
    """Return the complete staged diff."""

    return run_git_text(
        repo_path,
        "diff",
        "--cached",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--unified=3"
    )


def get_unstaged_diff(repo_path):
    """Return the complete unstaged diff."""

    return run_git_text(
        repo_path,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--unified=3"
    )


# =========================================================
# CHANGE CLASSIFICATION
# =========================================================

def classify_changes(repo_path, staged=False):
    """
    Classify changed files using Git's NUL-delimited output.

    Rename records contain both old and new paths.
    """

    args = ["diff"]

    if staged:
        args.append("--cached")

    args.extend([
        "--find-renames",
        "--no-ext-diff",
        "--no-textconv",
        "--name-status",
        "-z"
    ])

    output = run_git_bytes(repo_path, *args)

    records = output.split(b"\0")
    changes = []

    index = 0

    while index < len(records):

        status_record = records[index]
        index += 1

        if not status_record:
            continue

        status = os.fsdecode(status_record)

        if index >= len(records):
            break

        first_path = os.fsdecode(records[index])
        index += 1

        old_path = None
        new_path = first_path

        # Rename and copy records contain two paths.
        if status.startswith(("R", "C")):

            if index >= len(records):
                break

            old_path = first_path
            new_path = os.fsdecode(records[index])
            index += 1

        status_code = status[0]

        change_types = {
            "A": "added",
            "M": "modified",
            "D": "deleted",
            "R": "renamed",
            "C": "copied",
            "T": "type_changed",
            "U": "unmerged"
        }

        change_type = change_types.get(
            status_code,
            "unknown"
        )

        changes.append({
            "path": new_path,
            "old_path": old_path,
            "change_type": change_type,
            "status": status,
            "staged": staged
        })

    return changes


# =========================================================
# PER-FILE DIFF
# =========================================================

def get_file_diff(
    repo_path,
    file_path,
    staged=False,
    old_path=None
):
    """
    Retrieve a rename-aware diff for a particular change.

    Both paths are supplied for rename records so Git can
    compare the old and new versions.
    """

    args = ["diff"]

    if staged:
        args.append("--cached")

    args.extend([
        "--find-renames",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--unified=3",
        "--"
    ])

    if old_path is not None:
        args.append(literal_pathspec(old_path))

    args.append(literal_pathspec(file_path))

    output = run_git_bytes(repo_path, *args)

    truncated = len(output) > MAX_DIFF_SIZE

    if truncated:
        output = output[:MAX_DIFF_SIZE]
        output += (
            b"\n[DIFF TRUNCATED: SIZE LIMIT REACHED]\n"
        )

    return output.decode("utf-8", errors="replace")


# =========================================================
# DIFF STATISTICS AND BINARY DETECTION
# =========================================================

def parse_diff(diff_text):
    """
    Calculate line statistics from unified diff hunks.

    File headers are excluded from the counts.
    Binary diffs do not receive text line counts.
    """

    added_lines = 0
    deleted_lines = 0

    inside_hunk = False
    is_binary = False

    for line in diff_text.splitlines():

        if (
            line.startswith("Binary files ")
            or line.startswith("GIT binary patch")
        ):
            is_binary = True
            continue

        if line.startswith("@@"):
            inside_hunk = True
            continue

        if not inside_hunk:
            continue

        if line.startswith("diff --git "):
            inside_hunk = False
            continue

        if line.startswith("\\ No newline at end of file"):
            continue

        if line.startswith("+"):
            added_lines += 1

        elif line.startswith("-"):
            deleted_lines += 1

    if is_binary:
        added_lines = None
        deleted_lines = None

    return {
        "added_lines": added_lines,
        "deleted_lines": deleted_lines,
        "is_binary": is_binary,
        "diff_available": bool(diff_text)
    }


def is_binary_content(content):
    """
    Detect likely binary content.

    A NUL-byte check is a useful heuristic, not a complete
    binary-file detection algorithm.
    """

    return b"\0" in content


# =========================================================
# DELETED CONTENT EXTRACTION
# =========================================================

def extract_deleted_content(diff_text):
    """
    Extract removed lines from a diff.

    This returns deleted fragments, not necessarily the
    complete original file.
    """

    deleted_lines = []
    inside_hunk = False

    for line in diff_text.splitlines():

        if line.startswith("@@"):
            inside_hunk = True
            continue

        if not inside_hunk:
            continue

        if line.startswith("diff --git "):
            inside_hunk = False
            continue

        if line.startswith("\\ No newline at end of file"):
            continue

        if line.startswith("-"):
            deleted_lines.append(line[1:])

    if not deleted_lines:
        return None

    return "\n".join(deleted_lines)


# =========================================================
# GIT OBJECT-BASED FILE RECOVERY
# =========================================================

def get_index_blob_id(repo_path, file_path):
    """
    Find the stage-zero blob ID for a file in the Git index.

    Using the blob ID avoids relying on Git's revision:path
    syntax for arbitrary filenames.
    """

    output = run_git_bytes(
        repo_path,
        "ls-files",
        "--stage",
        "-z",
        "--",
        literal_pathspec(file_path)
    )

    for record in output.split(b"\0"):

        if not record or b"\t" not in record:
            continue

        metadata, _ = record.split(b"\t", 1)

        parts = metadata.split()

        if len(parts) != 3:
            continue

        mode, object_id, stage = parts

        # Stage zero is the normal, resolved index entry.
        if stage == b"0":
            return object_id.decode("ascii")

    return None


def get_head_blob_id(repo_path, file_path):
    """
    Find the blob ID for a file in HEAD.

    This is used when a deletion has already been staged.
    """

    output = run_git_bytes(
        repo_path,
        "ls-tree",
        "-z",
        "HEAD",
        "--",
        literal_pathspec(file_path)
    )

    for record in output.split(b"\0"):

        if not record or b"\t" not in record:
            continue

        metadata, _ = record.split(b"\t", 1)

        parts = metadata.split()

        if len(parts) != 3:
            continue

        mode, object_type, object_id = parts

        if object_type == b"blob":
            return object_id.decode("ascii")

    return None


def read_git_blob(repo_path, object_id):
    """Read a Git blob using its object ID."""

    if not object_id:
        return None

    # Check object type before reading its content.
    object_type = run_git_text(
        repo_path,
        "cat-file",
        "-t",
        object_id
    ).strip()

    if object_type != "blob":
        return None

    size_text = run_git_text(
        repo_path,
        "cat-file",
        "-s",
        object_id
    ).strip()

    try:
        size = int(size_text)
    except ValueError:
        return None

    if size > MAX_RECOVERY_SIZE:
        return None

    content = run_git_bytes(
        repo_path,
        "cat-file",
        "blob",
        object_id
    )

    if len(content) > MAX_RECOVERY_SIZE:
        return None

    if is_binary_content(content):
        return None

    return content.decode("utf-8", errors="replace")


def recover_deleted_file(repo_path, file_path, staged=False):
    """
    Retrieve the complete previous text snapshot.

    Staged deletion:
        Read the file from HEAD.

    Unstaged deletion:
        Read the file from the Git index.

    The recovered content is returned separately.
    The working directory is never modified.
    """

    if staged:
        object_id = get_head_blob_id(
            repo_path,
            file_path
        )
    else:
        object_id = get_index_blob_id(
            repo_path,
            file_path
        )

    return read_git_blob(
        repo_path,
        object_id
    )


# =========================================================
# UNTRACKED FILE HANDLING
# =========================================================

def get_untracked_files(repo_path):
    """Find untracked files using NUL-delimited Git output."""

    output = run_git_bytes(
        repo_path,
        "ls-files",
        "--others",
        "--exclude-standard",
        "-z"
    )

    return [
        os.fsdecode(path)
        for path in output.split(b"\0")
        if path
    ]


def get_untracked_file_content(repo_path, file_path):
    """
    Read an untracked file with size and path checks.

    Uses a bounded read instead of read_bytes(), so a file
    that grows during reading cannot be read without limit.

    O_NOFOLLOW is used where the operating system supports it.
    """

    repo_path = Path(repo_path).resolve()

    candidate = repo_path / file_path

    try:
        if candidate.is_symlink():
            return None

        resolved = candidate.resolve(strict=True)

        if not resolved.is_relative_to(repo_path):
            return None

        flags = os.O_RDONLY

        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY

        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        file_descriptor = os.open(
            str(resolved),
            flags
        )

        with os.fdopen(file_descriptor, "rb") as file:

            file_info = os.fstat(file.fileno())

            if not stat.S_ISREG(file_info.st_mode):
                return None

            if file_info.st_size > MAX_FILE_SIZE:
                return None

            content = file.read(MAX_FILE_SIZE + 1)

        if len(content) > MAX_FILE_SIZE:
            return None

        if is_binary_content(content):
            return None

        return content.decode(
            "utf-8",
            errors="replace"
        )

    except (OSError, RuntimeError, ValueError):
        return None


# =========================================================
# SECRET DETECTION AND REDACTION
# =========================================================

# These patterns cover common assignment-style credentials.
ASSIGNMENT_SECRET_PATTERN = re.compile(
    r"""(?ix)
    \b(
        api[_-]?key |
        password |
        passwd |
        secret |
        access[_-]?token |
        auth[_-]?token |
        client[_-]?secret |
        private[_-]?key
    )
    (\s*[:=]\s*)
    (["']?)
    ([^"'`\s,;]+)
    (["']?)
    """
)


# Common provider-specific token formats.
PROVIDER_SECRET_PATTERNS = [
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
]


# Database and service URLs containing embedded passwords.
DATABASE_URL_PATTERN = re.compile(
    r"""
    \b(
        [a-z][a-z0-9+.-]*://
        [^:/@\s]+:
    )
    ([^@\s/]+)
    (@)
    """,
    re.IGNORECASE | re.VERBOSE
)


def redact_secrets(content):
    """
    Redact common credentials from report content.

    Does not modify the source repository.

    Important:
    This is best-effort redaction. It is not a substitute
    for a dedicated secret-scanning tool.
    """

    if not content:
        return content
    
    # Detect PEM private key blocks.
    PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r".*?"
    r"-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL
)

    # Private key blocks.
    content = PRIVATE_KEY_PATTERN.sub(
        "[REDACTED_PRIVATE_KEY]",
        content
    )

    # Passwords embedded in database URLs.
    content = DATABASE_URL_PATTERN.sub(
        r"\1[REDACTED_PASSWORD]\3",
        content
    )

    # Assignment-style secrets.
    def replace_assignment(match):
        return (
            match.group(1)
            + match.group(2)
            + match.group(3)
            + "[REDACTED_SECRET]"
            + match.group(5)
        )

    content = ASSIGNMENT_SECRET_PATTERN.sub(
        replace_assignment,
        content
    )

    # Common provider-specific credentials.
    for pattern in PROVIDER_SECRET_PATTERNS:
        content = pattern.sub(
            "[REDACTED_SECRET]",
            content
        )

    return content


# =========================================================
# REPORT ENTRY GENERATION
# =========================================================

def build_change_entry(repo_path, change, staged=False):
    """Build a structured report entry for a changed file."""

    file_path = change["path"]

    diff_text = get_file_diff(
        repo_path,
        file_path,
        staged=staged,
        old_path=change.get("old_path")
    )

    stats = parse_diff(diff_text)

    deleted_content = extract_deleted_content(
        diff_text
    )

    recovery_content = None

    # Only full file deletions use snapshot recovery.
    if change["change_type"] == "deleted":
        if not stats["is_binary"]:
            recovery_content = recover_deleted_file(
                repo_path,
                file_path,
                staged=staged
            )

    return {
        "path": file_path,
        "old_path": change.get("old_path"),
        "change_type": change["change_type"],
        "status": change["status"],
        "staged": staged,

        "added_lines": stats["added_lines"],
        "deleted_lines": stats["deleted_lines"],

        "is_binary": stats["is_binary"],
        "diff_available": stats["diff_available"],

        "diff": redact_secrets(diff_text),

        "deleted_content": redact_secrets(
            deleted_content
        ),

        "recovery_available": recovery_content is not None,

        "recovered_content": redact_secrets(
            recovery_content
        )
    }


# =========================================================
# MAIN EXTRACTION FUNCTION
# =========================================================

def extract_changes(repo_path):
    """
    Extract staged, unstaged and untracked changes.

    Returns a structured report.

    The same file may appear in both staged and unstaged
    reports when it has changes in both Git states.
    """

    repo_path = validate_repository(repo_path)

    staged_changes = classify_changes(
        repo_path,
        staged=True
    )

    unstaged_changes = classify_changes(
        repo_path,
        staged=False
    )

    staged_report = []
    unstaged_report = []
    untracked_report = []

    # -----------------------------------------------------
    # Staged changes
    # -----------------------------------------------------

    for change in staged_changes:

        entry = build_change_entry(
            repo_path,
            change,
            staged=True
        )

        staged_report.append(entry)

    # -----------------------------------------------------
    # Unstaged changes
    # -----------------------------------------------------

    for change in unstaged_changes:

        entry = build_change_entry(
            repo_path,
            change,
            staged=False
        )

        unstaged_report.append(entry)

    # -----------------------------------------------------
    # Untracked files
    # -----------------------------------------------------

    for file_path in get_untracked_files(repo_path):

        content = get_untracked_file_content(
            repo_path,
            file_path
        )

        unavailable = content is None

        untracked_report.append({
            "path": file_path,
            "old_path": None,
            "change_type": "untracked",
            "status": "??",
            "staged": False,

            "added_lines": (
                len(content.splitlines())
                if content is not None
                else None
            ),

            "deleted_lines": 0,

            # None means unavailable, not necessarily binary.
            "is_binary": (
                None if unavailable else False
            ),

            "diff_available": not unavailable,

            "diff": None,
            "deleted_content": None,

            "recovery_available": False,
            "recovered_content": None,

            "content": (
                redact_secrets(content)
                if content is not None
                else None
            ),

            "content_unavailable": unavailable
        })

    return {
        "repository": str(repo_path),

        "staged": staged_report,
        "unstaged": unstaged_report,
        "untracked": untracked_report,

        "summary": {
            "staged_files": len(staged_report),
            "unstaged_files": len(unstaged_report),
            "untracked_files": len(untracked_report)
        }
    }
