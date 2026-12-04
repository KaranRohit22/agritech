# AgriTech

Smart agriculture assistance web application built with **Python + Flask**, **MySQL / SQLite**, **HTML/CSS/JavaScript + Chart.js**, and backend **YOLO11m** plant disease inference.

## Features Implemented (57-Feature Suite)
- **Farmer Module:** Registration/Login, Profile & Farm CRUD, Crop Selection & Management, Dashboard.
- **AI & Smart Agriculture:** Backend YOLO11m Plant Disease Detection, Traceable Diagnosis, Multi-day Treatment & Recovery Planner, Weather + Crop Disease Risk & Early Warnings, Explainable Crop Recommendation, Daily Farm Copilot, and Grounded Smart Farm Knowledge Assistant.
- **Weather & Environment:** Current Observations, 24h Forecasts (Chart.js), Weather-Based Farming Alerts, District & GPS Updates.
- **Market & Trading:** Gov Mandi Rates, Approved Local Buyer Offers, Price History Charts, Threaded Buyer-Farmer Enquiries.
- **Agriculture Products & Shops:** Seeds, Fertilizers & Crop-Care Listings, Nearby GPS/District Shop Discovery, Shop Owner Dashboard & Stock Management.
- **Admin & Governance:** CLI-provisioned Admin, User Management, Buyer/Shop Profile & Listing Verification, Flagged Reports, KB Manager, Audit Logs.
- **Notifications, History & Reports:** 6-category Notification Centre, Disease/Crop/Activity/Enquiry History, Printable Reports & CSV Exports.
- **Platform:** Full English, Hindi, and Gujarati translations, Light/Dark Themes, Responsive Desktop & Mobile UI, Search/Filters & Pagination.

## Local Setup

1. Activate virtual environment:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
2. Install dependencies if needed (`python -m pip install -r requirements.txt`).
3. Configure `.env` (see `.env.example` for MySQL / `YOLO_MODEL_PATH` / `MANDI_API_KEY` / `GEMINI_API_KEY`).
4. Initialize database and optionally create an Admin:
   ```powershell
   python -m flask --app run init-db
   python -m flask --app run create-admin
   ```
5. Start the server:
   ```powershell
   python run.py
   ```
6. Run tests:
   ```powershell
   python -m pytest -v
   ```
