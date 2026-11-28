"""TicketMaster GraphQL gateway (graphql-core v3 + Flask).

GraphQL endpoint: POST /graphql
Browser query tester: GET /graphql
All route data is fetched from Route Service REST API.
"""
import datetime
import logging
import os
import re

import requests
from flask import Flask, jsonify, request, Response
from flask_cors import CORS
from graphql import (
    build_schema, graphql_sync, GraphQLError
)
from graphql.utilities import value_from_ast_untyped

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

app = Flask(__name__)
# This is a local development gateway; allow the local dashboard to query it.
CORS(app, resources={r"/graphql": {"origins": [
    "http://localhost:5000", "http://127.0.0.1:5000",
    "http://localhost:5500", "http://127.0.0.1:5500",
    "http://localhost:8080", "http://127.0.0.1:8080"
]}})

SERVICE_URLS = {
    "BOOKING_SERVICE": os.getenv("BOOKING_SERVICE_URL", "http://127.0.0.1:5001").rstrip("/"),
    "TICKET_SERVICE": os.getenv("TICKET_SERVICE_URL", "http://127.0.0.1:5003").rstrip("/"),
    "DRIVER_SERVICE": os.getenv("DRIVER_SERVICE_URL", "http://127.0.0.1:5004").rstrip("/"),
    "VEHICLE_SERVICE": os.getenv("VEHICLE_SERVICE_URL", "http://127.0.0.1:5008").rstrip("/"),
    "ROUTE_SERVICE": os.getenv("ROUTE_SERVICE_URL", "http://127.0.0.1:5005").rstrip("/"),
}

SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "schema.graphql")
with open(SCHEMA_FILE, encoding="utf-8") as schema_file:
    schema = build_schema(schema_file.read())

# The schema retains a JSON scalar for seat-layout definitions.
schema.type_map["JSON"].serialize = lambda value: value
schema.type_map["JSON"].parse_value = lambda value: value
schema.type_map["JSON"].parse_literal = lambda node, variables=None: value_from_ast_untyped(node, variables)


def service_request(service, path, method="GET", payload=None):
    url = SERVICE_URLS[service] + path
    try:
        result = requests.request(method, url, json=payload, timeout=8)
    except requests.RequestException as error:
        logger.warning("Upstream %s unavailable: %s", service, error)
        raise GraphQLError(f"{service} is unavailable") from error

    if result.status_code == 404 and method == "GET":
        return None
    if result.status_code >= 400:
        detail = "Request rejected by upstream service"
        try:
            response_json = result.json()
            detail = response_json.get("error", detail)
        except (ValueError, AttributeError):
            pass
        raise GraphQLError(f"{service}: {detail} (HTTP {result.status_code})")
    try:
        return result.json()
    except ValueError as error:
        raise GraphQLError(f"{service} returned invalid JSON") from error


QUERY_ROUTES = {
    "allBookings": ("BOOKING_SERVICE", "/api/bookings"),
    "allTickets": ("TICKET_SERVICE", "/tickets"),
    "allDrivers": ("DRIVER_SERVICE", "/api/drivers"),
    "allVehicles": ("VEHICLE_SERVICE", "/api/vehicles"),
    "allRoutes": ("ROUTE_SERVICE", "/api/routes"),
}
SINGLE_ROUTES = {
    "booking": ("BOOKING_SERVICE", "/api/bookings"),
    "ticket": ("TICKET_SERVICE", "/tickets"),
    "driver": ("DRIVER_SERVICE", "/api/drivers"),
    "vehicle": ("VEHICLE_SERVICE", "/api/vehicles"),
    "route": ("ROUTE_SERVICE", "/api/routes"),
}
NESTED_ROUTES = {
    ("Booking", "ticket"): ("TICKET_SERVICE", "/tickets", "ticket_id"),
    ("Ticket", "route"): ("ROUTE_SERVICE", "/api/routes", "route_id"),
    ("Ticket", "vehicle"): ("VEHICLE_SERVICE", "/api/vehicles", "vehicle_id"),
    ("Ticket", "driver"): ("DRIVER_SERVICE", "/api/drivers", "driver_id"),
}


