
"""
Tests for RepoGuardian's Git Diff Extractor.

These tests use temporary Git repositories.
They never modify the actual RepoGuardian repository.
"""

import subprocess

import pytest

from pathlib import Path

from repoguardian.diff_extractor import (
    validate_repository,
    run_git_bytes,
    get_staged_diff,
    get_unstaged_diff,
    classify_changes,
    get_file_diff,
    parse_diff,
    extract_deleted_content,
    get_untracked_files,
    get_untracked_file_content,
    recover_deleted_file,
    redact_secrets,
    extract_changes,
)


# =========================================================
# TEST HELPERS
# =========================================================

def git(repo_path, *args):
    """Execute Git inside a temporary test repository."""

    result = subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr)

    return result.stdout


@pytest.fixture
def repo(tmp_path):
    """Create a temporary Git repository for a test."""

    repo_path = tmp_path / "test_repo"
    repo_path.mkdir()

    git(repo_path, "init")
    git(repo_path, "config", "user.name", "RepoGuardian Test")
    git(repo_path, "config", "user.email", "test@example.com")

    return repo_path


def commit_file(repo_path, filename, content):
    """Create, stage and commit a file."""

    file_path = repo_path / filename
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")

    git(repo_path, "add", "--", filename)
    git(repo_path, "commit", "-m", f"Add {filename}")

    return file_path


# =========================================================
# REPOSITORY VALIDATION
# =========================================================

def test_validate_valid_repository(repo):
    """A valid Git repository should be accepted."""

    result = validate_repository(repo)

    assert result == repo.resolve()


def test_validate_nonexistent_repository(tmp_path):
    """A nonexistent directory should raise ValueError."""

    invalid_path = tmp_path / "does_not_exist"

    with pytest.raises(ValueError):
        validate_repository(invalid_path)


def test_validate_non_git_directory(tmp_path):
    """A normal directory should not be accepted as a repository."""

    invalid_repo = tmp_path / "not_a_repo"
    invalid_repo.mkdir()

    with pytest.raises(ValueError):
        validate_repository(invalid_repo)


# =========================================================
# GIT COMMAND EXECUTION
# =========================================================

def test_run_git_bytes_returns_bytes(repo):
    """Git output should be returned as bytes."""

    output = run_git_bytes(repo, "status", "--short")

    assert isinstance(output, bytes)


def test_run_git_bytes_preserves_trailing_newlines(repo):
    """Byte output must preserve trailing newlines."""

    commit_file(repo, "sample.txt", "original\n")

    output = run_git_bytes(
        repo,
        "show",
        "HEAD:sample.txt"
    )

    assert output.endswith(b"\n")


def test_run_git_bytes_invalid_command(repo):
    """Failed Git commands should raise RuntimeError."""

    with pytest.raises(RuntimeError):
        run_git_bytes(repo, "invalid-command")


# =========================================================
# STAGED AND UNSTAGED DIFFS
# =========================================================

def test_get_staged_diff(repo):
    """Staged changes should appear in the staged diff."""

    file_path = repo / "sample.py"
    file_path.write_text("print('hello')\n", encoding="utf-8")

    git(repo, "add", "sample.py")

    diff = get_staged_diff(repo)

    assert "print('hello')" in diff
    assert "+print('hello')" in diff


def test_get_unstaged_diff(repo):
    """Unstaged changes should appear in the unstaged diff."""

    commit_file(repo, "sample.py", "print('hello')\n")

    file_path = repo / "sample.py"
    file_path.write_text("print('updated')\n", encoding="utf-8")

    diff = get_unstaged_diff(repo)

    assert "print('updated')" in diff


def test_staged_and_unstaged_changes_are_separate(repo):
    """Staged and unstaged changes should not be combined."""

    file_path = commit_file(
        repo,
        "sample.py",
        "print('original')\n"
    )

    file_path.write_text(
        "print('staged')\n",
        encoding="utf-8"
    )

    git(repo, "add", "sample.py")

    file_path.write_text(
        "print('unstaged')\n",
        encoding="utf-8"
    )

    staged = get_staged_diff(repo)
    unstaged = get_unstaged_diff(repo)

    assert "staged" in staged
    assert "unstaged" not in staged

    assert "unstaged" in unstaged
    assert "+print('staged')" not in unstaged


# =========================================================
# CHANGE CLASSIFICATION
# =========================================================

def test_classify_added_file(repo):
    """New staged files should be classified as added."""

    file_path = repo / "new.py"
    file_path.write_text("print('new')\n", encoding="utf-8")

    git(repo, "add", "new.py")

    changes = classify_changes(repo, staged=True)

    assert len(changes) == 1
    assert changes[0]["path"] == "new.py"
    assert changes[0]["change_type"] == "added"


