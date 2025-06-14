import os
import datetime
import random
import string
import requests
import json
import logging
import time 
from flask_caching import Cache
from flask import Flask, render_template, request, jsonify, redirect, flash, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect # Diperlukan untuk memeriksa tabel


logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),  # Output ke konsol
        logging.FileHandler('booking_service.log') # Output ke file log
    ]
)
logger = logging.getLogger('BookingService')

# --- Flask App Initialization ---
app = Flask(__name__)
# Pastikan secret_key unik dan kuat untuk produksi. Gunakan os.getenv agar bisa diatur dari lingkungan.
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'e4a2b9f1d8c0a7e6b5d4c3f2a1b0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3c2')

# --- Database Configuration ---
base_dir = os.path.abspath(os.path.dirname(__file__))
db_folder = os.path.join(base_dir, 'databases')
os.makedirs(db_folder, exist_ok=True) # Pastikan folder databases ada
db_path = os.path.join(db_folder, 'booking.db')

app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False # Nonaktifkan pelacakan modifikasi SQLAlchemy

db = SQLAlchemy(app)

# --- Caching Configuration ---
cache = Cache(app, config={
    'CACHE_TYPE': 'SimpleCache',
    'CACHE_DEFAULT_TIMEOUT': 300 # Cache untuk 5 menit
})

# --- Service URLs (Centralized Configuration) ---
# Gunakan os.getenv untuk konfigurasi lingkungan, default ke localhost
SERVICE_URLS = {
    'TICKET_SERVICE': os.getenv('TICKET_SERVICE_URL', 'http://localhost:5003'),
    'DRIVER_SERVICE': os.getenv('DRIVER_SERVICE_URL', 'http://localhost:5004'),
    'VEHICLE_SERVICE': os.getenv('VEHICLE_SERVICE_URL', 'http://localhost:5008'),
    'BOOKING_SERVICE_API': os.getenv('BOOKING_SERVICE_API_URL', 'http://localhost:5001'), # Ini adalah API dari service ini sendiri
    'PAYMENT_SERVICE': os.getenv('PAYMENT_SERVICE_URL', 'http://localhost:5002'),
    'ROUTE_SERVICE': os.getenv('ROUTE_SERVICE_URL', 'http://localhost:5005')
}

# --- Models ---
class Booking(db.Model):
    __tablename__ = 'bookings' # Nama tabel eksplisit
    id = db.Column(db.Integer, primary_key=True)
    customer_name = db.Column(db.String(100), nullable=False)
    ticket_id = db.Column(db.Integer, nullable=False)
    booked_seat_ids = db.Column(db.JSON, nullable=False) # Menyimpan list of strings (seat IDs)
    total_price = db.Column(db.Integer, nullable=False)
    payment_status = db.Column(db.String(20), default='unpaid') # 'unpaid', 'paid', 'cancelled'
    payment_code = db.Column(db.String(10), unique=True, nullable=False)
    booking_code = db.Column(db.String(10), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.now)

    @property
    def num_seats(self):
        """Menghitung jumlah kursi yang dipesan."""
        return len(self.booked_seat_ids) if isinstance(self.booked_seat_ids, list) else 0

    def __repr__(self):
        return f'<Booking {self.id} for Ticket {self.ticket_id} by {self.customer_name}>'

    def to_dict(self):
        """Mengubah objek Booking menjadi dictionary untuk serialisasi JSON."""
        return {
            "id": self.id,
            "customer_name": self.customer_name,
            "ticket_id": self.ticket_id,
            "booked_seat_ids": self.booked_seat_ids,
            "num_seats": self.num_seats,
            "total_price": self.total_price,
            "payment_status": self.payment_status,
            "payment_code": self.payment_code,
            "booking_code": self.booking_code,
            "created_at": self.created_at.isoformat() if self.created_at else None
        }

# --- Utility Functions ---
def generate_unique_code(model, field_name: str, length: int = 10):
    """Menghasilkan kode alfanumerik unik untuk model dan field tertentu."""
    while True:
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))
        # Menggunakan getattr untuk mengakses field dinamis
        if not model.query.filter(getattr(model, field_name) == code).first():
            return code

