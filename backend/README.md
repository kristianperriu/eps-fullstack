Unlearning Backend
===================

How to run (Windows PowerShell)
--------------------------------

From the project root (d:\unlearning), start the API with either of these:

- python main.py
- python -m uvicorn backend.src.app:app --reload --host 0.0.0.0 --port 8000

Notes
-----

- Do NOT run backend/src/app.py directly. It will exit with an error. The module must be imported as "backend.src.app" so that relative imports work.
- Ensure you are using the project's virtual environment (d:\unlearning\.venv). In PowerShell, the commands above will automatically use it if your VS Code Python interpreter is set to that venv.
