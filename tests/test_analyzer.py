from pathlib import Path
import pytest
from pathlib import Path

from repoguardian.analyzer import (
    get_file_info,
    analyze_repository,
    discover_files
)


# Test whether the correct file name is extracted
def test_file_name(tmp_path):
    file = tmp_path / "main.py"
    file.write_text('print("Hello")', encoding="utf-8")

    result = get_file_info(file)

    assert result["file_name"] == "main.py"


# Test whether the correct extension is extracted
def test_file_extension(tmp_path):
    file = tmp_path / "main.py"
    file.write_text("print('Hello')", encoding="utf-8")

    result = get_file_info(file)

    assert result["extension"] == ".py"


# Test whether file size is calculated correctly
def test_file_size(tmp_path):
    file = tmp_path / "main.py"
    content = "Hello"
    file.write_text(content, encoding="utf-8")

    result = get_file_info(file)

    assert result["size_bytes"] == 5


# Test whether the programming language is identified
def test_language_detection(tmp_path):
    file = tmp_path / "main.py"
    file.write_text("print('Hello')", encoding="utf-8")

    result = get_file_info(file)

    assert result["language"] == "Python"


# Test the fallback for unsupported extensions
def test_unknown_extension(tmp_path):
    file = tmp_path / "data.xyz"
    file.write_text("Some content", encoding="utf-8")

    result = get_file_info(file)

    assert result["language"] == "Unknown"


# Test analysis of multiple files
def test_analyze_multiple_files(tmp_path):
    (tmp_path / "main.py").write_text("print('Hello')", encoding="utf-8")
    (tmp_path / "app.java").write_text("class App {}", encoding="utf-8")

    result = analyze_repository(tmp_path)

    assert len(result) == 2


# Test metadata returned by repository analysis
def test_analyze_file_metadata(tmp_path):
    (tmp_path / "main.py").write_text("Hello", encoding="utf-8")

    result = analyze_repository(tmp_path)

    assert result[0]["file_name"] == "main.py"
    assert result[0]["language"] == "Python"
    assert result[0]["size_bytes"] == 5


# Test analysis of an empty repository
def test_analyze_empty_repository(tmp_path):
    result = analyze_repository(tmp_path)

    assert result == []


# Test whether ignored directories are excluded
def test_analyze_ignores_directories(tmp_path):
    ignored_dir = tmp_path / ".venv"
    ignored_dir.mkdir()

    (ignored_dir / "hidden.py").write_text("print('Hidden')", encoding="utf-8")
    (tmp_path / "main.py").write_text("print('Visible')", encoding="utf-8")

    result = analyze_repository(tmp_path)

    assert len(result) == 1
    assert result[0]["file_name"] == "main.py"


# Test invalid repository path
def test_analyze_invalid_repository(tmp_path):
    invalid_path = tmp_path / "missing"

    with pytest.raises(ValueError):
        analyze_repository(invalid_path)

def test_repository_inside_venv_parent(tmp_path):
    # Create a repository inside a parent directory named venv
    repo = tmp_path / "venv" / "my_repo"
    repo.mkdir(parents=True)

    # Create a file inside the repository
    (repo / "main.py").write_text(
        "print('Hello')",
        encoding="utf-8"
    )

    # Analyse the repository
    result = analyze_repository(repo)

    # The file should not be excluded
    assert len(result) == 1
    assert result[0]["file_name"] == "main.py"

def test_ignored_directory_is_not_traversed(tmp_path):
    # Create an ignored directory with a nested file
    ignored_dir = tmp_path / "node_modules"
    ignored_dir.mkdir()

    nested_dir = ignored_dir / "package"
    nested_dir.mkdir()

    (nested_dir / "hidden.js").write_text(
        "console.log('Hidden')",
        encoding="utf-8"
    )

    # Create a normal file
    (tmp_path / "main.py").write_text(
        "print('Visible')",
        encoding="utf-8"
    )

    # Discover repository files
    result = discover_files(tmp_path)

    # Only the normal file should be discovered
    assert len(result) == 1
    assert result[0].name == "main.py"

# Test handling of file access errors
def test_file_access_error(tmp_path, monkeypatch):
    file = tmp_path / "main.py"
    file.write_text("print('Hello')", encoding="utf-8")

    # Simulate a filesystem permission error
    def mock_stat(*args, **kwargs):
        raise PermissionError("Access denied")

    monkeypatch.setattr(Path, "stat", mock_stat)

    result = get_file_info(file)

    assert result["size_bytes"] is None
    assert result["error"] == "Access denied"

