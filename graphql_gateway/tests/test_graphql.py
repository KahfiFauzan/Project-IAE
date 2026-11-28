"""Mocked GraphQL-to-REST gateway tests (real route writes are smoke-tested separately)."""
import unittest
from unittest.mock import patch, Mock
from app import app

class GatewayApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_query_tester(self):
        result = self.client.get("/graphql")
        self.assertEqual(result.status_code, 200)
        self.assertIn(b"Run GraphQL", result.data)

    def test_read_all_routes_through_rest(self):
        with patch("app.requests.request") as mocked:
            mocked.return_value = Mock(status_code=200, json=lambda: [{"id": 1, "origin": "Jakarta", "destination": "Bandung", "duration": "3 Jam", "distance": "150 KM"}])
            result = self.client.post("/graphql", json={"query": "{ allRoutes { id origin destination } }"})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json["data"]["allRoutes"][0]["origin"], "Jakarta")
            self.assertEqual(mocked.call_args.args[0], "GET")
            self.assertTrue(mocked.call_args.args[1].endswith("/api/routes"))

    def test_create_route_calls_rest_post(self):
        route = {"id": 5, "origin": "Bandung", "destination": "Semarang", "duration": "6 Jam", "distance": "365 KM"}
        with patch("app.requests.request") as mocked:
            mocked.return_value = Mock(status_code=201, json=lambda: route)
            q = 'mutation { createRoute(input: {origin: "Bandung", destination: "Semarang", duration: "6 Jam", distance: "365 KM"}) { id origin destination } }'
            result = self.client.post("/graphql", json={"query": q})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json["data"]["createRoute"]["id"], "5")
            self.assertEqual(mocked.call_args.args[0], "POST")
            self.assertEqual(mocked.call_args.kwargs["json"]["origin"], "Bandung")

    def test_unknown_field_is_validation_error(self):
        result = self.client.post("/graphql", json={"query": "{ allUsers { id } }"})
        self.assertEqual(result.status_code, 400)
        self.assertIn("errors", result.json)

    def test_health(self):
        result = self.client.get("/health")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["status"], "ok")

if __name__ == "__main__":
    unittest.main()
