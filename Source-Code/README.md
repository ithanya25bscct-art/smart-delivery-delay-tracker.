# Smart Delivery Delay Tracker

A responsive order-history and delivery-delay tracker for retail shoppers. The
application uses a FastAPI backend and SQLite database; all analytics and
complaint evidence are calculated only from orders saved by the signed-in user.
It does not connect to shopping-platform databases or submit complaints.

## Features

- Account registration, login/logout, profile editing, password hashing,
  session cookies, CSRF protection, and per-user order isolation.
- Create, search, filter, edit, complete, and delete shopping orders.
- Automatic overdue and late-day calculations from promised, actual, and current
  dates, plus upcoming delivery reminders.
- Full order history with platform, date-range, status, and delayed-only filters.
- Platform analytics, repeated-delay detection, on-time rates, average/total
  delay days, and Chart.js status, platform, and monthly performance charts.
- CSV and ReportLab PDF exports, per-order evidence PDFs, and editable complaint
  drafts with prior delayed orders from the user's own history.
- Responsive progressive web app and Capacitor Android configuration.

## Run locally

Python 3.10+ is required.

```powershell
cd Source-Code
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --reload
```

Open <http://127.0.0.1:8000>, create an account, and add your orders. The
database is created automatically at `backend/deliveries.db` by default. To use
a different location, set `SMART_DELIVERY_DATABASE` before starting the server:

```powershell
$env:SMART_DELIVERY_DATABASE = "C:\data\smart-delivery.db"
python -m uvicorn backend.main:app --reload
```

The app starts with no sample orders so dashboard metrics are not misleading.
Existing unowned records in an older database are retained but are not exposed
to any account; assign/import them deliberately if they are real records.

## Tests

```powershell
cd Source-Code
python -m pytest -q
```

The API tests cover registration/login, CRUD, date-derived delay status,
analytics, history filters, CSV/PDF downloads, complaint evidence, migrations,
and cross-account data isolation.

## Production deployment

The included `Dockerfile` runs Uvicorn without development reload and stores
SQLite data under `/data`. Build and run locally:

```powershell
cd Source-Code
docker build -t smart-delivery-delay-tracker .
docker run --rm -p 8000:8000 -e PORT=8000 `
  -v smart-delivery-data:/data smart-delivery-delay-tracker
```

Deploy the container to a host that provides HTTPS and a persistent volume
mounted at `/data`. Set `SMART_DELIVERY_DATABASE=/data/deliveries.db`, expose
the host-provided `PORT`, and configure `/api/health` as the health check.
Back up the SQLite volume regularly. An actual hosted deployment requires a
hosting account and credentials and is not included in this repository.

## Android / Capacitor

Capacitor metadata uses application ID `com.smartdelivery.delaytracker`. The
Android WebView should load the deployed HTTPS application so authentication
cookies and API requests remain same-origin. Install Node.js, npm, Android
Studio, and the Android SDK, then from `Source-Code`:

```powershell
npm install
$env:CAPACITOR_SERVER_URL = "https://YOUR-DEPLOYED-APP.example"
npm run android:assets
npm run android:add
npm run android:sync
npm run android:open
```

Set the final HTTPS URL before building. In Android Studio, create a signed
Android App Bundle (AAB) using your own upload key; never commit signing keys
or passwords. Native Android generation and signed release builds require the
Android toolchain and signing credentials.

## API overview

- `/api/auth/*` - registration, session, profile, login, and logout
- `/api/dashboard`, `/api/analytics`, `/api/notifications`
- `/api/deliveries` - authenticated order CRUD and filtering
- `/api/reports/deliveries.csv` and `/api/reports/deliveries.pdf`
- `/api/reports/deliveries/{order_id}.pdf`
- `/api/complaints/{order_id}` and `/api/reports/complaints/{order_id}.pdf`
- `/api/health` - deployment health check
