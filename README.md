# ColdChain Monitor

A local-first prototype for monitoring temperature and humidity in a small cold room. It combines an MQTT sensor feed, a lightweight API and SQLite store, and a live dashboard with configurable thresholds and an alert history.

> **Prototype only.** The default readings are synthetic and include a demonstration temperature excursion. This project is not food-safety certified, has not been validated for operational use, and must not be used to control equipment or guarantee real cold-chain safety. Use properly calibrated, independently validated equipment and procedures for real monitoring.

## Quick start

Requirements: Docker Desktop (or Docker Engine) and Docker Compose.

```sh
docker compose up --build
```

Open [http://localhost:8080](http://localhost:8080). The simulator seeds a short synthetic history on startup and publishes a new reading every five seconds. A brief temperature excursion is included to demonstrate the alert lifecycle; the default temperature range is 2–8 °C and the humidity range is 30–80%.

Stop the demo with `Ctrl+C`. To remove the local database and start fresh:

```sh
docker compose down -v
```

The dashboard is bound to `127.0.0.1`; the API and MQTT broker are not published to the host. Docker services communicate on the Compose network. No accounts or external services are required.

## Components

- **MQTT:** Eclipse Mosquitto receives readings on `coldchain/+/readings`.
- **API and storage:** Python, FastAPI, and SQLite. An excursion opens one alert; the next in-range reading resolves it. Thresholds persist in the local database.
- **Simulator:** Publishes clearly marked synthetic temperature and humidity values, including historical data and a recurring demo excursion.
- **Dashboard:** React, with live readings, trend charts, editable thresholds, current status, and recent alert history.

## API

- `GET /api/health` — API and MQTT connection status
- `GET /api/summary` — latest reading and counts
- `GET /api/readings?limit=100` — recent readings (maximum 500)
- `GET /api/alerts?limit=50` — alert events (maximum 200)
- `GET /api/thresholds` — current temperature and humidity limits
- `PUT /api/thresholds` — update all four limits

MQTT message example:

```json
{
  "sensor_id": "demo-cold-room-01",
  "temperature_c": 4.6,
  "humidity_pct": 56.0,
  "measured_at": "2026-01-15T10:00:00+00:00",
  "source": "synthetic"
}
```

## Local development and tests

Run the backend tests with Python 3.11 or newer:

```sh
cd backend
python -m unittest discover -s tests -v
```

Run the frontend outside Docker:

```sh
cd frontend
npm install
npm run dev
```

The Vite development server proxies `/api` to `http://localhost:8000`; start the API and MQTT broker separately if you use this workflow.

## Résumé en français

ColdChain Monitor est un prototype local de suivi de température et d’humidité pour une petite chambre froide. Le projet comprend un simulateur de capteur MQTT, une API avec stockage SQLite et un tableau de bord avec seuils configurables et historique des alertes. Les données de démonstration sont synthétiques. Ce prototype n’est pas certifié pour la sécurité alimentaire et ne doit pas servir à piloter un équipement ni à garantir la sécurité réelle de la chaîne du froid.