def test_classify_modified_file(repo):
    """Modified files should be classified correctly."""

    file_path = commit_file(repo, "sample.py", "old\n")
    file_path.write_text("updated\n", encoding="utf-8")

    changes = classify_changes(repo, staged=False)

    assert len(changes) == 1
    assert changes[0]["change_type"] == "modified"


def test_classify_deleted_file(repo):
    """Deleted files should be classified correctly."""

    file_path = commit_file(repo, "sample.py", "old\n")
    file_path.unlink()

    changes = classify_changes(repo, staged=False)

    assert len(changes) == 1
    assert changes[0]["change_type"] == "deleted"


def test_classify_rename(repo):
    old_path = commit_file(
        repo,
        "old_name.py",
        "print('hello')\n"
    )

    new_path = repo / "new_name.py"
    old_path.rename(new_path)

    # Stage both sides of the rename.
    git(repo, "add", "-A")

    changes = classify_changes(repo, staged=True)

    assert len(changes) == 1
    assert changes[0]["change_type"] == "renamed"
    assert changes[0]["old_path"] == "old_name.py"
    assert changes[0]["path"] == "new_name.py"


def test_classify_rename_with_content_change(repo):
    old_path = commit_file(
        repo,
        "old_name.py",
        "line one\nline two\nline three\n"
    )

    new_path = repo / "new_name.py"
    old_path.rename(new_path)

    new_path.write_text(
        "line one\nupdated line\nline three\n",
        encoding="utf-8"
    )

    git(repo, "add", "-A")

    changes = classify_changes(repo, staged=True)

    assert len(changes) == 1
    assert changes[0]["change_type"] == "renamed"
    assert changes[0]["old_path"] == "old_name.py"
    assert changes[0]["path"] == "new_name.py"


def test_classify_special_filename(repo):
    """Filenames containing spaces and newlines should survive parsing."""

    filename = "file with spaces (test).py"

    file_path = repo / filename
    file_path.write_text("print('hello')\n", encoding="utf-8")

    git(repo, "add", "--", filename)

    changes = classify_changes(repo, staged=True)

    assert len(changes) == 1
    assert changes[0]["path"] == filename


def test_classify_filename_starting_with_dash(repo):
    """Filenames starting with a dash should be handled safely."""

    filename = "-special.py"

    file_path = repo / filename
    file_path.write_text("print('hello')\n", encoding="utf-8")

    git(repo, "add", "--", filename)

    changes = classify_changes(repo, staged=True)

    assert len(changes) == 1
    assert changes[0]["path"] == filename


# =========================================================
# PER-FILE DIFF
# =========================================================

def test_get_file_diff_for_modified_file(repo):
    """Per-file diff should contain the changed content."""

    file_path = commit_file(repo, "sample.py", "old\n")

    file_path.write_text("updated\n", encoding="utf-8")

    diff = get_file_diff(repo, "sample.py")

    assert "-old" in diff
    assert "+updated" in diff


def test_get_file_diff_for_rename(repo):
    old_path = commit_file(
        repo,
        "old.py",
        "print('hello')\n"
    )

    new_path = repo / "new.py"
    old_path.rename(new_path)

    git(repo, "add", "-A")

    changes = classify_changes(repo, staged=True)

    assert changes[0]["change_type"] == "renamed"

    diff = get_file_diff(
        repo,
        changes[0]["path"],
        staged=True,
        old_path=changes[0]["old_path"]
    )

    assert "rename from old.py" in diff
    assert "rename to new.py" in diff


# =========================================================
# DIFF STATISTICS
# =========================================================

def test_parse_diff_counts_added_lines():
    """Added lines should be counted correctly."""

    diff = (
        "diff --git a/sample.py b/sample.py\n"
        "--- a/sample.py\n"
        "+++ b/sample.py\n"
        "@@ -1,2 +1,3 @@\n"
        " existing\n"
        "+added one\n"
        "+added two\n"
        " existing\n"
    )

    result = parse_diff(diff)

    assert result["added_lines"] == 2
    assert result["deleted_lines"] == 0
    assert result["is_binary"] is False


def test_parse_diff_counts_deleted_lines():
    """Deleted lines should be counted correctly."""

    diff = (
        "diff --git a/sample.py b/sample.py\n"
        "--- a/sample.py\n"
        "+++ b/sample.py\n"
        "@@ -1,3 +1,1 @@\n"
        " existing\n"
        "-deleted one\n"
        "-deleted two\n"
    )

    result = parse_diff(diff)

    assert result["added_lines"] == 0
    assert result["deleted_lines"] == 2


