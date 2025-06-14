import os
import requests
import json
import logging
import datetime
import graphene
from flask import Flask
from flask_graphql import GraphQLView
from flask_cors import CORS

# --- Konfigurasi Logging ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('graphql_gateway.log')
    ]
)
logger = logging.getLogger('GraphQLGateway')

# --- Inisialisasi Aplikasi Flask ---
app = Flask(__name__)
# Mengizinkan Cross-Origin Resource Sharing (CORS) untuk semua domain
CORS(app)
# Secret key untuk sesi, meskipun tidak banyak digunakan di gateway murni API
app.secret_key = os.getenv('FLASK_SECRET_KEY_GRAPHQL', 'super_secret_graphql_key_for_gateway_54321')

# --- URL Layanan Mikro ---
# Menggunakan os.getenv untuk fleksibilitas konfigurasi (Docker, dll.)
SERVICE_URLS = {
    'BOOKING_SERVICE': os.getenv('BOOKING_SERVICE_URL', 'http://localhost:5001'),
    'TICKET_SERVICE': os.getenv('TICKET_SERVICE_URL', 'http://localhost:5003'),
    'DRIVER_SERVICE': os.getenv('DRIVER_SERVICE_URL', 'http://localhost:5004'),
    'VEHICLE_SERVICE': os.getenv('VEHICLE_SERVICE_URL', 'http://localhost:5008'),
    'ROUTE_SERVICE': os.getenv('ROUTE_SERVICE_URL', 'http://localhost:5005'),
}

# --- Fungsi Utilitas untuk Mengambil Data ---
def fetch_data(url: str, service_name: str, timeout: int = 15):
    """
    Fungsi helper untuk mengambil data dari layanan mikro lain dengan error handling.
    Timeout ditingkatkan untuk memberi waktu jika service tujuan juga melakukan fetch.
    """
    try:
        logger.info(f"Gateway: Mengambil data {service_name} dari {url}...")
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()  # Error untuk status 4xx/5xx
        data = response.json()
        logger.info(f"Gateway: Berhasil mengambil data {service_name}.")
        return data
    except requests.exceptions.Timeout:
        logger.error(f"Gateway: Timeout saat mengambil {service_name} dari {url}")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"Gateway: Gagal mengambil {service_name} dari {url}: {e}")
        return None
    except json.JSONDecodeError:
        logger.error(f"Gateway: Gagal mem-parsing JSON dari {service_name} di {url}. Respons: {response.text}")
        return None

# --- Definisi Custom Scalar untuk JSON ---
# Graphene tidak memiliki tipe JSON bawaan, jadi kita gunakan JSONString.
JSON = graphene.JSONString

# --- Definisi Tipe GraphQL (Sesuai skema Anda) ---

class Driver(graphene.ObjectType):
    """Mewakili data seorang Driver."""
    id = graphene.ID()
    name = graphene.String()
    age = graphene.Int()
    active = graphene.Boolean()

class Vehicle(graphene.ObjectType):
    """Mewakili data sebuah Kendaraan."""
    id = graphene.ID()
    type = graphene.String()
    plate = graphene.String()
    capacity = graphene.Int()
    seat_layout_definition = JSON

    def resolve_seat_layout_definition(self, info):
        # Resolver ini akan memanggil endpoint layout kursi dari VehicleService
        # Ini memastikan data layout selalu up-to-date.
        url = f"{SERVICE_URLS['VEHICLE_SERVICE']}/api/vehicles/{self.id}/seat_layout"
        return fetch_data(url, f"seat layout untuk vehicle {self.id}")

class Route(graphene.ObjectType):
    """Mewakili data sebuah Rute perjalanan."""
    id = graphene.ID()
    origin = graphene.String()
    destination = graphene.String()
    duration = graphene.String()
    distance = graphene.String()

