# IntelliTraffic AI – Smart Traffic Monitoring & Analytics System

A lightweight, CPU-optimized, browser-based traffic monitoring and analytics web application built with **Django**, **Megvii YOLOX (ONNX Runtime CPU)**, **OpenCV**, **SQLite**, **Bootstrap 5**, and **Chart.js**.

---

## Key Features

- **Permissive AI Vehicle Detection:** Detects **Car, Motorcycle, Bus, Truck, and Bicycle** using Megvii `YOLOX-Tiny` or `YOLOX-Nano` (`416x416` ONNX Runtime CPU) behind a modular `BaseDetector` interface.
- **IoU Vehicle Tracking & Duplicate-Free Counting:** Assigns persistent tracking IDs across frames, smooths categories via confidence-weighted voting, and counts unique vehicles crossing a configurable directional virtual line (`Both`, `Inbound`, `Outbound`).
- **Traffic Density Analysis:** Computes an estimated visual traffic density index (`Low` / `Medium` / `High`) from active vehicle counts and 2D bounding-box frame occupancy thresholds. *(Note: this is a visual proxy, not an exact physical road capacity measurement.)*
- **Non-Blocking Background Worker:** Video processing runs outside Django HTTP requests in a single-instance background worker process (`manage.py run_worker`) with SQLite WAL mode, keeping the browser responsive on CPU-only laptops (Intel Core i5-12450H, 8 GB RAM).
- **Interactive Dark-Themed SaaS Dashboard:**
  1. **Overview** (8 live KPI cards, 4 interactive Chart.js charts, recent analyses & alerts, active job banner)
  2. **Video Analysis** (Drag-and-drop MP4/AVI/MOV upload with progress bar, virtual line preview, Start/Cancel, live progress polling, browser-playable WebM VP8 output, download)
  3. **Vehicle Monitoring** (Searchable, filterable, paginated tracked vehicle records)
  4. **Traffic Analytics** (Working Date Range, Category, Analysis, and Hourly/Daily/Weekly filters + historical variance + CSV export)
  5. **Density Analysis** (Timeline & level breakdown charts)
  6. **Alerts** (Auto-generated high-density & heavy-vehicle alerts with acknowledge workflow)
  7. **Analysis History** (Search, filter, sort, pagination, and delete with confirmation modal)
  8. **Reports** (Date-wise reports, category totals, congestion history, 4 CSV report downloads)
  9. **Settings** (Model variant, confidence/NMS thresholds, frame skip, density thresholds)

---

## Project Structure

```text
intellitraffic_ai/
├── config/                 # Django settings, URLs, WSGI/ASGI
├── accounts/               # Auth (login/register/logout) & SystemSettings
├── dashboard/              # Overview KPIs, charts, global nav context
├── videos/                 # VideoUpload, ProcessingJob, AnalysisResult, upload/history views
├── detection/              # VehicleDetection, TrafficRecord, modular AI services & run_worker
│   ├── services/
│   │   ├── base.py         # BaseDetector interface
│   │   ├── yolox_detector.py # Megvii YOLOX ONNX Runtime CPU singleton detector
│   │   ├── tracker.py      # Lightweight IoU + centroid fallback tracker
│   │   ├── counter.py      # Directional virtual line-crossing counter
│   │   ├── density.py      # Visual occupancy & count density estimator
│   │   ├── pipeline.py     # Video chunk processor & WebM VP8 annotator
│   │   └── worker_runner.py # Single-instance background worker orchestration
│   └── management/commands/run_worker.py
├── analytics/              # Traffic Analytics, Density Analysis, Reports, CSV exports
├── alerts/                 # Alert model and congestion alert management
├── models_weights/         # yolox_tiny.onnx and yolox_nano.onnx
├── sample_data/            # Sample road traffic clips for testing
├── static/                 # Dark theme CSS and Vanilla JS helpers
├── templates/              # Bootstrap 5 + Chart.js templates
├── tests/                  # AI unit tests and full Django E2E integration tests
├── LICENSES.md             # Third-party & commercial licensing verification
└── requirements.txt
```

---

## Windows Setup & Installation

1. **Navigate to the project directory**
   ```powershell
   cd <path-to>\intellitraffic_ai
   ```

2. **Create and activate a Python 3.11 virtual environment (recommended)**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

3. **Configure environment variables (required for production)**
   Copy `.env.example` to `.env` and generate a strong random `DJANGO_SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```
   Paste the generated key into `DJANGO_SECRET_KEY` in `.env`, and update `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` for your host/domain.

4. **Apply database migrations & collect static assets**
   ```powershell
   python manage.py migrate
   python manage.py collectstatic --noinput
   ```

5. **Download YOLOX ONNX weights (if not already present in `models_weights/`)**
   - `yolox_tiny.onnx`: `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx`
   - `yolox_nano.onnx`: `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx`

---

## Running in Production (Waitress WSGI + WhiteNoise)

### Terminal 1 – Start Production WSGI Server
```powershell
python serve_prod.py
```

### Terminal 2 – Start Dedicated AI Worker
For production deployments, set `AUTO_START_WORKER=False` in `.env` and run the worker as a dedicated process/service:
```powershell
python manage.py run_worker
```

> **HTTPS Reverse Proxy:** When hosting behind Nginx, Caddy, or IIS with TLS, set `DJANGO_ENABLE_HTTPS=True` and add your domain to `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` in `.env`. A liveness endpoint is exposed at `/health/`.

## Running Locally (Development)

```powershell
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser, create an operator account on **Create account** (or sign in), and begin analyzing videos.

---

## Running Automated Tests

```powershell
python manage.py check
python manage.py test tests -v 2
```

---

## Sample Video Testing Workflow

1. Sign in at `http://127.0.0.1:8000/accounts/login/`.
2. Navigate to **Video Analysis** in the left sidebar.
3. Drag and drop `sample_data/road_traffic_sample.mp4` into the upload area and click **Upload Video**.
4. Preview the original video and adjust the **Virtual Counting Line Position** slider (e.g., `60%`) and **Counting Direction** (`Both Directions`).
5. Click **Start Analysis**. You can safely navigate to **Overview** or **Settings** while processing continues in the background worker.
6. Return to **Video Analysis** to watch the annotated WebM output, inspect category-wise vehicle counts and density status, or click **Download Processed Video**.
7. Explore **Overview**, **Vehicle Monitoring**, **Traffic Analytics** (apply date/category/granularity filters and export CSV), **Density Analysis**, **Alerts**, **Analysis History**, and **Reports**.
