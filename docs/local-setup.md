# Local Development Setup Guide (Windows)

This document provides step-by-step instructions for running the SmartAssist system on Windows.

## 1. Prerequisites
- Python 3.11+
- Node.js 18+ & npm
- Git
- Neon PostgreSQL connection string

## 2. Environment Configuration

### Backend Configuration
Create `backend/.env` based on `backend/.env.example`:
```ini
DATABASE_URL=postgresql+asyncpg://<user>:<password>@<host>/<dbname>?ssl=require
DATABASE_URL_DIRECT=postgresql+asyncpg://<user>:<password>@<direct-host>/<dbname>?ssl=require
JWT_SECRET_KEY=<generate_with_secrets_token_urlsafe_64>
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=1440
ENVIRONMENT=development
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000
DEFAULT_TIMEZONE=Asia/Kolkata
SCHEDULER_SECRET=<random_secret_token>
```

### Frontend Configuration
Create `frontend/.env` based on `frontend/.env.example`:
```ini
# In development, the Vite dev server proxies /api to http://127.0.0.1:8000
VITE_API_BASE_URL=
```

## 3. Python Virtual Environment Setup
From the project root:
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

## 4. Frontend Setup
From the project root:
```powershell
cd frontend
npm install
```

## 5. Running the Application
To run both backend and frontend concurrently in two separate command windows:
```cmd
start_dev.bat
```

Or run individually:
- Backend: `run_backend.bat` (serves at http://127.0.0.1:8000)
- Frontend: `cd frontend && npm run dev` (serves at http://127.0.0.1:5173)

## 6. Running Tests
- Backend tests:
  ```powershell
  .\venv\Scripts\pytest.exe tests/
  ```
- Frontend tests:
  ```powershell
  cd frontend
  npm test
  npm run lint
  ```

