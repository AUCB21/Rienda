# Rienda web UI

Vite + React + TypeScript frontend for `backend/main.py`. How it looks is in `../DESIGN.md`.

- `npm install`
- `npm run dev` - hot reload; needs `python backend/main.py` running (set `AGENT_URL` if it isn't on http://127.0.0.1:8000)
- `npm run build` - outputs `dist/`, which `backend/main.py` serves at `/`