class Ticket(graphene.ObjectType):
    """Mewakili data sebuah Tiket."""
    id = graphene.ID()
    route_id = graphene.Int()
    vehicle_id = graphene.Int()
    driver_id = graphene.Int()
    price = graphene.Float()
    departure_time = graphene.String()
    departure_time_formatted = graphene.String()

    # Field yang sudah ada di respons TicketService (flattened)
    vehicle_capacity = graphene.Int()
    route_origin = graphene.String()
    route_destination = graphene.String()
    route_duration = graphene.String()
    route_distance = graphene.String()
    available_seats = graphene.Int()
    booked_seats_info_error = graphene.Boolean()
    
    # Field bersarang (nested) yang memerlukan resolver
    route = graphene.Field(Route)
    vehicle = graphene.Field(Vehicle)
    driver = graphene.Field(Driver)

    def resolve_departure_time_formatted(self, info, format_str='%d %B %Y, %H:%M'):
        """Resolver untuk memformat tanggal keberangkatan."""
        if self.departure_time:
            try:
                dt_obj = datetime.datetime.fromisoformat(self.departure_time)
                return dt_obj.strftime(format_str)
            except (ValueError, TypeError):
                return "Format Waktu Invalid"
        return "Tidak Tersedia"

    def resolve_route(self, info):
        """Resolver untuk mendapatkan detail Rute berdasarkan route_id."""
        url = f"{SERVICE_URLS['ROUTE_SERVICE']}/api/routes/{self.route_id}"
        data = fetch_data(url, f"route details for ticket {self.id}")
        return Route(**data) if data else None

    def resolve_vehicle(self, info):
        """Resolver untuk mendapatkan detail Kendaraan berdasarkan vehicle_id."""
        url = f"{SERVICE_URLS['VEHICLE_SERVICE']}/api/vehicles/{self.vehicle_id}"
        data = fetch_data(url, f"vehicle details for ticket {self.id}")
        return Vehicle(**data) if data else None

    def resolve_driver(self, info):
        """Resolver untuk mendapatkan detail Driver berdasarkan driver_id."""
        if self.driver_id:
            url = f"{SERVICE_URLS['DRIVER_SERVICE']}/api/drivers/{self.driver_id}"
            data = fetch_data(url, f"driver details for ticket {self.id}")
            return Driver(**data) if data else None
        return None

class Booking(graphene.ObjectType):
    """Mewakili data sebuah Booking."""
    id = graphene.ID()
    customer_name = graphene.String()
    ticket_id = graphene.Int()
    booked_seat_ids = graphene.List(graphene.String)
    num_seats = graphene.Int()
    total_price = graphene.Float()
    payment_status = graphene.String()
    payment_code = graphene.String()
    booking_code = graphene.String()
    created_at = graphene.String()
    created_at_formatted = graphene.String()

    # Field bersarang (nested) yang memerlukan resolver
    ticket = graphene.Field(Ticket)

    def resolve_num_seats(self, info):
        """Resolver untuk menghitung jumlah kursi yang dipesan."""
        return len(self.booked_seat_ids) if isinstance(self.booked_seat_ids, list) else 0

    def resolve_created_at_formatted(self, info, format_str='%d %B %Y, %H:%M'):
        """Resolver untuk memformat tanggal pembuatan booking."""
        if self.created_at:
            try:
                dt_obj = datetime.datetime.fromisoformat(self.created_at)
                return dt_obj.strftime(format_str)
            except (ValueError, TypeError):
                return "Format Waktu Invalid"
        return "Tidak Tersedia"

    def resolve_ticket(self, info):
        """Resolver untuk mendapatkan detail Tiket berdasarkan ticket_id."""
        url = f"{SERVICE_URLS['TICKET_SERVICE']}/tickets/{self.ticket_id}"
        data = fetch_data(url, f"ticket details for booking {self.id}")
        return Ticket(**data) if data else None