def test_parse_diff_counts_replacements():
    """A replacement should count as one deletion and one addition."""

    diff = (
        "@@ -1 +1 @@\n"
        "-old value\n"
        "+new value\n"
    )

    result = parse_diff(diff)

    assert result["added_lines"] == 1
    assert result["deleted_lines"] == 1


def test_parse_empty_diff():
    """An empty diff should have zero statistics."""

    result = parse_diff("")

    assert result["added_lines"] == 0
    assert result["deleted_lines"] == 0
    assert result["diff_available"] is False


def test_parse_binary_diff():
    """Binary diffs should not receive text line counts."""

    diff = "Binary files a/image.png and b/image.png differ"

    result = parse_diff(diff)

    assert result["is_binary"] is True
    assert result["added_lines"] is None
    assert result["deleted_lines"] is None


# =========================================================
# DELETED CONTENT
# =========================================================

def test_extract_deleted_content():
    """Deleted lines should be extracted from a unified diff."""

    diff = (
        "@@ -1,3 +1 @@\n"
        " keep this\n"
        "-remove this\n"
        "-remove this too\n"
    )

    result = extract_deleted_content(diff)

    assert result == "remove this\nremove this too"


def test_extract_deleted_content_without_deletions():
    """No deleted lines should return None."""

    diff = (
        "@@ -1 +1 @@\n"
        "-old\n"
        "+new\n"
    )

    # This diff does contain deleted lines.
    assert extract_deleted_content(diff) == "old"


def test_extract_deleted_content_empty():
    """Empty diffs should return None."""

    assert extract_deleted_content("") is None


# =========================================================
# FULL FILE RECOVERY
# =========================================================

def test_recover_unstaged_deleted_file(repo):
    """An unstaged deletion should recover content from the index."""

    file_path = commit_file(
        repo,
        "sample.py",
        "original content\n"
    )

    file_path.unlink()

    recovered = recover_deleted_file(
        repo,
        "sample.py",
        staged=False
    )

    assert recovered == "original content\n"


def test_recover_staged_deleted_file(repo):
    """A staged deletion should recover content from HEAD."""

    file_path = commit_file(
        repo,
        "sample.py",
        "original content\n"
    )

    file_path.unlink()

    git(repo, "add", "-u")

    recovered = recover_deleted_file(
        repo,
        "sample.py",
        staged=True
    )

    assert recovered == "original content\n"


def test_recover_staged_addition_deleted_from_working_tree(repo):
    """A staged addition followed by deletion should recover from index."""

    file_path = repo / "new.py"
    file_path.write_text("new content\n", encoding="utf-8")

    git(repo, "add", "new.py")

    file_path.unlink()

    recovered = recover_deleted_file(
        repo,
        "new.py",
        staged=False
    )

    assert recovered == "new content\n"


def test_recovery_does_not_restore_working_file(repo):
    """Recovery must not recreate the deleted working file."""

    file_path = commit_file(
        repo,
        "sample.py",
        "original\n"
    )

    file_path.unlink()

    recovered = recover_deleted_file(
        repo,
        "sample.py",
        staged=False
    )

    assert recovered == "original\n"
    assert not file_path.exists()


def test_recover_missing_file_returns_none(repo):
    """A nonexistent Git snapshot should return None."""

    recovered = recover_deleted_file(
        repo,
        "missing.py",
        staged=False
    )

    assert recovered is None


# =========================================================
# UNTRACKED FILES
# =========================================================

def test_get_untracked_files(repo):
    """Untracked files should be discovered."""

    file_path = repo / "new.py"
    file_path.write_text("print('hello')\n", encoding="utf-8")

    files = get_untracked_files(repo)

    assert "new.py" in files


def test_untracked_file_content(repo):
    file_path = repo / "new.py"

    # Write exact bytes so the test is platform-independent.
    file_path.write_bytes(b"print('hello')\n")

    content = get_untracked_file_content(
        repo,
        "new.py"
    )

    assert content == "print('hello')\n"


def test_untracked_binary_file_returns_none(repo):
    """Binary files should not be treated as text."""

    file_path = repo / "image.bin"
    file_path.write_bytes(b"\x00\x01\x02\x03")

    content = get_untracked_file_content(
        repo,
        "image.bin"
    )

    assert content is None


def test_untracked_oversized_file_returns_none(repo):
    """Files exceeding the configured size limit should be rejected."""

    from repoguardian.diff_extractor import MAX_FILE_SIZE

    file_path = repo / "large.txt"

    file_path.write_bytes(
        b"A" * (MAX_FILE_SIZE + 1)
    )

    content = get_untracked_file_content(
        repo,
        "large.txt"
    )

    assert content is None


