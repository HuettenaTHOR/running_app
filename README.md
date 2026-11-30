# Laufplan

KI-gestützter, gemeinsamer Trainingsplaner für zwei Läufer mit Strava- und Google-Kalender-Anbindung. Läuft auf einem Raspberry Pi und ist nur über Tailscale erreichbar.

Spezifikation und Umsetzungsetappen: [SPEC.md](SPEC.md)

## Entwicklung

```bash
# Backend (Port 8080)
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8080

# Frontend (Vite-Devserver, leitet /api an :8080 weiter)
cd frontend
npm install
npm run dev
```

Tests und Checks:

```bash
cd backend && uv run pytest
cd frontend && npm run check
```

## Deployment auf den Pi

```bash
./deploy.sh                    # Standard: fred@192.168.178.146
```

Das Skript kopiert den Code nach `~/running_app`, baut das Image auf dem Pi und startet es mit `docker compose`. Die Datenbank liegt in `~/running_app/data/`.

Einmalig auf dem Pi:

```bash
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8080
cp ~/running_app/.env.example ~/running_app/.env   # Secrets eintragen
```

Danach ist die App unter `https://raspberrypi-fred.taile1c444.ts.net:8443` erreichbar.
