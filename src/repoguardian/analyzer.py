from pathlib import Path
import os

IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "dist",
    "build"}

LANGUAGE_MAP = {
    ".py": "Python",
    ".java": "Java",
    ".cpp": "C++",
    ".c": "C",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".html": "HTML",
    ".css": "CSS",
    ".sql": "SQL",
    ".json": "JSON",
    ".md": "Markdown",
}

def discover_files(repo_path):
    """
    Discover files inside a repository,
    excluding unnecessary directories.
    """

    # Convert the supplied path into an absolute Path object
    repo_path = Path(repo_path).resolve()

    # Check whether the repository directory exists
    if not repo_path.is_dir():
        raise ValueError("Repository directory doesn't exist.")

    # Store all discovered file paths
    discovered_files = []

    # Traverse the repository directory recursively
    for root, dirs, files in os.walk(repo_path):
        # Remove ignored directories and symbolic links
        dirs[:] = [
            directory
            for directory in dirs
            if directory not in IGNORED_DIRECTORIES
            and not (Path(root) / directory).is_symlink()
        ]

        # Process files in the current directory
        for filename in files:

            # Construct the complete file path
            file_path = Path(root) / filename

            # Skip symbolic links
            if file_path.is_symlink():
                continue

            # Store normal files
            discovered_files.append(file_path)

    return discovered_files


def get_file_info(file_path):
    """
    Extract basic information about a file.
    """

    file_path = Path(file_path)

    # Extract basic file information
    file_name = file_path.name
    extension = file_path.suffix.lower()

    # Prepare fallback values
    file_size = None
    error = None
    resolved_path = str(file_path)

    # Attempt to retrieve file metadata
    try:
        file_size = file_path.stat().st_size
        resolved_path = str(file_path.resolve())

    except (OSError, RuntimeError) as e:
        error = str(e)

    # Identify the programming language
    language = LANGUAGE_MAP.get(extension, "Unknown")

    # Return the extracted information
    return {
        "file_name": file_name,
        "extension": extension,
        "size_bytes": file_size,
        "language": language,
        "path": resolved_path,
        "error": error
    }


def analyze_repository(repo_path):
    """
    Analyse all discovered files in a repository.
    """

    files = discover_files(repo_path)
    file_info = []
    for file_path in files:
        info = get_file_info(file_path)
        file_info.append(info)
    return file_info