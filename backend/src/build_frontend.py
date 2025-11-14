"""Utility to build the frontend (runs npm install && npm run build) when Node is available.

Usage:
    python scripts/build_frontend.py

This exists to help produce a production `frontend/dist` folder which the backend will serve automatically.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

# Resolve project root (../../) so this script works from within backend/src
PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND = PROJECT_ROOT / "frontend"


def check_node():
    try:
        out = subprocess.check_output(["node", "--version"], stderr=subprocess.STDOUT)
        out2 = subprocess.check_output(["npm", "--version"], stderr=subprocess.STDOUT)
        print(f"node: {out.decode().strip()}, npm: {out2.decode().strip()}")
        return True
    except Exception as e:
        print("Node/npm not available in PATH:", e)
        return False


def run(cmd, cwd):
    print("$", " ".join(cmd))
    proc = subprocess.Popen(cmd, cwd=cwd)
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}")


def main():
    if not FRONTEND.exists():
        print("No frontend folder found at", FRONTEND)
        sys.exit(1)
    if not check_node():
        print("Please install Node.js and npm: https://nodejs.org/")
        sys.exit(1)
    # install deps
    run(["npm", "install"], cwd=str(FRONTEND))
    # build
    run(["npm", "run", "build"], cwd=str(FRONTEND))
    dist = FRONTEND / "dist"
    if dist.exists():
        print("Built frontend to", dist)
    else:
        print("Build finished but dist not found. Check frontend build output.")


if __name__ == '__main__':
    main()
