
from pathlib import Path

import pytest

from repoguardian.analyzer import get_file_info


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
