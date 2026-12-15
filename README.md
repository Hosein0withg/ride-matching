# Ride-Matching & Routing Service

A routing and ride-sharing service built with **Python 3.12**, **FastAPI**, and **SQLite**.

## Project Structure

- `app/` — Core application source code:
  - `models.py`: Map data models (`Node`, `Edge`, `MapData`)
  - `validator.py`: JSON map validation
  - `database.py`: SQLite persistence for map and traffic updates
  - `routing.py`: Dijkstra's routing algorithm optimizing for `distance` or `time`
  - `ride_sharing.py`: Shared-ride evaluation and scoring (0–10 scale)
  - `queue_service.py`: Request queue management, controllable clock, and expiration
  - `api.py`: FastAPI HTTP endpoints
- `scripts/import_map.py` — CLI script to import a map JSON file into SQLite
- `data/map1.json` — Sample map data
- `tests/` — Unit, integration, and acceptance tests (`pytest`)

---

## Prerequisites & Installation

Create and activate a virtual environment and install dependencies.

---

## 1. Import the Sample Map

```bash
python -m scripts.import_map data/map1.json
```

---

## 2. Run the Service Locally

```bash
uvicorn app.api:create_app --factory --reload --port 8001
```

Once running, the interactive Swagger UI is available at:

```text
http://127.0.0.1:8001/docs
```

---

## 3. Run Tests

```bash
python -m pytest
```

---

## 4. Scoring & Queue Policy

- **Shared-Ride Score (0–10):** Sum of two 5-point components:
  - `saving_points`: Scaled from the relative time saved compared to solo trips.
  - `penalty_points`: Complement of the combined passenger detour percentages.
- **Instant Matching:** If an incoming request achieves a score $\ge 8.75$ with a waiting request, both are matched immediately and assigned the same `shared_ride_id`.
- **Expiration:** When a waiting request reaches `max_wait_sec`, it is matched with the highest-scoring eligible waiting partner if one exists; otherwise, its status transitions to `expired`.

---

## 5. API Usage Examples

### Calculate Route (`POST /routes`)

`optimize` can be `"distance"` (shortest path) or `"time"` (fastest path).

```bash
curl -X POST http://127.0.0.1:8001/routes \
  -H "Content-Type: application/json" \
  -d '{
    "origin": { "x": 8, "y": 3 },
    "destination": { "x": 297, "y": 4 },
    "optimize": "time"
  }'
```

### Update Edge Traffic (`PATCH /traffic`)

`traffic_factor` must be a number $\ge 1$.

```bash
curl -X PATCH http://127.0.0.1:8001/traffic \
  -H "Content-Type: application/json" \
  -d '{
    "from_node": "B",
    "to_node": "C",
    "traffic_factor": 3.0
  }'
```

### Submit Ride Request (`POST /rides`)

```bash
curl -X POST http://127.0.0.1:8001/rides \
  -H "Content-Type: application/json" \
  -d '{
    "rider_id": "maryam",
    "origin": { "x": 0, "y": 0 },
    "destination": { "x": 300, "y": 0 },
    "max_wait_sec": 60,
    "max_detour_pct": 25
  }'
```

### Get Ride Status (`GET /rides/{ride_id}`)

```bash
curl -X GET http://127.0.0.1:8001/rides/<RIDE_ID>
```

### Advance System Clock (`POST /clock/advance`)

```bash
curl -X POST http://127.0.0.1:8001/clock/advance \
  -H "Content-Type: application/json" \
  -d '{
    "seconds": 60
  }'
```