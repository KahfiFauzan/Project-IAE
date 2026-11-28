# Project IAE — TicketMaster REST API + GraphQL

**Enterprise Application Integration (EAI)** · Academic Python microservices project · 2025, tested locally on 28 November 2026.

This repository contains a multi-service ticketing / booking application. The **verified working example** is the integration between a **Route Service REST API** (Flask + SQLite) and a **GraphQL Gateway** (Flask + graphql-core). The wider legacy booking, ticket, payment, driver, vehicle and user services are still prototype / integration work and have not all been validated.

## End-to-end proof: Route Service ↔ GraphQL

```text
Browser GraphQL Tester (GET /graphql)          REST API consumer (GET/POST)
                 |                                    |
                 v                                    |
       GraphQL Gateway :5050 (local)                  |
          Query / Mutation                            |
                 | HTTP GET/POST                      |
                 v                                    v
       Route Service REST API :5005  <---------------+
                   |
                   v
             SQLite routes.db
```

### Features confirmed by the user's local test

- `GET http://127.0.0.1:5005/api/routes` returned four existing routes (Bekasi–Bogor, Jakarta–Bandung, Yogyakarta–Semarang, Bogor–Bekasi).
- GraphQL `allRoutes` returned those same four route records.
- GraphQL `createRoute` mutation created **Bandung → Surabaya**, duration **10 Jam**, distance **700 KM**, with ID **5**.
- GraphQL `route(id: "5")` returned the newly created record with the same values.
- This demonstrates **GraphQL mutation → Route REST POST → SQLite → Route REST GET → GraphQL query** on the user's local Windows machine **without Docker**.

These findings are based on results manually shared from the user's local run on 28 November 2026. They are **not** evidence of production deployment, a public live API, or automated coverage of all other services. Distances are example strings, not computed real-world distances.

## Quick start on Windows — NO DOCKER REQUIRED

**Requirements:** Python 3.11, Git / GitHub Desktop, PowerShell.

Pull the latest repository in GitHub Desktop (**Fetch origin → Pull origin**) and open the repository folder in PowerShell.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r routeservice\requirements.txt -r graphql_gateway\requirements.txt
```

### Terminal 1 — REST API

```powershell
.\.venv\Scripts\python.exe routeservice\route_service.py
```

Open http://127.0.0.1:5005/api/routes to inspect JSON records. On a new empty DB, example routes may be seeded automatically. Existing DB records are retained on restart.

### Terminal 2 — GraphQL Gateway

Open a **second terminal** in the same root folder and keep Terminal 1 running.

```powershell
.\.venv\Scripts\python.exe -c "from graphql_gateway.app import app; app.run(host='127.0.0.1', port=5050, debug=False, use_reloader=False)"
```

Open **http://127.0.0.1:5050/graphql** and click **Run GraphQL**. Port `5050` is used in this Windows setup because port `5000` returned HTTP 403 on the user's machine; either port is valid when it is free. Use `http://`, not `https://`.

### 1) Read routes using GraphQL Query

```graphql
query {
  allRoutes {
    id
    origin
    destination
    duration
    distance
  }
}
```

### 2) Create a route using GraphQL Mutation

```graphql
mutation {
  createRoute(input: {
    origin: "Bandung"
    destination: "Surabaya"
    duration: "10 Jam"
    distance: "700 KM"
  }) {
    id
    origin
    destination
    duration
    distance
  }
}
```

Response observed during the local test:

```json
{
  "data": {
    "createRoute": {
      "id": "5",
      "origin": "Bandung",
      "destination": "Surabaya",
      "duration": "10 Jam",
      "distance": "700 KM"
    }
  }
}
```

**Warning:** Re-running this mutation creates another row; the ID will then be different.

### 3) Read the newly created route by ID

```graphql
query {
  route(id: "5") {
    id
    origin
    destination
    duration
    distance
  }
}
```

Local response confirmed:

```json
{
  "data": {
    "route": {
      "id": "5",
      "origin": "Bandung",
      "destination": "Surabaya",
      "duration": "10 Jam",
      "distance": "700 KM"
    }
  }
}
```

### 4) Test REST POST directly (optional)

```powershell
$payload = @{origin='Jakarta'; destination='Cirebon'; duration='3 Jam'; distance='215 KM'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:5005/api/routes' -ContentType 'application/json' -Body $payload
```

## Optional Docker workflow

Docker is **not required** for the working example above. If Docker Desktop is installed, the same demo can be started with:

```powershell
docker compose up --build -d
docker compose ps
```

- Docker GraphQL tester: http://127.0.0.1:5000/graphql
- Docker REST API: http://127.0.0.1:5005/api/routes
- The optional older services are behind the `legacy` profile.
- Gateway automated tests: `docker compose exec python-graphql_gateway python -m unittest discover -s tests -v`.
- Stop with `docker compose down` (retains named volumes). **Do not** use `docker compose down -v` unless you intend to erase the demo database.

Tests are included for GraphQL → REST contracts, but the successful local manual result above does not mean all Docker configurations or legacy services were tested.

## Repository structure

| Path | Purpose |
| --- | --- |
| `routeservice/route_service.py` | Flask REST endpoints (`GET /api/routes`, `GET /api/routes/<id>`, `POST /api/routes`) and SQLite models |
| `graphql_gateway/app.py` | GraphQL HTTP endpoint, custom query page, REST-backed resolvers |
| `graphql_gateway/schema.graphql` | Schema: `allRoutes`, `route`, `createRoute` and legacy types |
| `graphql_gateway/tests/test_graphql.py` | Mocked gateway contract tests |
| `index.html` | Academic TicketMaster dashboard |
| `compose.yaml` | Optional Docker Compose orchestration |

## Security and limitations

- This is a **local academic demo**, not a production payment, ticketing or public API service.
- REST write routes are not authenticated; do not expose them to the open Internet.
- Legacy User Service contains insecure plaintext password handling; do not deploy it unchanged.
- Original repo history includes development files, database files, and logs. Review them before sharing sensitive information.
- Port `5050` is the confirmed local GraphQL port; `5000` remains the default Docker port.

### Portfolio

[Visit the Project IAE case study](https://kahfifauzan.github.io/#iae-project) · [See all portfolio projects](https://kahfifauzan.github.io/#work)

**Portfolio demos are browser-only simulations.** They show the verified integration flow using representative sample data but do not connect to your local `127.0.0.1` server or write to the real SQLite database.
