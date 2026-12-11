import subprocess
import ast
from pathlib import Path
import pytest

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
    """scan local repo and return the staus"""
    repo_path=Path(repo_path).resolve()
    #check if dir exists
    if not repo_path.is_dir():
        raise ValueError("Repo dir doesn't exist")
    run_git_command(repo_path,"rev-parse","--show-toplevel")
    #identify  current branch
    branch = run_git_command(repo_path,"branch","--show-current")
    if not branch:
        branch = "Detached HEAD"
    #get machine readable git status
    status_output=run_git_command(repo_path,"status","--porcelain")
    modified=[]
    added=[]
    deleted=[]
    untracked=[]
    renamed=[]
    conflicted=[]
    #process each changed line
    for line in status_output.splitlines():
        
        print(repr(line))
        status = line[:2]
        filename = line[3:].strip()
        
        # Decode Git's quoted filename representation
        if filename.startswith('"') and filename.endswith('"'):
            filename = ast.literal_eval(filename)

        # Untracked files
        if status == "??":
            untracked.append(filename)

        # Merge conflicts
        elif status in ("DD", "AU", "UD", "UA", "DU", "AA", "UU"):
            conflicted.append(filename)

        # Renamed files
        elif "R" in status:
            if " -> " in filename:
                old_name, new_name = filename.split(" -> ", 1)
                renamed.append(new_name)
            else:
                renamed.append(filename)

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