def fetch_data_from_service(url: str, service_name: str, timeout: int = 30): # Timeout lebih panjang
    """
    Mengambil data JSON dari microservice eksternal.
    Menangani berbagai pengecualian permintaan dan mencatat error.
    """
    try:
        logger.info(f"BookingService: Fetching {service_name} from {url}...")
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()  # Akan memunculkan HTTPError untuk respons 4xx/5xx
        data = resp.json()
        logger.info(f"BookingService: Successfully fetched {service_name} from {url}")
        return data
    except requests.exceptions.Timeout:
        logger.error(f"BookingService: Timeout fetching {service_name} from {url}")
        flash(f"Layanan {service_name} tidak merespon (timeout). Coba lagi nanti.", "danger")
    except requests.exceptions.ConnectionError as ce:
        logger.error(f"BookingService: Connection error fetching {service_name} from {url}: {ce}")
        flash(f"Tidak dapat terhubung ke layanan {service_name}. Pastikan layanan berjalan.", "danger")
    except requests.exceptions.HTTPError as http_err:
        logger.error(f"BookingService: HTTP error fetching {service_name} from {url}: {http_err.response.status_code} - {http_err.response.text}")
        flash(f"Gagal memuat {service_name} (HTTP {http_err.response.status_code}). Cek log server.", "warning")
    except json.JSONDecodeError as jde:
        logger.error(f"BookingService: JSON decode error fetching {service_name} from {url}: {jde}")
        flash("Format data dari layanan tidak valid. Cek log server.", "warning")
    except Exception as e_general:
        logger.error(f"BookingService: Unexpected error fetching {service_name} from {url}: {e_general}", exc_info=True)
        flash("Kesalahan tidak terduga saat mengambil data. Cek log server.", "danger")
    return None # Mengembalikan None jika ada error

def get_cache_key(ticket_id: int):
    """Menghasilkan kunci cache unik untuk detail tiket, diperbarui setiap menit."""
    return f"ticket_{ticket_id}_{int(time.time() / 60)}"

def fetch_ticket_details(ticket_id: int):
    """
    Mengambil informasi tiket secara detail dari Ticket Service dengan caching.
    Termasuk validasi dasar untuk field yang diperlukan dalam respons.
    """
    cache_key = get_cache_key(ticket_id)
    cached_data = cache.get(cache_key)
    if cached_data:
        logger.debug(f"Using cached ticket data for ticket_id: {ticket_id}")
        return cached_data

    url = f"{SERVICE_URLS['TICKET_SERVICE']}/tickets/{ticket_id}"
    logger.debug(f"Fetching ticket details from {url}")

    try:
        response = requests.get(url, timeout=30) # Timeout lebih panjang
        response.raise_for_status()
        ticket_data = response.json()

        # Pastikan field-field utama ada
        required_fields = [
            'id', 'route_id', 'departure_time', 'price',
            'vehicle_id', 'driver_id', 'vehicle_capacity',
            'route_origin', 'route_destination'
        ]
        if not all(field in ticket_data for field in required_fields):
            missing_fields = [field for field in required_fields if field not in ticket_data]
            logger.error(f"Ticket data for {ticket_id} missing required fields: {', '.join(missing_fields)}. Full data: {ticket_data}")
            raise ValueError(f"Ticket data missing required fields: {', '.join(missing_fields)}. Data: {ticket_data}")

        # Pastikan objek 'vehicle' dan 'driver' bersarang selalu ada dan bertipe dict
        # Ini akan mencegah UndefinedError di template bahkan jika service lain mengirim None
        if 'vehicle' not in ticket_data or not isinstance(ticket_data['vehicle'], dict):
            logger.warning(f"Ticket {ticket_id} missing or invalid nested 'vehicle' object in TicketService response. Defaulting. Data: {ticket_data}")
            ticket_data['vehicle'] = {'type': 'N/A', 'plate': 'N/A', 'capacity': 0} # Defaultkan dengan struktur yang diharapkan
        if 'driver' not in ticket_data or not isinstance(ticket_data['driver'], dict):
            logger.warning(f"Ticket {ticket_id} missing or invalid nested 'driver' object in TicketService response. Defaulting. Data: {ticket_data}")
            ticket_data['driver'] = {'name': 'N/A'} # Defaultkan dengan struktur yang diharapkan

        cache.set(cache_key, ticket_data, timeout=300) # Cache selama 5 menit
        logger.debug(f"Cached ticket data for ticket_id: {ticket_id}")
        return ticket_data

    except requests.exceptions.Timeout:
        logger.error(f"Timeout connecting to TicketService for ticket_id: {ticket_id}")
        stale_cached_data = cache.get(cache_key)
        if stale_cached_data:
            logger.warning(f"Using stale cached data for ticket_id: {ticket_id} due to timeout.")
            return stale_cached_data
        flash(f"Layanan Tiket tidak merespon saat mengambil detail tiket {ticket_id} (timeout). Coba lagi nanti.", "danger")
        return None

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching ticket details for ticket_id {ticket_id}: {e}", exc_info=True)
        stale_cached_data = cache.get(cache_key)
        if stale_cached_data:
            logger.warning(f"Using stale cached data for ticket_id: {ticket_id} due to request error.")
            return stale_cached_data
        flash(f"Gagal memuat detail tiket {ticket_id} karena masalah koneksi. Coba lagi nanti.", "danger")
        return None

    except ValueError as e: # Menangkap ValueError spesifik dari pengecekan required_fields
        logger.error(f"Invalid ticket data format for ticket_id {ticket_id}: {e}")
        flash(f"Format data tiket {ticket_id} tidak valid dari layanan tiket. Cek log server.", "danger")
        return None

    except Exception as e:
        logger.error(f"Unexpected error in fetch_ticket_details for ticket_id {ticket_id}: {e}", exc_info=True)
        flash(f"Kesalahan tidak terduga saat mengambil detail tiket {ticket_id}. Cek log server.", "danger")
        return None

