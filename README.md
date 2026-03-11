# 🧾 Invoice OCR Extractor

A production-ready web system that extracts table data from scanned PDF invoices and exports the results to Excel. Built with FastAPI, PaddleOCR, Celery, Redis, and Docker.

---

## 📐 Architecture Overview

```
┌──────────────┐     ┌─────────────────────────────────────────────┐
│   Browser    │────▶│              Nginx (Reverse Proxy)           │
└──────────────┘     └──────────────────┬──────────────────────────┘
                                        │
                              ┌─────────▼──────────┐
                              │   FastAPI (Web)     │
                              │  /upload            │
                              │  /status/{job_id}   │
                              │  /download/{job_id} │
                              └─────────┬──────────┘
                                        │ Push Job
                              ┌─────────▼──────────┐
                              │   Redis Queue       │
                              └─────────┬──────────┘
                                        │ Consume Job
                              ┌─────────▼──────────┐
                              │  Celery Worker      │
                              │  ┌───────────────┐  │
                              │  │ pdf2image     │  │
                              │  │ OpenCV Prep   │  │
                              │  │ PaddleOCR     │  │
                              │  │ Regex Parser  │  │
                              │  │ Excel Export  │  │
                              │  └───────────────┘  │
                              └────────────────────┘
```

### Processing Pipeline

```
PDF Upload
    ↓
Convert PDF pages → Images (pdf2image)
    ↓
Preprocess Images (OpenCV: grayscale → denoise → threshold)
    ↓
Run PaddleOCR on each page image
    ↓
Extract raw text lines
    ↓
Detect rows matching invoice item pattern (Regex)
    ↓
Build structured JSON (part_code, quantity, unit_price, amount)
    ↓
Export to Excel (.xlsx) — sheet: Invoice_Items
    ↓
Serve for download
```

---

## 📁 Folder Structure

```
invoice-ocr-system/
├── README.md                   # This file
├── requirements.txt            # Python dependencies
├── docker-compose.yml          # Multi-service orchestration
│
├── app/
│   ├── main.py                 # FastAPI app factory & startup
│   ├── config.py               # Settings (env-driven, Pydantic)
│   │
│   ├── api/
│   │   └── routes.py           # API endpoints (thin layer)
│   │
│   ├── services/
│   │   ├── ocr_service.py      # PDF→Image→OCR pipeline
│   │   ├── parser_service.py   # Regex extraction & structuring
│   │   └── excel_service.py    # Excel generation (openpyxl)
│   │
│   ├── models/
│   │   └── invoice_model.py    # Pydantic data models
│   │
│   └── utils/
│       └── file_utils.py       # File helpers, path management
│
├── workers/
│   └── worker.py               # Celery app + task definitions
│
├── templates/
│   └── index.html              # Upload UI (Jinja2)
│
├── storage/
│   ├── uploads/                # Incoming PDFs
│   └── outputs/                # Generated Excel files
│
├── docker/
│   ├── Dockerfile              # App + Worker image
│   └── nginx.conf              # Nginx reverse proxy config
│
├── scripts/
│   └── run_dev.sh              # Local dev startup script
│
└── tests/
    └── test_parser.py          # Unit tests for parser service
```

---

## 🚀 Quick Start

### Prerequisites

- Docker & Docker Compose installed
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/your-org/invoice-ocr-system.git
cd invoice-ocr-system
```

### 2. Run with Docker (Recommended)

```bash
docker-compose up --build
```

Then open: **http://localhost**

### 3. Local Development (Without Docker)

#### Install system dependencies (Ubuntu/Debian)

```bash
sudo apt-get update && sudo apt-get install -y \
    poppler-utils \
    libgl1-mesa-glx \
    libglib2.0-0
```

#### Install Python dependencies

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

#### Start Redis (required)

```bash
docker run -d -p 6379:6379 redis:7-alpine
```

#### Run services

```bash
# Terminal 1 — FastAPI web server
bash scripts/run_dev.sh web

# Terminal 2 — Celery worker
bash scripts/run_dev.sh worker
```

Visit: **http://localhost:8000**

---

## 🔧 Configuration

Environment variables (can be set in `.env` or `docker-compose.yml`):

| Variable | Default | Description |
|---|---|---|
| `REDIS_URL` | `redis://redis:6379/0` | Redis connection string |
| `UPLOAD_DIR` | `storage/uploads` | PDF storage path |
| `OUTPUT_DIR` | `storage/outputs` | Excel output path |
| `MAX_UPLOAD_SIZE_MB` | `20` | Max PDF upload size |
| `LOG_LEVEL` | `INFO` | Logging verbosity |

---

## 📡 API Reference

### `POST /upload`
Upload a PDF invoice for processing.

- **Body**: `multipart/form-data` with `file` field
- **Returns**: `{ "job_id": "uuid", "status": "queued" }`

### `GET /status/{job_id}`
Check job processing status.

- **Returns**: `{ "job_id": "...", "status": "queued|processing|done|failed", "error": null }`

### `GET /download/{job_id}`
Download the generated Excel file.

- **Returns**: Excel `.xlsx` file (Content-Disposition: attachment)

---

## 🧪 Running Tests

```bash
pytest tests/ -v
```

---

## 🐳 Docker Services

| Service | Image | Port | Role |
|---|---|---|---|
| `web` | `invoice-ocr/app` | 8000 | FastAPI server |
| `worker` | `invoice-ocr/app` | — | Celery OCR worker |
| `redis` | `redis:7-alpine` | 6379 | Job queue + result backend |
| `nginx` | `nginx:alpine` | 80 | Reverse proxy |

---

## 📦 Key Dependencies

| Package | Purpose |
|---|---|
| `fastapi` | Web framework |
| `uvicorn` | ASGI server |
| `paddleocr` | OCR engine |
| `paddlepaddle` | PaddlePaddle ML backend |
| `pdf2image` | PDF → image conversion |
| `opencv-python-headless` | Image preprocessing |
| `openpyxl` | Excel file generation |
| `celery` | Distributed task queue |
| `redis` | Queue broker & result backend |
| `pydantic-settings` | Config management |

---

## 📝 License

MIT License — see [LICENSE](LICENSE) for details.
