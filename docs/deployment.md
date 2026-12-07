# Deployment Guide

This document outlines how to deploy both the backend and frontend of the Smart Lost-Person Assistance System.

## Backend Deployment (FastAPI)

The backend is a standard FastAPI application. It can be deployed to any platform that supports Python web services (e.g., Render, Railway, AWS ECS, Heroku).

### Prerequisites
1. **Python 3.14+**
2. **PostgreSQL Database** (e.g., Neon).
3. **Environment Variables**:
   - `DATABASE_URL`: Connection string to your PostgreSQL database (must use the standard `postgresql://` prefix).
   - `JWT_SECRET_KEY`: A highly secure random string for signing JWT tokens.
   - Any other tuning variables as defined in `app/core/config.py`.

### Steps
1. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
2. **Run Database Migrations**:
   Run Alembic to ensure the production database schema is up-to-date:
   ```bash
   alembic upgrade head
   ```
3. **Start the Server**:
   Start the application using Uvicorn:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

## Frontend Deployment (React + Vite)

The frontend is a static React application built with Vite. It can be hosted on platforms like Vercel, Netlify, Cloudflare Pages, or any standard web server.

### Prerequisites
1. **Node.js** (v18+)
2. **Environment Variables**:
   - `VITE_API_BASE_URL`: The public URL of your deployed backend (e.g., `https://api.yourdomain.com`). If not set, it defaults to `http://localhost:8000`.
   - `VITE_GOOGLE_MAPS_API_KEY`: Your Google Maps JavaScript API key (required for the map component).

### Steps
1. **Install Dependencies**:
   ```bash
   npm install
   ```
2. **Build for Production**:
   ```bash
   npm run build
   ```
3. **Deploy**:
   Upload the contents of the `dist` directory to your static hosting provider. For platforms like Vercel or Netlify, you typically just connect the repository and specify `npm run build` as the build command and `dist` as the output directory.

## Security Considerations
- **CORS**: Ensure the backend's `main.py` has the frontend's production domain added to the `allow_origins` list in the CORS middleware.
- **HTTPS**: Always serve both backend and frontend over HTTPS in production.
- **Secrets**: Never commit `.env` files. Provide environment variables through your hosting platform's secure configuration manager.