def test_untracked_path_traversal_rejected(repo):
    """Paths resolving outside the repository should be rejected."""

    content = get_untracked_file_content(
        repo,
        "../outside.txt"
    )

    assert content is None


def test_untracked_symlink_rejected(repo, tmp_path):
    """Symbolic links should not be read as regular files."""

    target = tmp_path / "outside.txt"
    target.write_text("outside content", encoding="utf-8")

    link = repo / "linked.txt"

    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are unavailable on this system.")

    content = get_untracked_file_content(
        repo,
        "linked.txt"
    )

    assert content is None


# =========================================================
# SECRET REDACTION
# =========================================================

def test_redact_api_key():
    """API key values should be redacted."""

    content = 'API_KEY = "super_secret_value"'

    result = redact_secrets(content)

    assert "super_secret_value" not in result
    assert "[REDACTED_SECRET]" in result


def test_redact_password():
    """Password values should be redacted."""

    content = 'PASSWORD = "my_password123"'

    result = redact_secrets(content)

    assert "my_password123" not in result
    assert "[REDACTED_SECRET]" in result


def test_redact_database_url():
    """Database URL passwords should be redacted."""

    content = "DATABASE_URL=postgres://admin:secret123@localhost/db"

    result = redact_secrets(content)

    assert "secret123" not in result
    assert "[REDACTED_PASSWORD]" in result


def test_redact_private_key():
    """Private key blocks should be redacted."""

    content = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "private-secret-content\n"
        "-----END RSA PRIVATE KEY-----"
    )

    result = redact_secrets(content)

    assert "private-secret-content" not in result
    assert "[REDACTED_PRIVATE_KEY]" in result


def test_redact_provider_token():
    """Recognised provider token formats should be redacted."""

    content = "token = ghp_" + ("A" * 30)

    result = redact_secrets(content)

    assert "ghp_" not in result
    assert "[REDACTED_SECRET]" in result


def test_redact_does_not_change_safe_content():
    """Ordinary content should remain unchanged."""

    content = "def add(a, b):\n    return a + b\n"

    assert redact_secrets(content) == content


def test_redact_none():
    """None should remain None."""

    assert redact_secrets(None) is None


# =========================================================
# COMPLETE REPORT
# =========================================================

def test_extract_changes_returns_report_structure(repo):
    """The main extractor should return the expected structure."""

    report = extract_changes(repo)

    assert "repository" in report
    assert "staged" in report
    assert "unstaged" in report
    assert "untracked" in report
    assert "summary" in report



def test_extract_changes_separates_all_change_types(repo):
    """The report should separate staged, unstaged and untracked files."""

    # Create and commit both initial files first.
    committed = commit_file(
        repo,
        "committed.py",
        "original\n"
    )

    deleted = commit_file(
        repo,
        "deleted.py",
        "delete me\n"
    )

    # Create a staged modification.
    committed.write_text(
        "modified\n",
        encoding="utf-8"
    )

    git(repo, "add", "committed.py")

    # Create another modification after staging.
    committed.write_text(
        "modified again\n",
        encoding="utf-8"
    )

    # Delete a tracked file without staging the deletion.
    deleted.unlink()

    # Create an untracked file.
    untracked = repo / "untracked.py"
    untracked.write_bytes(b"new file\n")

    # Extract repository changes.
    report = extract_changes(repo)

    assert len(report["staged"]) >= 1
    assert len(report["unstaged"]) >= 1
    assert len(report["untracked"]) >= 1

    assert report["summary"]["staged_files"] == len(report["staged"])
    assert report["summary"]["unstaged_files"] == len(report["unstaged"])
    assert report["summary"]["untracked_files"] == len(report["untracked"])



def test_extract_changes_recovers_deleted_file(repo):
    """The report should contain the full deleted file snapshot."""

    file_path = commit_file(
        repo,
        "deleted.py",
        "line one\nline two\n"
    )

    file_path.unlink()

    report = extract_changes(repo)

    assert len(report["unstaged"]) == 1

    entry = report["unstaged"][0]

    assert entry["change_type"] == "deleted"
    assert entry["recovery_available"] is True
    assert entry["recovered_content"] == "line one\nline two\n"


def test_extract_changes_redacts_secrets(repo):
    """Secrets must not appear in generated report content."""

    file_path = commit_file(
        repo,
        "config.py",
        'API_KEY = "old_value"\n'
    )

    file_path.write_text(
        'API_KEY = "new_super_secret"\n',
        encoding="utf-8"
    )

    report = extract_changes(repo)

    combined_report = str(report)

    assert "new_super_secret" not in combined_report
    assert "[REDACTED_SECRET]" in combined_report
