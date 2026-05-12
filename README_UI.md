Flask and FastAPI scaffold for the face app

Flask:
- Run: `python flask_app.py` or use the launcher `run_flask.bat`
- Web UI: http://localhost:5000

FastAPI:
- Run: `uvicorn fastapi_app:app --reload --host 0.0.0.0 --port 8000`
- API endpoints: `/start_camera`, `/stop_camera`, `/enroll`, `/embeddings`

Launcher and shortcut:
- `run_flask.bat` — simple batch launcher that runs the Flask app using `venv310\Scripts\python.exe`.
- `create_desktop_shortcut.ps1` — PowerShell script to create a Desktop shortcut named "Face App" that launches the batch file.
	Run it from PowerShell (with scripts allowed):
	```powershell
	cd D:\Diplom
	.\create_desktop_shortcut.ps1
	```

Notes:
- The scaffold uses `subprocess` to run existing scripts (`yolo_camera.py`, `enroll.py`, `add_user.py`).
- Enrollment and capture are launched as background processes; they still interact with the camera windows.
- On Windows, process termination uses SIGTERM via `os.kill` which generally works; if a process persists, kill it manually via Task Manager.
