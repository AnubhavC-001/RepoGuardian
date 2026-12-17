
from pathlib import Path

import pytest

from repoguardian.scanner import scan_repository, run_git_command


# --------------------------------------------------
# HELPER FUNCTION
# --------------------------------------------------

def create_test_repository(repo_path):
    """
    Create and initialise a temporary Git repository.
    """

    repo_path.mkdir(parents=True)

    # Initialise Git
    run_git_command(repo_path, "init")

    # Configure Git identity for test commits
    run_git_command(repo_path, "config", "user.name", "Test User")
    run_git_command(repo_path, "config", "user.email", "test@example.com")

    return repo_path


def create_committed_file(repo, filename="app.py", content='print("Hello")'):
    """
    Create a file and commit it to the repository.
    """

    file = repo / filename
    file.write_text(content, encoding="utf-8")

    run_git_command(repo, "add", filename)
    run_git_command(repo, "commit", "-m", "Add test file")

    return file


# --------------------------------------------------
# TEST 1: INVALID REPOSITORY PATH
# --------------------------------------------------

def test_invalid_repository_path():
    """Verify that an invalid path raises ValueError."""

    invalid_path = Path("D:/RepoGuardian/nonexistent_folder")

    with pytest.raises(ValueError):
        scan_repository(invalid_path)


# --------------------------------------------------
# TEST 2: CLEAN REPOSITORY
# --------------------------------------------------

def test_clean_repository(tmp_path):
    """Verify that a clean repository is detected."""

    repo = create_test_repository(tmp_path / "clean_repo")

    create_committed_file(repo)

    result = scan_repository(repo)

    assert result["clean"] is True
    assert result["modified"] == []
    assert result["added"] == []
    assert result["deleted"] == []
    assert result["untracked"] == []
    assert result["renamed"] == []
    assert result["conflicted"] == []


# --------------------------------------------------
# TEST 3: MODIFIED FILE
# --------------------------------------------------

def test_modified_file(tmp_path):
    """Verify that modified files are detected."""

    repo = create_test_repository(tmp_path / "modified_repo")

    file = create_committed_file(repo)

    # Modify the existing file
    file.write_text('print("Modified")', encoding="utf-8")

    result = scan_repository(repo)

    assert result["modified"] == ["app.py"]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 4: UNTRACKED FILE
# --------------------------------------------------

def test_untracked_file(tmp_path):
    """Verify that untracked files are detected."""

    repo = create_test_repository(tmp_path / "untracked_repo")

    create_committed_file(repo)

    # Create a new file without staging it
    new_file = repo / "notes.txt"
    new_file.write_text("New file", encoding="utf-8")

    result = scan_repository(repo)

    assert result["untracked"] == ["notes.txt"]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 5: STAGED ADDED FILE
# --------------------------------------------------

def test_added_file(tmp_path):
    """Verify that staged additions are detected."""

    repo = create_test_repository(tmp_path / "added_repo")

    create_committed_file(repo)

    # Create and stage a new file
    new_file = repo / "config.py"
    new_file.write_text("DEBUG = True", encoding="utf-8")

    run_git_command(repo, "add", "config.py")

    result = scan_repository(repo)

    assert result["added"] == ["config.py"]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 6: DELETED FILE
# --------------------------------------------------

def test_deleted_file(tmp_path):
    """Verify that deleted files are detected."""

    repo = create_test_repository(tmp_path / "deleted_repo")

    create_committed_file(repo)

    # Delete the tracked file
    run_git_command(repo, "rm", "app.py")

    result = scan_repository(repo)

    assert result["deleted"] == ["app.py"]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 7: RENAMED FILE
# --------------------------------------------------

def test_renamed_file(tmp_path):
    """Verify that renamed files are detected."""

    repo = create_test_repository(tmp_path / "renamed_repo")

    create_committed_file(repo)

    # Rename the tracked file
    run_git_command(repo, "mv", "app.py", "application.py")

    result = scan_repository(repo)

    assert result["renamed"] == ["application.py"]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 8: DETACHED HEAD
# --------------------------------------------------

def test_detached_head(tmp_path):
    """Verify that detached HEAD is identified."""

    repo = create_test_repository(tmp_path / "detached_repo")

    create_committed_file(repo)

    # Switch to detached HEAD
    run_git_command(repo, "checkout", "--detach", "HEAD")

    result = scan_repository(repo)

    assert result["branch"] == "Detached HEAD"
    assert result["clean"] is True


# --------------------------------------------------
# TEST 9: FILENAME CONTAINING SPACES
# --------------------------------------------------

def test_filename_with_spaces(tmp_path):
    """Verify that filenames containing spaces are detected."""

    repo = create_test_repository(tmp_path / "spaces_repo")

    # Create a file whose name contains spaces
    filename = "my notes.txt"

    file = repo / filename
    file.write_text("Testing filenames", encoding="utf-8")

    result = scan_repository(repo)

    assert result["untracked"] == [filename]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 11: RENAMED FILE CONTAINING ARROW
# --------------------------------------------------

def test_renamed_file_with_spaces(tmp_path):
    """Verify that renamed filenames containing arrows are handled."""

    repo = create_test_repository(tmp_path / "arrow_repo")

    create_committed_file(repo)

    # Rename the file to a name containing ' -> '
    new_filename = "application version 2.py"

    run_git_command(repo, "mv", "app.py", new_filename)

    result = scan_repository(repo)

    assert result["renamed"] == [new_filename]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 12: FILENAME WITH LEADING AND TRAILING SPACES
# --------------------------------------------------

def test_filename_with_leading_spaces(tmp_path):
    """Verify that filename whitespace is preserved."""

    repo = create_test_repository(tmp_path / "whitespace_repo")

    filename = " notes file.txt"

    file = repo / filename
    file.write_text("Testing whitespace", encoding="utf-8")

    result = scan_repository(repo)

    assert result["untracked"] == [filename]
    assert result["clean"] is False


# --------------------------------------------------
# TEST 13: MIXED STAGED AND UNSTAGED CHANGES
# --------------------------------------------------

def test_mixed_staged_and_unstaged_changes(tmp_path):
    """Verify that staged and unstaged modifications are detected."""

    repo = create_test_repository(tmp_path / "mixed_changes_repo")

    # Create and commit two files
    app_file = create_committed_file(repo, "app.py")
    notes_file = create_committed_file(repo, "notes.txt", "Original notes")

    # Modify and stage the first file
    app_file.write_text('print("Staged change")', encoding="utf-8")
    run_git_command(repo, "add", "app.py")

    # Modify the second file without staging it
    notes_file.write_text("Unstaged change", encoding="utf-8")

    result = scan_repository(repo)

    assert set(result["modified"]) == {"app.py", "notes.txt"}
    assert result["clean"] is False

# --------------------------------------------------
# TEST 10: REPOSITORY INFORMATION
# --------------------------------------------------

def test_repository_information(tmp_path):
    """Verify that repository path and branch are returned."""

    repo = create_test_repository(tmp_path / "information_repo")

    create_committed_file(repo)

    result = scan_repository(repo)

    assert result["repository"] == str(repo.resolve())
    assert result["branch"] != ""
    assert "clean" in result
