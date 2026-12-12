from pathlib import Path

IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "__pycache",
    ".pytest.cache",
    "node_modules",
    "dist",
    "build"}

LANGUAGE_MAP=LANGUAGE_MAP = {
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
    repo_path=Path(repo_path).resolve()
    if not repo_path.is_dir():
        raise ValueError("Repository Directory doesn't exist.")
    discovered_files = []
    for file_path in repo_path.rglob("*"):
        if file_path.is_dir():
            continue
        if any(part in IGNORED_DIRECTORIES for part in file_path.parts):
            continue
        discovered_files.append(file_path)
    return discovered_files

def get_file_info(file_path):
    file_path=Path(file_path)
    file_name = file_path.name
    extension = file_path.suffix.lower()
    file_size = file_path.stat().st_size
    language = LANGUAGE_MAP.get(extension,"Unknown")
    
    return{
        "file_name":file_name,
        "extension": extension,
        "size_bytes": file_size,
        "language": language,
        "path": str(file_path.resolve())
    }