def camel_to_snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def resolve_field(source, info, **kwargs):
    field = info.field_name
    parent = info.parent_type.name
    if parent == "Query":
        if field in QUERY_ROUTES:
            service, path = QUERY_ROUTES[field]
            data = service_request(service, path)
            if data is None:
                raise GraphQLError(f"{service} did not return data")
            if not isinstance(data, list):
                raise GraphQLError(f"{service} response must be a list")
            return data
        if field in SINGLE_ROUTES:
            service, path = SINGLE_ROUTES[field]
            item_id = str(kwargs["id"])
            if not item_id.isdecimal():
                raise GraphQLError("id must be a positive integer")
            return service_request(service, path + "/" + item_id)

    if parent == "Mutation" and field == "createRoute":
        route_fields = ("origin", "destination", "duration", "distance")
        route_input = {key: kwargs["input"].get(key) for key in route_fields}
        return service_request("ROUTE_SERVICE", "/api/routes", "POST", route_input)

    if not isinstance(source, dict):
        return None
    if (parent, field) in NESTED_ROUTES:
        service, path, fk = NESTED_ROUTES[(parent, field)]
        linked_id = source.get(fk)
        if not linked_id:
            return None
        return service_request(service, path + "/" + str(linked_id))
    if parent == "Vehicle" and field == "seatLayoutDefinition":
        linked_id = source.get("id")
        if linked_id:
            return service_request("VEHICLE_SERVICE", f"/api/vehicles/{linked_id}/seat_layout")
    if parent == "Booking" and field == "numSeats":
        return len(source.get("booked_seat_ids") or [])
    if field in ("departureTimeFormatted", "createdAtFormatted"):
        raw = source.get("departure_time" if field.startswith("departure") else "created_at")
        if raw:
            try:
                return datetime.datetime.fromisoformat(raw).strftime("%d %B %Y, %H:%M")
            except (TypeError, ValueError):
                return None
        return None
    if field in source:
        return source[field]
    return source.get(camel_to_snake(field))


@app.route("/graphql", methods=["GET", "POST"])
def graphql_endpoint():
    if request.method == "GET":
        # Minimal built-in query tester: no CDN dependencies or external API token.
        return Response(GRAPHQL_TESTER_HTML, mimetype="text/html")
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("query"), str):
        return jsonify({"errors": [{"message": "Send JSON with a GraphQL query string"}]}), 400
    variables = payload.get("variables")
    if variables is not None and not isinstance(variables, dict):
        return jsonify({"errors": [{"message": "variables must be an object"}]}), 400
    result = graphql_sync(
        schema, payload["query"], field_resolver=resolve_field,
        variable_values=variables,
        operation_name=payload.get("operationName"),
    )
    response = {"data": result.data}
    if result.errors:
        response["errors"] = [e.formatted for e in result.errors]
    # GraphQL execution errors are represented in the response body;
    # malformed documents use HTTP 400.
    code = 400 if result.errors and result.data is None else 200
    return jsonify(response), code


@app.get("/health")
def health():
    return jsonify({"service": "graphql_gateway", "status": "ok"})


@app.get("/")
def index():
    return ('<h1>Project-IAE GraphQL Gateway</h1>'
            '<p>Test REST at <a href="http://localhost:5005/api/routes">localhost:5005/api/routes</a>.</p>'
            '<p>Run queries and mutations in the <a href="/graphql">GraphQL Tester</a>.</p>')


GRAPHQL_TESTER_HTML = """<!doctype html>
<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Project IAE · GraphQL Tester</title>
<style>
body{font-family:system-ui,Arial,sans-serif;background:#f2f6fc;color:#183052;margin:0;padding:28px}
main{max-width:1060px;margin:auto}h1{margin-bottom:7px}p{color:#53667e}
section{display:grid;grid-template-columns:1fr 1fr;gap:17px}
textarea,pre{box-sizing:border-box;width:100%;min-height:330px;border:1px solid #b8cde8;border-radius:11px;padding:17px;background:#fff;color:#1b304e;font:14px/1.5 Consolas,monospace}
pre{overflow:auto;white-space:pre-wrap}
button{background:#1c5ca8;color:#fff;padding:12px 19px;border:0;border-radius:8px;font-weight:700;cursor:pointer;margin:9px 7px 14px 0}
small{color:#5b738c}@media(max-width:750px){section{grid-template-columns:1fr}}
</style></head><body><main><h1>Project IAE · GraphQL Tester</h1>
<p>Service API → GraphQL Gateway → Query / Mutation. All data stays in your local Docker instance.</p>
<button onclick="preset('query')">Query allRoutes</button>
<button onclick="preset('mutation')">Mutation createRoute</button>
<button onclick="run()">▶ Run GraphQL</button>
<section><div><h3>GraphQL</h3><textarea id="query">query {
  allRoutes { id origin destination duration distance }
}</textarea></div>
<div><h3>Response JSON</h3><pre id="output">Klik Run GraphQL untuk menjalankan query.</pre></div></section>
<p><small>Endpoint: POST /graphql · REST example: localhost:5005/api/routes</small></p></main>
<script>
function preset(kind){
 document.getElementById('query').value=kind==='query'
 ? 'query {\\n  allRoutes { id origin destination duration distance }\\n}'
 : 'mutation {\\n  createRoute(input: {origin: "Jakarta", destination: "Surabaya", duration: "9 Jam", distance: "780 KM"}) {\\n    id origin destination duration distance\\n  }\\n}';
}
async function run(){
 const box=document.getElementById('output');
 box.textContent='Sending request...';
 try{
  const response=await fetch('/graphql',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({query:document.getElementById('query').value})});
  const data=await response.json();
  box.textContent=JSON.stringify(data,null,2);
 }catch(error){box.textContent=String(error);}
}
</script></body></html>"""


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