# Test whether repository analysis continues after a file error
def test_analyze_continues_after_file_error(tmp_path, monkeypatch):
    main_file = tmp_path / "main.py"
    secret_file = tmp_path / "secret.py"
    app_file = tmp_path / "app.java"

    main_file.write_text("print('Hello')", encoding="utf-8")
    secret_file.write_text("secret", encoding="utf-8")
    app_file.write_text("class App {}", encoding="utf-8")

    original_stat = Path.stat

    # Simulate an access error for only secret.py
    def mock_stat(self, *args, **kwargs):
        if self.name == "secret.py":
            raise PermissionError("Access denied")

        return original_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", mock_stat)

    result = analyze_repository(tmp_path)

    # All three files should still appear in the results
    assert len(result) == 3

    # The inaccessible file should contain error information
    secret_info = next(
        item for item in result
        if item["file_name"] == "secret.py"
    )

    assert secret_info["size_bytes"] is None
    assert secret_info["error"] == "Access denied"

    # Other files should still be analysed successfully
    main_info = next(
        item for item in result
        if item["file_name"] == "main.py"
    )

    assert main_info["error"] is None
# Test whether symbolic file links are skipped
def test_discover_skips_file_symlink(tmp_path):
    target = tmp_path / "original.py"
    target.write_text("print('Hello')", encoding="utf-8")

    link = tmp_path / "linked.py"

    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not supported")

    result = discover_files(tmp_path)

    assert target in result
    assert link not in result


# Test whether symbolic directory links are skipped
def test_discover_skips_directory_symlink(tmp_path):
    target_dir = tmp_path / "original"
    target_dir.mkdir()

    (target_dir / "main.py").write_text(
        "print('Hello')",
        encoding="utf-8"
    )

    link_dir = tmp_path / "linked"

    try:
        link_dir.symlink_to(target_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not supported")

    result = discover_files(tmp_path)

    assert target_dir / "main.py" in result
    assert not any(
        file_path.is_relative_to(link_dir)
        for file_path in result
    )

# Test duplicate filenames in different directories
def test_duplicate_filenames_in_different_directories(tmp_path):
    # Create two separate directories
    frontend = tmp_path / "frontend"
    backend = tmp_path / "backend"

    frontend.mkdir()
    backend.mkdir()

    # Create files with identical names
    frontend_file = frontend / "app.py"
    backend_file = backend / "app.py"

    frontend_file.write_text("print('Frontend')", encoding="utf-8")
    backend_file.write_text("print('Backend')", encoding="utf-8")

    # Analyse the repository
    result = analyze_repository(tmp_path)

    # Both files should be included
    assert len(result) == 2

    # Their filenames should be identical
    assert result[0]["file_name"] == "app.py"
    assert result[1]["file_name"] == "app.py"

    # Their full paths should be different
    assert result[0]["path"] != result[1]["path"]


# Test discovery of files inside deeply nested directories
def test_nested_directory_file(tmp_path):
    # Create a nested directory structure
    nested_dir = tmp_path / "src" / "components" / "ui"
    nested_dir.mkdir(parents=True)

    # Create a file inside the nested directory
    nested_file = nested_dir / "button.py"
    nested_file.write_text(
        "print('Button')",
        encoding="utf-8"
    )

    # Analyse the repository
    result = analyze_repository(tmp_path)

    # Check that the nested file was discovered
    assert len(result) == 1

    # Check the filename
    assert result[0]["file_name"] == "button.py"

    # Check the language
    assert result[0]["language"] == "Python"

    # Check the complete file path
    assert Path(result[0]["path"]) == nested_file.resolve()

def test_empty_file(tmp_path):
    file = tmp_path / "empty.py"
    file.write_text("", encoding="utf-8")

    result = get_file_info(file)

    assert result["file_name"] == "empty.py"
    assert result["size_bytes"] == 0
    assert result["language"] == "Python"
    assert result["error"] is None

def test_unusual_extension(tmp_path):
    file = tmp_path / "data.xyz123"
    file.write_text("Testing", encoding="utf-8")

    result = get_file_info(file)

    assert result["extension"] == ".xyz123"
    assert result["language"] == "Unknown"
    assert result["size_bytes"] == 7