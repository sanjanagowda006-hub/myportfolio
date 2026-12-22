# CivicAI – AI-Powered Smart Civic Issue Management System

## Run
1. Install Python 3.9+.
2. Windows: double-click `run.bat`. Mac/Linux: `./run.sh`
   (or manually: `pip install -r requirements.txt` then `python app.py`)
3. Open http://127.0.0.1:5000

Admin login: `admin` / `admin123` (override with env vars ADMIN_USER, ADMIN_PASS, SECRET_KEY).
Maps need an internet connection (Leaflet + OpenStreetMap tiles).

## Pages
- `/report` – submit issue (photo, map pin, live AI suggestion)
- `/track` – status timeline and notifications by complaint ID
- `/map` – all issues on a Leaflet map, coloured by priority
- `/admin` – filter, change status, reassign department

## Design notes
- `ai_engine.py` classifies by keyword rules and predicts priority from severity words.
  OpenCV is optional and only gives a weak fallback hint. Swap in a trained ML model there.
- Database is SQLite (zero setup). For MySQL, replace the `sqlite3` calls in `app.py`.
- Frontend is server-rendered HTML/CSS/JS rather than React, to keep it runnable with one command.
