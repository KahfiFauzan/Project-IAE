# Project IAE — TicketMaster REST API + GraphQL

Enterprise Application Integration academic project: Python microservices with a GraphQL gateway.

## Ready-to-test demo: Route Service → REST API → GraphQL

The Route Service stores origin, destination, duration and distance in SQLite. The gateway uses HTTP requests to read/write those records; it does not generate fake GraphQL results.

```text
Chrome / PowerShell
    | GraphQL query or mutation
    v
localhost:5000/graphql (GraphQL Gateway)
    | REST GET / POST
    v
python-routeservice:5005/api/routes
    |
    v
SQLite (persistent Docker volume)
```

### 1. Pull in GitHub Desktop

Open KahfiFauzan/Project-IAE in GitHub Desktop; click Fetch origin, then Pull origin. Select Repository > Open in Terminal (PowerShell) in the project folder.

### 2. Start the two services

Install and open Docker Desktop with Linux containers, then run:

```powershell
docker compose up --build -d
docker compose ps
```

Only Route Service and GraphQL Gateway start by default; unfinished services use the optional legacy profile. Existing SQLite data are retained on restart.

### 3. Test the REST API

Open http://localhost:5005/api/routes in Chrome. First launch inserts two example routes if the database is empty.

Example POST from Windows PowerShell:

```powershell
$json = @{ origin = 'Bandung'; destination = 'Semarang'; duration = '6 Jam'; distance = '365 KM' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://localhost:5005/api/routes' -ContentType 'application/json' -Body $json
```

A valid request returns HTTP 201 with the newly saved route JSON. Invalid or blank fields return HTTP 400.

### 4. Test GraphQL query

Open http://localhost:5000/graphql and click Run GraphQL. The built-in browser tester does not need a GitHub token or external CDN.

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

Or get one route:

```graphql
query { route(id: "1") { id origin destination duration distance } }
```

### 5. Test GraphQL mutation (creates data through REST)

```graphql
mutation {
  createRoute(input: {
    origin: "Jakarta"
    destination: "Surabaya"
    duration: "9 Jam"
    distance: "780 KM"
  }) {
    id
    origin
    destination
    duration
    distance
  }
}
```

Run the allRoutes query again. The new row must appear; you can also refresh the REST endpoint to verify that data was actually stored in the Route Service database.

GraphQL POST using PowerShell:

```powershell
$body = @{ query = 'query { allRoutes { id origin destination duration distance } }' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://localhost:5000/graphql' -ContentType 'application/json' -Body $body
```

### 6. Run automated gateway tests

```powershell
docker compose exec python-graphql_gateway python -m unittest discover -s tests -v
```

Tests use a mocked REST server response to verify the GraphQL query/mutation contract. The browser demo above is needed to validate the real two-container integration.

### 7. Optional original TicketMaster dashboard

The original index.html used allUsers, which did not exist in the gateway. It now queries allRoutes instead. For local browser use:

```powershell
python -m http.server 8080
```

Then open http://localhost:8080/. Only route service starts by default, so the booking/ticket/vehicle summaries may show an unavailable upstream error until those legacy services have been separately repaired.

### Troubleshooting

- If docker is not recognized: install Docker Desktop, open it, and use Linux containers.
- If ports 5000 or 5005 are in use, stop the conflicting program or change the host-side port number in compose.yaml.
- Check service logs with: docker compose logs -f python-graphql_gateway python-routeservice
- Stop without deleting data: docker compose down
- Avoid docker compose down -v unless you intentionally want to remove stored routes.

### Limitations and security

- For development/demo on localhost only. The REST POST endpoint is not authenticated; do not publish it to the internet.
- Route distances are sample free-text values, not real geospatial calculations.
- Legacy microservices have not been verified in this change. Some contain insecure practices (including plaintext password storage in User Service) and are not production-ready.
- Older repository history includes checked-in environments, logs and SQLite files; do not add real personal information or credentials.
- These code changes and automated tests were prepared in GitHub, but a full Docker-based runtime verification must be performed on a machine with Docker installed.
