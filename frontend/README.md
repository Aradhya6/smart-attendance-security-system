# Smart Attendance & Campus Security — React Frontend

Modern React + Vite frontend replacing the Streamlit UI while communicating directly with the existing FastAPI backend (`http://127.0.0.1:8000`).

## Prerequisites

- Node.js 18+ and npm
- FastAPI backend running on `http://127.0.0.1:8000`

## Environment Configuration

Copy `.env.example` to `.env` if needed:

```env
VITE_API_BASE_URL=/api/v1
VITE_BACKEND_ORIGIN=http://127.0.0.1:8000
```

`vite.config.js` proxies `/api/*` requests to `VITE_BACKEND_ORIGIN` during local development so browser requests work without altering backend CORS configuration.

## Running Locally

```bash
cd frontend
npm install
npm run dev
```

Open **http://127.0.0.1:5173** in your browser.

## Production Build

```bash
cd frontend
npm run build
```