class Query(graphene.ObjectType):
    """Root Query untuk semua entitas."""
    
    # --- Booking Queries ---
    all_bookings = graphene.List(Booking, description="Mengambil semua data booking.")
    booking = graphene.Field(Booking, id=graphene.ID(required=True), description="Mengambil data booking tunggal berdasarkan ID.")

    def resolve_all_bookings(self, info):
        url = f"{SERVICE_URLS['BOOKING_SERVICE']}/api/bookings"
        data = fetch_data(url, "all bookings")
        return [Booking(**item) for item in data] if data else []

    def resolve_booking(self, info, id):
        url = f"{SERVICE_URLS['BOOKING_SERVICE']}/api/bookings/{id}"
        data = fetch_data(url, f"booking id={id}")
        return Booking(**data) if data else None

    # --- Ticket Queries ---
    all_tickets = graphene.List(Ticket, description="Mengambil semua data tiket yang tersedia.")
    ticket = graphene.Field(Ticket, id=graphene.ID(required=True), description="Mengambil data tiket tunggal berdasarkan ID.")
    
    def resolve_all_tickets(self, info):
        url = f"{SERVICE_URLS['TICKET_SERVICE']}/tickets"
        data = fetch_data(url, "all tickets")
        return [Ticket(**item) for item in data] if data else []

    def resolve_ticket(self, info, id):
        url = f"{SERVICE_URLS['TICKET_SERVICE']}/tickets/{id}"
        data = fetch_data(url, f"ticket id={id}")
        return Ticket(**data) if data else None

    # --- Vehicle Queries ---
    all_vehicles = graphene.List(Vehicle, description="Mengambil semua data kendaraan.")
    vehicle = graphene.Field(Vehicle, id=graphene.ID(required=True), description="Mengambil data kendaraan tunggal berdasarkan ID.")

    def resolve_all_vehicles(self, info):
        url = f"{SERVICE_URLS['VEHICLE_SERVICE']}/api/vehicles"
        data = fetch_data(url, "all vehicles")
        return [Vehicle(**item) for item in data] if data else []

    def resolve_vehicle(self, info, id):
        url = f"{SERVICE_URLS['VEHICLE_SERVICE']}/api/vehicles/{id}"
        data = fetch_data(url, f"vehicle id={id}")
        return Vehicle(**data) if data else None

    # --- Driver Queries ---
    all_drivers = graphene.List(Driver, description="Mengambil semua data driver.")
    driver = graphene.Field(Driver, id=graphene.ID(required=True), description="Mengambil data driver tunggal berdasarkan ID.")

    def resolve_all_drivers(self, info):
        url = f"{SERVICE_URLS['DRIVER_SERVICE']}/api/drivers"
        data = fetch_data(url, "all drivers")
        return [Driver(**item) for item in data] if data else []

    def resolve_driver(self, info, id):
        url = f"{SERVICE_URLS['DRIVER_SERVICE']}/api/drivers/{id}"
        data = fetch_data(url, f"driver id={id}")
        return Driver(**data) if data else None

    # --- Route Queries ---
    all_routes = graphene.List(Route, description="Mengambil semua data rute.")
    route = graphene.Field(Route, id=graphene.ID(required=True), description="Mengambil data rute tunggal berdasarkan ID.")

    def resolve_all_routes(self, info):
        url = f"{SERVICE_URLS['ROUTE_SERVICE']}/api/routes"
        data = fetch_data(url, "all routes")
        return [Route(**item) for item in data] if data else []

    def resolve_route(self, info, id):
        url = f"{SERVICE_URLS['ROUTE_SERVICE']}/api/routes/{id}"
        data = fetch_data(url, f"route id={id}")
        return Route(**data) if data else None

# --- Skema GraphQL ---
schema = graphene.Schema(query=Query)

# --- Endpoint Flask ---
# Menambahkan endpoint '/graphql'. 
# graphiql=True akan menyediakan IDE di browser untuk testing.
app.add_url_rule(
    '/graphql',
    view_func=GraphQLView.as_view(
        'graphql',
        schema=schema,
        graphiql=True 
    )
)

@app.route('/')
def index():
    """Halaman utama yang memberikan link ke antarmuka GraphiQL."""
    return """
    <h1>GraphQL Gateway</h1>
    <p>Selamat datang di API Gateway. Silakan gunakan antarmuka GraphiQL untuk menjalankan query.</p>
    <p><a href="/graphql">Buka GraphiQL</a></p>
    """

if __name__ == '__main__':
    # Menjalankan server Flask di port 5000
    app.run(port=5000, debug=True)