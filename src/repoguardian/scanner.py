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
    return result.stdout.strip()