# --- Template Filters and Context Processors ---
@app.template_filter('strftime')
def strftime_filter(value, format: str = '%d %B %Y'):
    """Memformat objek datetime atau string ISO menjadi string tanggal yang mudah dibaca."""
    if isinstance(value, str):
        try:
            value = datetime.datetime.fromisoformat(value)
        except ValueError:
            return 'Tidak tersedia'
    if value is None:
        return 'Tidak tersedia'
    return value.strftime(format)

@app.context_processor
def inject_current_year():
    """Menyuntikkan tahun saat ini ke semua template."""
    return {'current_year': datetime.date.today().year}

# --- Routes ---
@app.route('/')
def index():
    """
    Menampilkan halaman utama pemesanan tiket.
    Mengambil data tiket dari TicketService dan data pemesanan lokal.
    """
    service_error_flag = False
    processed_tickets = []
    
    # Ambil data driver dan kendaraan untuk pemetaan nama/detail
    all_drivers = fetch_data_from_service(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers', "all drivers") or []
    driver_names_dict = {d.get('id'): d.get('name', 'N/A') for d in all_drivers if isinstance(d, dict) and d.get('id') is not None}
    
    vehicles_list = fetch_data_from_service(f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles', "vehicle list") or []
    vehicle_dict_display = {v.get('id'): f"{v.get('type', 'N/A')} ({v.get('plate', 'N/A')})" for v in vehicles_list if isinstance(v, dict) and v.get('id') is not None}

    # Fetch tickets dari TicketService
    tickets_list_api_raw = fetch_data_from_service(f'{SERVICE_URLS["TICKET_SERVICE"]}/tickets', "tickets")
    
    if tickets_list_api_raw is None:
        service_error_flag = True
        tickets_list_api_raw = [] # PENTING: Pastikan selalu list, bahkan saat gagal
    elif not isinstance(tickets_list_api_raw, list):
        flash("Format data tiket tidak sesuai dari layanan. Harap hubungi administrator.", "warning")
        service_error_flag = True
        tickets_list_api_raw = []

    # --- LOG UNTUK DEBUGGING: Data mentah dari TicketService ---
    logger.info(f"BookingService: Raw tickets received from TicketService: {json.dumps(tickets_list_api_raw, indent=2)}")

    # Proses setiap tiket untuk tampilan
    for t_item_api in tickets_list_api_raw:
        if not isinstance(t_item_api, dict):
            logging.warning(f"BookingService: Skipping malformed ticket item: {t_item_api}")
            continue

        ticket_display_data = t_item_api.copy()

        # Ekstrak detail kendaraan dan driver yang bersarang dari t_item_api
        # Pastikan mereka selalu dict, bahkan jika data mentah adalah None atau bukan dict
        ticket_display_data['vehicle'] = t_item_api.get('vehicle', {}) or {}
        ticket_display_data['driver'] = t_item_api.get('driver', {}) or {}
        
        # Tambahkan detail yang mudah diakses (flat) ke ticket_display_data untuk kemudahan di template
        ticket_display_data['vehicle_type'] = ticket_display_data['vehicle'].get('type', 'N/A')
        ticket_display_data['vehicle_plate'] = ticket_display_data['vehicle'].get('plate', 'N/A')
        ticket_display_data['driver_name'] = ticket_display_data['driver'].get('name', 'N/A')

        # Format waktu keberangkatan
        departure_time_str = ticket_display_data.get('departure_time')
        if departure_time_str:
            try:
                dt_obj = datetime.datetime.fromisoformat(departure_time_str)
                ticket_display_data['departure_time_formatted'] = dt_obj.strftime('%d %b %Y, %H:%M')
            except (ValueError, TypeError):
                logger.warning(f"BookingService: Failed to format departure time '{departure_time_str}'. Setting to N/A.")
                ticket_display_data['departure_time_formatted'] = 'N/A'
        else:
            ticket_display_data['departure_time_formatted'] = 'N/A'

        # Hitung kursi yang tersedia
        ticket_id = t_item_api.get('id')
        total_capacity = t_item_api.get('vehicle_capacity', 0) # vehicle_capacity seharusnya sudah ada di t_item_api dari ticketservice
        num_booked_seats = 0
        booked_seats_info_error = False

        if ticket_id is not None:
            booked_seats_for_this_ticket = fetch_data_from_service(
                f'{SERVICE_URLS["BOOKING_SERVICE_API"]}/api/bookings/ticket/{ticket_id}/booked_seats',
                f"booked seats for ticket {ticket_id}"
            )
            if booked_seats_for_this_ticket is None:
                logger.warning(f"BookingService: Could not retrieve booked seats for ticket {ticket_id}. Assuming 0 booked seats for display.")
                booked_seats_info_error = True
            elif isinstance(booked_seats_for_this_ticket, list):
                num_booked_seats = len(booked_seats_for_this_ticket)
            else:
                logger.error(f"BookingService: Unexpected format for booked seats API: {booked_seats_for_this_ticket}")
                booked_seats_info_error = True
        else:
            logger.warning(f"BookingService: Ticket item has no ID, cannot fetch booked seats: {t_item_api}")
            booked_seats_info_error = True

        ticket_display_data['available_seats'] = max(0, total_capacity - num_booked_seats)
        ticket_display_data['available_seats_info_error'] = booked_seats_info_error

        processed_tickets.append(ticket_display_data)

    # --- LOG UNTUK DEBUGGING: Data tiket setelah diproses sebelum dikirim ke template ---
    logger.info(f"BookingService: Processed tickets for template: {json.dumps(processed_tickets, indent=2)}")

    # Fetch and enrich bookings
    bookings = Booking.query.all()
    tickets_map_for_bookings = {pt['id']: pt for pt in processed_tickets} # Buat map untuk lookup cepat

    enriched_bookings = []
    for b in bookings:
        b.payment_status_display = {
            'paid': 'Lunas',
            'cancelled': 'Dibatalkan',
            'unpaid': 'Menunggu Pembayaran'
        }.get(b.payment_status, 'Tidak Diketahui')
        # Pastikan booking.ticket_details selalu ada, bahkan jika tiket tidak ditemukan di processed_tickets
        # Defaultkan dengan struktur yang diharapkan oleh template
        b.ticket_details = tickets_map_for_bookings.get(b.ticket_id, {
            'route_origin': 'N/A',
            'route_destination': 'N/A',
            'departure_time_formatted': 'N/A',
            'driver_name': 'N/A',
            'vehicle': {'type': 'N/A', 'plate': 'N/A'}, # Default nested vehicle object
            'driver': {'name': 'N/A'} # Default nested driver object
        })
        enriched_bookings.append(b)

    return render_template('bookings.html',
                           title="Pemesanan Tiket",
                           bookings=enriched_bookings,
                           tickets=processed_tickets, # Daftar tiket untuk dropdown
                           vehicle_dict=vehicle_dict_display, # Mungkin tidak digunakan langsung, tapi konsisten
                           service_error=service_error_flag,
                           current_year=datetime.datetime.now().year,
                           SERVICE_URLS=SERVICE_URLS)

@app.route('/booking/ticket/<int:ticket_id>/select_seats', methods=['GET'])
def select_seats_page(ticket_id: int):
    """
    Merender halaman pemilihan kursi untuk tiket tertentu.
    Mengambil detail tiket, kendaraan, dan kursi yang sudah dipesan.
    Jika terjadi error saat mengambil data dari service lain, akan menampilkan halaman error.
    """
    customer_name = request.args.get('customer_name', '').strip()
    num_seats_to_select_str = request.args.get('num_seats', '1')

    if not customer_name:
        flash("Nama pelanggan tidak boleh kosong untuk pemilihan kursi.", "danger")
        return redirect(url_for('index'))

    try:
        num_seats_to_select = int(num_seats_to_select_str)
        if num_seats_to_select <= 0:
            flash("Jumlah kursi yang diminta harus lebih dari 0.", "warning")
            return redirect(url_for('index'))
    except ValueError:
        flash("Jumlah kursi harus berupa angka yang valid.", "danger")
        return redirect(url_for('index'))

    if not isinstance(ticket_id, int) or ticket_id <= 0:
        flash("ID tiket tidak valid. Harap pilih tiket yang ada.", "danger")
        logger.error(f"Invalid ticket_id received: {ticket_id}")
        return redirect(url_for('index'))

    # Ambil detail tiket
    ticket_data = fetch_ticket_details(ticket_id)
    if not ticket_data:
        # Menampilkan halaman error jika data tiket tidak ditemukan
        error_message = f"Gagal mengambil data untuk Tiket ID {ticket_id}. Pastikan Ticket Service (port 5003) berjalan dan merespon dengan benar."
        logger.error(error_message)
        return render_template('errormodal.html', title="Service Unreachable", message=error_message)

    vehicle_id = ticket_data.get('vehicle_id')
    if not vehicle_id or not isinstance(vehicle_id, int) or vehicle_id <= 0:
        error_message = f"Data tidak lengkap untuk Tiket ID {ticket_id}. ID Kendaraan tidak valid atau tidak ada."
        flash(error_message, "danger")
        logger.error(f"Invalid or missing vehicle_id: {vehicle_id} for ticket {ticket_id}")
        return render_template('errormodal.html', title="Invalid Data", message=error_message)

    # Ambil detail kendaraan
    vehicle_details = fetch_data_from_service(
        f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{vehicle_id}',
        f"detail kendaraan untuk tiket {ticket_id}"
    )
    if not vehicle_details:
        # Menampilkan halaman error jika data kendaraan tidak ditemukan
        error_message = f"Gagal mengambil data untuk Kendaraan ID {vehicle_id}. Pastikan Vehicle Service (port 5008) berjalan dan merespon dengan benar."
        logger.error(error_message)
        return render_template('errormodal.html', title="Service Unreachable", message=error_message)

    booked_seats = fetch_data_from_service(
        f'{SERVICE_URLS["BOOKING_SERVICE_API"]}/api/bookings/ticket/{ticket_id}/booked_seats',
        f"kursi terpesan untuk tiket {ticket_id}"
    )
    if booked_seats is None:
        booked_seats = [] # Default ke list kosong jika fetch gagal
        flash("Gagal mendapatkan daftar kursi yang sudah dipesan. Informasi ketersediaan kursi mungkin tidak akurat.", "warning")
    elif not isinstance(booked_seats, list):
        booked_seats = []
        flash("Format data kursi terpesan dari layanan booking tidak valid.", "warning")

    total_price = ticket_data.get('price', 0) * num_seats_to_select

    # Format waktu keberangkatan untuk tampilan
    departure_time_str = ticket_data.get('departure_time')
    if departure_time_str:
        try:
            dt_obj = datetime.datetime.fromisoformat(departure_time_str)
            ticket_data['departure_time_formatted'] = dt_obj.strftime('%d %b %Y, %H:%M')
        except ValueError:
            ticket_data['departure_time_formatted'] = 'Format Waktu Tidak Valid'
    else:
        ticket_data['departure_time_formatted'] = 'Tidak Tersedia'

    # Ambil nama driver dari objek driver bersarang di ticket_data
    driver_details_from_ticket = ticket_data.get('driver', {})
    ticket_data['driver_name'] = driver_details_from_ticket.get('name', 'N/A')

    # Jika perlu akses tipe/plat kendaraan untuk vehicle_display, gunakan vehicle_details
    vehicle_display = f"{vehicle_details.get('type', 'N/A')} ({vehicle_details.get('plate', 'N/A')})"

    return render_template('select_seats.html',
                           title="Pilih Kursi",
                           ticket_id=ticket_id,
                           customer_name=customer_name,
                           num_seats_to_select=num_seats_to_select,
                           total_price=total_price,
                           ticket_data=ticket_data,
                           vehicle_id=vehicle_id,
                           vehicle_display=vehicle_display,
                           max_seats=ticket_data.get('vehicle_capacity', 0),
                           booked_seats=booked_seats, # Pass booked seats to template
                           SERVICE_URLS=SERVICE_URLS)


@app.route('/book', methods=['POST'])
def create_booking():
    """Menangani pembuatan booking baru via permintaan POST (JSON API)."""
    try:
        data = request.get_json()
        logger.info("Received booking request: %s", data)

        if not data:
            logger.error("No JSON data received for booking creation.")
            return jsonify({'success': False, 'error': 'No data received'}), 400

        ticket_id = data.get('ticket_id')
        customer_name = data.get('customer_name')
        num_seats = data.get('num_seats')
        booked_seat_ids = data.get('booked_seat_ids')
        total_price = data.get('total_price')

        # --- Input Validation ---
        if not all([ticket_id, customer_name, booked_seat_ids, total_price]):
            logger.error("Missing required fields for booking. Data: %s", data)
            return jsonify({'success': False, 'error': 'Missing required fields (ticket_id, customer_name, booked_seat_ids, total_price)'}), 400

        if not isinstance(ticket_id, int) or ticket_id <= 0:
            logger.error("Invalid ticket ID format: %s", ticket_id)
            return jsonify({'success': False, 'error': 'Invalid ticket ID format. Must be a positive integer.'}), 400

        if not isinstance(customer_name, str) or not customer_name.strip():
            logger.error("Invalid customer name: '%s'", customer_name)
            return jsonify({'success': False, 'error': 'Customer name is required and cannot be empty.'}), 400

        if not isinstance(booked_seat_ids, list) or not all(isinstance(seat_id, str) and seat_id.strip() for seat_id in booked_seat_ids):
            logger.error("Invalid booked seat IDs format: %s", booked_seat_ids)
            return jsonify({'success': False, 'error': 'Invalid booked seat IDs format. Must be a list of non-empty strings.'}), 400

        if not isinstance(num_seats, int) or num_seats <= 0 or num_seats != len(booked_seat_ids):
            logger.error("Number of seats mismatch: num_seats=%s, len(booked_seat_ids)=%s", num_seats, len(booked_seat_ids))
            return jsonify({'success': False, 'error': 'Invalid number of seats. Must be a positive integer and match selected seats count.'}), 400

        if not isinstance(total_price, (int, float)) or total_price <= 0:
            logger.error("Invalid total price: %s", total_price)
            return jsonify({'success': False, 'error': 'Invalid total price. Must be a positive number.'}), 400

        if len(set(booked_seat_ids)) != len(booked_seat_ids):
            logger.error("Duplicate seat IDs found in selection: %s", booked_seat_ids)
            return jsonify({'success': False, 'error': 'Duplicate seat IDs found in selection. Each seat must be unique.'}), 400

        for seat_id in booked_seat_ids:
            # Simple format check for seat IDs (e.g., "A1", "B12")
            if not (len(seat_id) >= 1 and seat_id[0].isalpha() and (len(seat_id) == 1 or seat_id[1:].isdigit())):
                logger.error("Invalid seat ID format: %s", seat_id)
                return jsonify({'success': False, 'error': f'Invalid seat ID format: {seat_id}. Expected format like "A1" or "Z25".'}), 400

        # --- Business Logic Validation ---
        ticket_info = fetch_ticket_details(ticket_id)
        if not ticket_info:
            logger.error("Ticket not found or details unavailable for ticket_id: %s", ticket_id)
            return jsonify({'success': False, 'error': 'Ticket not found or details unavailable. Cannot create booking.'}), 404

        if len(booked_seat_ids) > ticket_info.get('vehicle_capacity', 0):
            logger.error("Selected seats (%s) exceed vehicle capacity (%s) for ticket %s",
                         len(booked_seat_ids), ticket_info.get('vehicle_capacity'), ticket_id)
            return jsonify({'success': False, 'error': 'Number of selected seats exceeds vehicle capacity.'}), 400

        # Check departure time (prevent booking past departure)
        departure_time_str = ticket_info.get('departure_time')
        if not departure_time_str:
            logger.error("Departure time not found for ticket_id: %s in ticket_info.", ticket_id)
            return jsonify({'success': False, 'error': 'Departure time not found for ticket. Cannot validate booking.'}), 500
        try:
            departure_time = datetime.datetime.fromisoformat(departure_time_str)
        except ValueError:
            logger.error("Invalid departure time format for ticket_id: %s, value: %s", ticket_id, departure_time_str)
            return jsonify({'success': False, 'error': 'Invalid departure time format for ticket. Cannot validate booking.'}), 500

        if datetime.datetime.now() > departure_time:
            logger.error("Attempted to book ticket %s which has already departed.", ticket_id)
            return jsonify({'success': False, 'error': 'Ticket has already departed and cannot be booked.'}), 400

        # Real-time seat availability check
        booked_seats_realtime = fetch_data_from_service(
            f'{SERVICE_URLS["BOOKING_SERVICE_API"]}/api/bookings/ticket/{ticket_id}/booked_seats',
            f"real-time booked seats for ticket {ticket_id}"
        )
        if booked_seats_realtime is None:
            logger.error(f"Failed to get real-time seat availability for ticket_id: {ticket_id}")
            return jsonify({'success': False, 'error': 'Failed to get real-time seat availability. Please try again.'}), 500
        elif not isinstance(booked_seats_realtime, list):
            logger.error(f"Invalid format for real-time booked seats data for ticket_id: {ticket_id}, data: {booked_seats_realtime}")
            return jsonify({'success': False, 'error': 'Invalid format for real-time booked seats data. Contact administrator.'}), 500

        booked_seats_set_realtime = set(booked_seats_realtime)
        for seat_id in booked_seat_ids:
            if seat_id in booked_seats_set_realtime:
                logger.error(f"Seat {seat_id} for ticket {ticket_id} is no longer available.")
                return jsonify({'success': False, 'error': f'Seat {seat_id} is no longer available. Please select another seat.'}), 409

        # --- Create Booking ---
        booking_code = generate_unique_code(Booking, 'booking_code')
        payment_code = generate_unique_code(Booking, 'payment_code')

        new_booking = Booking(
            customer_name=customer_name,
            ticket_id=ticket_id,
            booked_seat_ids=booked_seat_ids,
            total_price=total_price,
            payment_status='unpaid',
            payment_code=payment_code,
            booking_code=booking_code,
            created_at=datetime.datetime.now()
        )

        db.session.add(new_booking)
        db.session.commit()
        logger.info(f"Booking created successfully: {new_booking.booking_code} for {new_booking.customer_name}, Ticket ID: {new_booking.ticket_id}")

        return jsonify({
            'success': True,
            'booking_id': new_booking.id,
            'booking_code': booking_code,
            'payment_code': payment_code,
            'redirect_url': f'{SERVICE_URLS["PAYMENT_SERVICE"]}/pay/{new_booking.id}'
        }), 200

    except Exception as e:
        db.session.rollback() # Ensure rollback on any error
        logger.error(f"An unexpected error occurred during booking creation: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'An unexpected error occurred during booking: {str(e)}'}), 500

@app.route('/booking/success')
def payment_confirm():
    """Renders a page confirming payment success."""
    return render_template('payment_confirm.html', title="Booking Berhasil")

@app.route('/cancel_booking/<int:booking_id>', methods=['POST'])
def cancel_booking(booking_id: int):
    """Cancels a booking, preventing cancellation of paid or already cancelled bookings."""
    booking = db.session.get(Booking, booking_id)
    if not booking:
        flash("Booking tidak ditemukan.", "danger")
    elif booking.payment_status == 'paid':
        flash("Booking sudah lunas, tidak bisa dibatalkan dari sini. Hubungi admin untuk proses refund jika memungkinkan.", "warning")
    elif booking.payment_status == 'cancelled':
        flash(f"Booking #{booking_id} sudah pernah dibatalkan.", "info")
    else:
        try:
            booking.payment_status = 'cancelled'
            db.session.commit()
            flash(f"Booking #{booking_id} berhasil dibatalkan.", "success")
        except Exception as e:
            db.session.rollback()
            logger.error(f"BookingService: Error cancelling booking {booking_id}: {e}", exc_info=True)
            flash("Gagal membatalkan booking karena kesalahan internal. Cek log server.", "danger")
    return redirect(url_for('index'))

@app.route('/edit_booking/<int:booking_id>', methods=['GET', 'POST'])
def edit_booking(booking_id: int):
    """
    Memungkinkan pengeditan nama pelanggan untuk booking.
    Mencegah pengeditan jika booking dibatalkan.
    """
    booking = db.session.get(Booking, booking_id)
    if not booking:
        flash("Booking tidak ditemukan.", "danger")
        return redirect(url_for('index'))

    ticket_details = fetch_ticket_details(booking.ticket_id)
    # Berikan dictionary minimal jika fetch_ticket_details mengembalikan None atau data tidak lengkap
    if not ticket_details:
        ticket_details = {
            'departure_time_formatted': 'Tidak Tersedia',
            'route_origin': 'N/A',
            'route_destination': 'N/A',
            'price': 'N/A',
            'driver': {'name': 'N/A'}, # Defaultkan objek driver
            'vehicle': {'type': 'N/A', 'plate': 'N/A'} # Defaultkan objek vehicle
        }
    
    # Format waktu keberangkatan untuk tampilan
    departure_time_str = ticket_details.get('departure_time')
    if departure_time_str:
        try:
            dt_obj = datetime.datetime.fromisoformat(departure_time_str)
            ticket_details['departure_time_formatted'] = dt_obj.strftime('%d %b %Y, %H:%M')
        except (ValueError, TypeError):
            logger.warning(f"BookingService: Failed to format departure time for edit page {departure_time_str}.")
            ticket_details['departure_time_formatted'] = 'N/A'
    else:
        ticket_details['departure_time_formatted'] = 'N/A'

    # Tambahkan driver_name ke ticket_details jika belum ada (untuk konsistensi template)
    if 'driver_name' not in ticket_details:
        driver_details_from_ticket = ticket_details.get('driver', {})
        ticket_details['driver_name'] = driver_details_from_ticket.get('name', 'N/A')

    if request.method == 'POST':
        if booking.payment_status == 'cancelled':
            flash("Booking yang sudah dibatalkan tidak dapat diubah.", "warning")
            return redirect(url_for('edit_booking', booking_id=booking_id))

        new_customer_name = request.form.get('customer_name', '').strip()
        if not new_customer_name:
            flash("Nama pelanggan tidak boleh kosong.", "danger")
        else:
            try:
                booking.customer_name = new_customer_name
                db.session.commit()
                flash("Nama pelanggan berhasil diperbarui.", "success")
                return redirect(url_for('index'))
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error updating customer name for booking {booking_id}: {e}", exc_info=True)
                flash("Gagal memperbarui nama pelanggan karena kesalahan internal.", "danger")

    booking.payment_status_display = {
        'paid': 'Lunas',
        'cancelled': 'Dibatalkan',
        'unpaid': 'Menunggu Pembayaran'
    }.get(booking.payment_status, 'Tidak Diketahui')

    return render_template('edit_booking.html',
                           title=f"Edit Booking #{booking_id}",
                           booking=booking,
                           ticket=ticket_details,
                           current_year=datetime.datetime.now().year)

# --- API Endpoints ---
@app.route('/api/bookings', methods=['GET'])
def get_all_bookings_api():
    """Returns a list of all bookings, with optional filters."""
    ticket_id_filter = request.args.get('ticket_id', type=int)
    payment_status_filter_str = request.args.get('payment_status')

    query = Booking.query

    if ticket_id_filter is not None:
        query = query.filter_by(ticket_id=ticket_id_filter)

    if payment_status_filter_str:
        statuses = [s.strip() for s in payment_status_filter_str.split(',') if s.strip()]
        if statuses:
            query = query.filter(Booking.payment_status.in_(statuses))

    bookings = query.order_by(Booking.created_at.desc()).all()
    return jsonify([b.to_dict() for b in bookings])

@app.route('/api/vehicles/<int:vehicle_id>/seat_layout', methods=['GET'])
def get_vehicle_seat_layout(vehicle_id: int):
    """
    Fetches seat layout for a given vehicle.
    Provides a fallback default layout if external service doesn't provide it.
    """
    seat_layout = fetch_data_from_service(
        f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{vehicle_id}/seat_layout',
        f"tata letak kursi untuk kendaraan {vehicle_id}"
    )

    if seat_layout is None:
        logger.warning(f"Failed to fetch seat layout for vehicle {vehicle_id}. Attempting to generate default layout.")
        # Fallback: Create a default layout based on vehicle capacity if not provided
        vehicle_details = fetch_data_from_service(
            f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{vehicle_id}',
            f"detail kendaraan untuk kendaraan {vehicle_id}"
        )
        if vehicle_details and isinstance(vehicle_details, dict):
            capacity = vehicle_details.get('capacity', 30) # Use 'capacity' key from vehicle service
            rows = max(1, capacity // 4)  # Assume 4 seats per row as default
            cols_per_row = [min(4, capacity - (i * 4)) for i in range(rows)] # Simple distribution
            seat_layout = {
                "rows": rows,
                "cols_per_row": cols_per_row,
                "disabled_seats": [],
                "gaps_after_col": []
            }
            logger.info(f"Generated default seat layout for vehicle {vehicle_id} with capacity {capacity}.")
        else:
            logger.error(f"Could not get vehicle details for {vehicle_id} to generate default seat layout.")
            return jsonify({'success': False, 'error': 'Detail kendaraan tidak tersedia untuk tata letak kursi.', 'status': 404}), 404
    elif not isinstance(seat_layout, dict) or 'rows' not in seat_layout:
        logger.error(f"Invalid format for seat layout data for vehicle {vehicle_id}: {seat_layout}")
        return jsonify({'success': False, 'error': 'Format data tata letak kursi tidak valid.', 'status': 400}), 400

    return jsonify(seat_layout)

@app.route('/api/bookings/<int:booking_id>', methods=['GET'])
def get_single_booking_api(booking_id: int):
    """Returns details for a single booking."""
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return jsonify({"error": "Booking not found"}), 404
    return jsonify(booking.to_dict())

@app.route('/api/bookings/ticket/<int:ticket_id>/booked_seats', methods=['GET'])
def get_booked_seats_for_ticket_api(ticket_id: int):
    """
    Returns a list of all seat IDs that are booked (unpaid or paid status)
    for a given ticket.
    """
    active_bookings = Booking.query.filter_by(ticket_id=ticket_id)\
                                   .filter(Booking.payment_status.in_(['unpaid', 'paid'])).all()
    all_taken_seats = []
    for bk in active_bookings:
        # Pastikan booked_seat_ids adalah list sebelum memperluas
        if bk.booked_seat_ids and isinstance(bk.booked_seat_ids, list):
            all_taken_seats.extend(bk.booked_seat_ids)

    # Gunakan set untuk memastikan ID kursi unik sebelum mengonversi kembali ke list untuk JSON
    return jsonify(list(set(all_taken_seats)))

@app.route('/api/bookings/<int:booking_id>/update_status', methods=['POST'])
def update_booking_payment_status_api(booking_id: int):
    """
    Updates the payment status of a booking.
    Intended for internal service communication (e.g., from payment service).
    """
    booking = db.session.get(Booking, booking_id)
    if not booking:
        logger.warning(f"Attempted to update status for non-existent booking_id: {booking_id}")
        return jsonify({"error": "Booking not found"}), 404

    data = request.get_json(silent=True) # Gunakan silent=True untuk menghindari error untuk permintaan non-JSON
    if not data or 'status' not in data:
        logger.error(f"No status provided for update for booking {booking_id}.")
        return jsonify({"error": "No status provided for update"}), 400

    new_status = data['status']
    valid_statuses = ['paid', 'unpaid', 'cancelled']
    if new_status not in valid_statuses:
        logger.error(f"Invalid payment status provided for booking {booking_id}: '{new_status}'. Valid: {valid_statuses}")
        return jsonify({"error": f"Invalid payment status provided. Must be one of: {', '.join(valid_statuses)}"}), 400

    if booking.payment_status != new_status:
        booking.payment_status = new_status
        try:
            db.session.commit()
            logger.info(f"Booking {booking_id} status updated from '{booking.payment_status}' to '{new_status}' via API.")
            return jsonify({"message": f"Booking {booking_id} status updated to {new_status}"}), 200
        except Exception as e:
            db.session.rollback() # Rollback pada error DB
            logger.error(f"BookingService: Error updating booking status via API for booking {booking_id}: {e}", exc_info=True)
            return jsonify({"error": "Failed to update booking status in database due to internal error"}), 500
    else:
        logger.info(f"Booking {booking_id} status is already {new_status}, no update needed.")
        return jsonify({"message": f"Booking {booking_id} status is already {new_status}, no update needed."}), 200

# --- Database Migration ---
def migrate_database():
    """Menginisialisasi database dengan membuat tabel jika belum ada."""
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if not inspector.has_table(Booking.__tablename__):
                db.create_all()
                logger.info("Database tables created.")
            else:
                logger.info("Database tables already exist. Skipping creation.")
        except Exception as e:
            logger.critical(f"Error during database migration: {e}", exc_info=True)
            print(f"Error during database migration: {e}") # Juga cetak untuk visibilitas langsung

# --- Main Execution ---
if __name__ == '__main__':
    migrate_database()
    app.run(port=5001, debug=True, use_reloader=True, host='0.0.0.0')