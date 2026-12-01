import os
import secrets
import datetime
import requests
import json
import logging
from flask_caching import Cache
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect # Diperlukan untuk memeriksa tabel

# --- Logging Configuration ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),  # Output ke konsol
        logging.FileHandler('ticket_service.log') # Output ke file log
    ]
)
logger = logging.getLogger('TicketService')

# --- Flask App Initialization ---
app = Flask(__name__)
# Set FLASK_SECRET_KEY in production to keep sessions valid across restarts.
app.secret_key = os.environ.get('FLASK_SECRET_KEY') or secrets.token_hex(32)

# --- Caching Configuration ---
cache = Cache(app, config={
    'CACHE_TYPE': 'SimpleCache',
    'CACHE_DEFAULT_TIMEOUT': 60 # Cache untuk 1 menit
})

# --- Database Configuration ---
base_dir = os.path.abspath(os.path.dirname(__file__))
db_folder = os.path.join(base_dir, 'databases')
os.makedirs(db_folder, exist_ok=True) # Pastikan folder databases ada
db_path = os.path.join(db_folder, 'tickets.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False # Nonaktifkan pelacakan modifikasi SQLAlchemy

db = SQLAlchemy(app)

# --- Service URLs (Centralized Configuration) ---
# Gunakan os.getenv untuk konfigurasi lingkungan, default ke localhost
SERVICE_URLS = {
    'ROUTE_SERVICE': os.getenv('ROUTE_SERVICE_URL', 'http://localhost:5005'),
    'VEHICLE_SERVICE': os.getenv('VEHICLE_SERVICE_URL', 'http://localhost:5008'),
    'DRIVER_SERVICE': os.getenv('DRIVER_SERVICE_URL', 'http://localhost:5004'),
    'BOOKING_SERVICE': os.getenv('BOOKING_SERVICE_URL', 'http://localhost:5001')
}

# --- Models ---
class Ticket(db.Model):
    __tablename__ = 'tickets' # Nama tabel eksplisit
    id = db.Column(db.Integer, primary_key=True)
    route_id = db.Column(db.Integer, nullable=False)
    vehicle_id = db.Column(db.Integer, nullable=False)
    driver_id = db.Column(db.Integer, nullable=True) # Driver bisa null
    price = db.Column(db.Integer, nullable=False)
    departure_time = db.Column(db.DateTime, nullable=False)

    def __repr__(self):
        return f'<Ticket {self.id} (Route: {self.route_id}, Vehicle: {self.vehicle_id})>'

    def to_dict(self):
        """Mengubah objek Ticket menjadi dictionary untuk serialisasi JSON."""
        return {
            'id': self.id,
            'route_id': self.route_id,
            'vehicle_id': self.vehicle_id,
            'driver_id': self.driver_id,
            'price': self.price,
            'departure_time': self.departure_time.isoformat() if self.departure_time else None
        }

# --- Utility Functions ---
def fetch_external_service_data(url: str, service_name: str, timeout: int = 30): # Timeout lebih panjang
    """
    Mengambil data JSON dari microservice eksternal.
    Menangani berbagai pengecualian permintaan dan mencatat error.
    """
    try:
        logger.info(f"TicketService: Fetching {service_name} from {url}...")
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status() # Akan memunculkan HTTPError untuk respons 4xx/5xx
        data = resp.json()
        logger.info(f"TicketService: Successfully fetched {service_name} from {url}")
        return data
    except requests.exceptions.Timeout:
        logger.error(f"TicketService: Timeout fetching {service_name} from {url}")
        # flash(f"Layanan {service_name} tidak merespon (timeout). Coba lagi nanti.", "danger") # Hapus flash di API
    except requests.exceptions.ConnectionError as ce:
        logger.error(f"TicketService: Connection error fetching {service_name} from {url}: {ce}")
        # flash(f"Tidak dapat terhubung ke layanan {service_name}. Pastikan layanan berjalan.", "danger") # Hapus flash di API
    except requests.exceptions.HTTPError as http_err:
        logger.error(f"TicketService: HTTP error fetching {service_name} from {url}: {http_err.response.status_code} - {http_err.response.text}")
        # flash(f"Gagal memuat {service_name} (HTTP {http_err.response.status_code}). Cek log server.", "warning") # Hapus flash di API
    except json.JSONDecodeError as jde:
        logger.error(f"TicketService: JSON decode error fetching {service_name} from {url}: {jde}")
        # flash("Format data dari layanan tidak valid. Cek log server.", "warning") # Hapus flash di API
    except Exception as e_general:
        logger.error(f"TicketService: Unexpected error fetching {service_name} from {url}: {e_general}", exc_info=True)
        # flash(f"Kesalahan tidak terduga saat mengambil data {service_name}. Cek log server.", "danger") # Hapus flash di API
    return None # Mengembalikan None jika ada error

def get_booked_seats_count(ticket_id: int, timeout: int = 30): # Timeout lebih panjang
    """
    Mengambil jumlah kursi yang sudah dipesan untuk tiket tertentu dari BookingService.
    Mengembalikan 0 jika ada error atau tidak ada kursi yang dipesan, atau None jika service gagal dihubungi.
    """
    url = f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/ticket/{ticket_id}/booked_seats'
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        booked_seats_list = response.json()
        if isinstance(booked_seats_list, list):
            return len(booked_seats_list)
        else:
            logger.error(f"TicketService: Booked seats API for ticket {ticket_id} returned non-list data: {booked_seats_list}")
            return 0
    except requests.exceptions.RequestException as e:
        logger.error(f"TicketService: Error fetching booked seats for ticket {ticket_id} from BookingService: {e}")
        return None

# --- Context Processors ---
@app.context_processor
def inject_current_year():
    """Menyuntikkan tahun saat ini ke semua template."""
    return {'current_year': datetime.date.today().year}

def get_related_display_data():
    """
    Mengambil data terkait (rute, kendaraan, driver) dari layanan mikro eksternal
    untuk keperluan tampilan dropdown dan informasi detail.
    """
    data = {
        "routes_for_dropdown": [],
        "vehicles_for_dropdown": [],
        "active_drivers_for_dropdown": [],
        "route_details_map": {},
        "vehicle_details_map_display": {},
        "driver_names_map_display": {},
        "full_vehicle_details_map": {}, # Tambahkan ini untuk akses kapasitas
        "service_error_flag": False
    }

    # Ambil data Rute
    routes_list = fetch_external_service_data(f'{SERVICE_URLS["ROUTE_SERVICE"]}/api/routes', "routes")
    if routes_list is not None and isinstance(routes_list, list):
        data["routes_for_dropdown"] = routes_list
        data["route_details_map"] = {r.get('id'): r for r in routes_list if isinstance(r, dict) and r.get('id') is not None}
    else:
        data["service_error_flag"] = True # Set flag error jika fetch gagal

    # Ambil data Kendaraan
    vehicles_list = fetch_external_service_data(f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles', "vehicles")
    if vehicles_list is not None and isinstance(vehicles_list, list):
        data["vehicles_for_dropdown"] = vehicles_list
        data["vehicle_details_map_display"] = {
            v.get('id'): f"{v.get('type', 'N/A')} ({v.get('plate', 'N/A')}) - Kap: {v.get('capacity', 'N/A')}"
            for v in vehicles_list if isinstance(v, dict) and v.get('id') is not None
        }
        data["full_vehicle_details_map"] = {v.get('id'): v for v in vehicles_list if isinstance(v, dict) and v.get('id') is not None}
    else:
        data["service_error_flag"] = True

    # Ambil data Driver Aktif untuk dropdown
    active_drivers_list = fetch_external_service_data(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers?active=true', "active drivers")
    if active_drivers_list is not None and isinstance(active_drivers_list, list):
        data["active_drivers_for_dropdown"] = active_drivers_list
    else:
        flash("Gagal memuat daftar driver aktif. Pilihan driver mungkin tidak tersedia.", "info")

    # Ambil semua data Driver untuk pemetaan nama
    all_drivers = fetch_external_service_data(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers', "all drivers")
    if all_drivers is not None and isinstance(all_drivers, list):
        data["driver_names_map_display"] = {d.get('id'): d.get('name', 'N/A') for d in all_drivers if isinstance(d, dict) and d.get('id') is not None}
    else:
        flash("Gagal memuat semua daftar driver. Nama driver mungkin tidak ditampilkan.", "info")

    return data

# --- Routes ---
@app.route('/')
def show_tickets_page():
    """Menampilkan halaman manajemen tiket dengan daftar tiket dan formulir penambahan."""
    tickets_data_from_db = Ticket.query.order_by(Ticket.departure_time.desc(), Ticket.id.desc()).all()
    related_data = get_related_display_data()

    display_tickets = []
    for t in tickets_data_from_db:
        route_info = related_data["route_details_map"].get(t.route_id, {})
        vehicle_info = related_data["full_vehicle_details_map"].get(t.vehicle_id, {})
        driver_info = related_data["driver_names_map_display"].get(t.driver_id, 'N/A') # Ini sudah nama driver

        ticket_item = {
            "id": t.id, "route_id": t.route_id, "vehicle_id": t.vehicle_id,
            "driver_id": t.driver_id, "price": t.price,
            "departure_time_iso": t.departure_time.isoformat() if t.departure_time else None,
            "departure_time_formatted": t.departure_time.strftime('%d %b %Y, %H:%M') if t.departure_time else "N/A",
            "departure_date_form": t.departure_time.strftime('%Y-%m-%d') if t.departure_time else "",
            "departure_time_form": t.departure_time.strftime('%H:%M') if t.departure_time else "",
            "vehicle_capacity": vehicle_info.get('capacity', 0),
            "route_origin": route_info.get('origin', 'N/A'),
            "route_destination": route_info.get('destination', 'N/A'),
            "route_duration": route_info.get('duration', 'N/A'),
            "route_distance": route_info.get('distance', 'N/A'),
            # Langsung tambahkan vehicle_type dan vehicle_plate ke level atas ticket_item
            "vehicle_type": vehicle_info.get('type', 'N/A'),
            "vehicle_plate": vehicle_info.get('plate', 'N/A'),
            "driver_name": driver_info, # Ini sudah nama driver yang kita perlukan
            # Tambahkan objek bersarang vehicle dan driver ke ticket_item untuk API
            "vehicle": {
                "id": vehicle_info.get('id'),
                "type": vehicle_info.get('type', 'N/A'),
                "plate": vehicle_info.get('plate', 'N/A'),
                "capacity": vehicle_info.get('capacity')
            } if vehicle_info.get('id') else {'type': 'N/A', 'plate': 'N/A', 'capacity': 0}, # Default lengkap
            "driver": {
                "id": t.driver_id,
                "name": driver_info, # Pastikan ini nama driver
                "age": (related_data["full_vehicle_details_map"].get(t.driver_id, {}).get('age') if t.driver_id else None), # Ambil age dari full_vehicle_details_map jika ada
                "active": (related_data["full_vehicle_details_map"].get(t.driver_id, {}).get('active') if t.driver_id else None), # Ambil active dari full_vehicle_details_map jika ada
            } if t.driver_id else {'name': '-'}, # Default lengkap
        }

        booked_seats_count = get_booked_seats_count(t.id)

        if booked_seats_count is not None:
            ticket_item["available_seats"] = max(0, ticket_item["vehicle_capacity"] - booked_seats_count)
            ticket_item["booked_seats_info_error"] = False
        else:
            ticket_item["available_seats"] = ticket_item["vehicle_capacity"]
            ticket_item["booked_seats_info_error"] = True
            flash(f"Gagal memuat sisa kursi untuk tiket #{t.id}. Pastikan layanan booking berjalan.", "warning")

        display_tickets.append(ticket_item)

    return render_template('tickets.html',
                           tickets=display_tickets,
                           title="Manajemen Tiket",
                           routes_for_dropdown=related_data["routes_for_dropdown"],
                           vehicles_for_dropdown=related_data["vehicles_for_dropdown"],
                           active_drivers_for_dropdown=related_data["active_drivers_for_dropdown"],
                           vehicle_dict=related_data["vehicle_details_map_display"],
                           driver_names=related_data["driver_names_map_display"],
                           service_error=related_data["service_error_flag"])

@app.route('/add-ticket', methods=['POST'])
def add_ticket():
    try:
        route_id = request.form.get('route_id')
        vehicle_id = request.form.get('vehicle_id')
        driver_id = request.form.get('driver_id')
        price = request.form.get('price')
        departure_date = request.form.get('departure_date')
        departure_time = request.form.get('departure_hour_minute')

        if not all([route_id, vehicle_id, price, departure_date, departure_time]):
            logger.error("TicketService: Missing required fields in add_ticket")
            flash("Semua kolom (Rute, Kendaraan, Harga, Tanggal & Jam Keberangkatan) harus diisi.", 'danger')
            return redirect(url_for('show_tickets_page'))

        route_id = int(route_id)
        vehicle_id = int(vehicle_id)
        price = int(price)
        driver_id = int(driver_id) if driver_id and driver_id.strip().isdigit() else None

        if price < 0:
            logger.error(f"TicketService: Invalid price in add_ticket: {price}")
            flash("Harga tidak boleh negatif.", 'warning')
            return redirect(url_for('show_tickets_page'))

        try:
            departure_datetime = datetime.datetime.strptime(
                f"{departure_date} {departure_time}",
                "%Y-%m-%d %H:%M"
            )
        except ValueError as ve:
            logger.error(f"TicketService: Invalid datetime format: {ve}")
            flash("Format tanggal atau waktu tidak valid.", 'danger')
            return redirect(url_for('show_tickets_page'))

        invalid_ids = []

        route_data = fetch_external_service_data(
            f'{SERVICE_URLS["ROUTE_SERVICE"]}/api/routes/{route_id}',
            "route"
        )
        if not route_data:
            invalid_ids.append(f"Route ID {route_id}")

        vehicle_data = fetch_external_service_data(
            f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{vehicle_id}',
            "vehicle"
        )
        if not vehicle_data:
            invalid_ids.append(f"Vehicle ID {vehicle_id}")

        # Check if the vehicle is already assigned to an *active* ticket at the *same departure time*
        conflicting_vehicle_ticket = Ticket.query.filter(
            Ticket.vehicle_id == vehicle_id,
            Ticket.departure_time == departure_datetime
        ).first()
        if conflicting_vehicle_ticket:
            logger.error(f"TicketService: Vehicle {vehicle_id} is already assigned to ticket {conflicting_vehicle_ticket.id} at the same departure time.")
            flash(f"Kendaraan sudah terpakai di tiket lain pada waktu yang sama: Tiket #{conflicting_vehicle_ticket.id}.", 'danger')
            return redirect(url_for('show_tickets_page'))


        if driver_id:
            # Check if the driver is already assigned to an *active* ticket at the *same departure time*
            conflicting_driver_ticket = Ticket.query.filter(
                Ticket.driver_id == driver_id,
                Ticket.departure_time == departure_datetime
            ).first()
            if conflicting_driver_ticket:
                logger.error(f"TicketService: Driver {driver_id} is already assigned to ticket {conflicting_driver_ticket.id} at the same departure time.")
                flash(f"Driver sudah terpakai di tiket lain pada waktu yang sama: Tiket #{conflicting_driver_ticket.id}.", 'danger')
                return redirect(url_for('show_tickets_page'))

            driver_data = fetch_external_service_data(
                f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers/{driver_id}',
                "driver"
            )
            if not driver_data:
                invalid_ids.append(f"Driver ID {driver_id}")

        if invalid_ids:
            logger.error(f"TicketService: Invalid external IDs: {', '.join(invalid_ids)}")
            flash(f"ID eksternal tidak valid: {', '.join(invalid_ids)}", 'danger')
            return redirect(url_for('show_tickets_page'))

        new_ticket = Ticket(
            route_id=route_id,
            vehicle_id=vehicle_id,
            driver_id=driver_id,
            price=price,
            departure_time=departure_datetime
        )

        db.session.add(new_ticket)
        db.session.commit()
        flash(f"Tiket baru berhasil ditambahkan.", 'success')
    except Exception as e:
        db.session.rollback()
        logging.error(f"Error adding ticket: {e}", exc_info=True)
        flash(f"Gagal menambahkan tiket karena kesalahan internal. Cek log server.", 'danger')
    return redirect(url_for('show_tickets_page'))

@app.route('/edit-ticket/<int:ticket_id>', methods=['GET', 'POST'])
def edit_ticket(ticket_id):
    ticket_to_edit = db.session.get(Ticket, ticket_id)
    if not ticket_to_edit:
        flash("Tiket tidak ditemukan.", "danger")
        return redirect(url_for('show_tickets_page'))

    related_data = get_related_display_data()

    if request.method == 'POST':
        new_route_id_str = request.form.get('route_id')
        new_vehicle_id_str = request.form.get('vehicle_id')
        new_driver_id_str = request.form.get('driver_id')
        new_price_str = request.form.get('price')
        new_departure_date_str = request.form.get('departure_date')
        new_departure_hour_minute_str = request.form.get('departure_hour_minute')

        form_data_error = False

        current_form_ticket_data = {
            'id': ticket_id,
            'route_id': ticket_to_edit.route_id, 'vehicle_id': ticket_to_edit.vehicle_id,
            'driver_id': ticket_to_edit.driver_id, 'price': ticket_to_edit.price,
            'departure_date_form': ticket_to_edit.departure_time.strftime('%Y-%m-%d') if ticket_to_edit.departure_time else "",
            'departure_time_form': ticket_to_edit.departure_time.strftime('%H:%M') if ticket_to_edit.departure_time else ""
        }

        if not all([new_route_id_str, new_vehicle_id_str, new_price_str, new_departure_date_str, new_departure_hour_minute_str]):
            flash("Semua kolom (Rute, Kendaraan, Harga, Tgl & Jam Berangkat) harus diisi.", "danger")
            form_data_error = True
        else:
            try:
                new_route_id = int(new_route_id_str)
                new_vehicle_id = int(new_vehicle_id_str)
                new_price = int(new_price_str)
                new_driver_id = int(new_driver_id_str) if new_driver_id_str and new_driver_id_str.strip().isdigit() else None
                new_departure_datetime_obj = datetime.datetime.strptime(f"{new_departure_date_str} {new_departure_hour_minute_str}", "%Y-%m-%d %H:%M")

                if new_price < 0:
                    flash("Harga tidak boleh negatif.", "warning")
                    form_data_error = True
                else:
                    valid_ids = True
                    if not fetch_external_service_data(f'{SERVICE_URLS["ROUTE_SERVICE"]}/api/routes/{new_route_id}', "Rute validasi"):
                        flash(f"Rute ID {new_route_id} tidak valid atau tidak ditemukan.", "danger"); valid_ids = False

                    if valid_ids and not fetch_external_service_data(f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{new_vehicle_id}', "Kendaraan validasi"):
                        flash(f"Kendaraan ID {new_vehicle_id} tidak valid atau tidak ditemukan.", "danger"); valid_ids = False

                    if valid_ids and new_driver_id is not None and not fetch_external_service_data(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers/{new_driver_id}', "Driver validasi"):
                        flash(f"Driver ID {new_driver_id} tidak valid atau tidak ditemukan.", "danger"); valid_ids = False

                    if not valid_ids:
                        form_data_error = True

                    if not form_data_error:
                        # Check for vehicle conflict at the specific new time, excluding the current ticket itself
                        conflicting_vehicle_ticket = Ticket.query.filter(
                            Ticket.id != ticket_id,
                            Ticket.vehicle_id == new_vehicle_id,
                            Ticket.departure_time == new_departure_datetime_obj
                        ).first()
                        if conflicting_vehicle_ticket:
                            flash(f"Kendaraan sudah dijadwalkan untuk tiket ID: {conflicting_vehicle_ticket.id} pada waktu yang sama.", "warning")
                            form_data_error = True
                        
                        # Check for driver conflict at the specific new time, excluding the current ticket itself
                        if new_driver_id is not None:
                            conflicting_driver_ticket = Ticket.query.filter(
                                Ticket.id != ticket_id,
                                Ticket.driver_id == new_driver_id,
                                Ticket.departure_time == new_departure_datetime_obj
                            ).first()
                            if conflicting_driver_ticket:
                                flash(f"Driver sudah dijadwalkan untuk tiket ID: {conflicting_driver_ticket.id} pada waktu yang sama.", "warning")
                                form_data_error = True

                        current_form_ticket_data.update({
                            'route_id': new_route_id, 'vehicle_id': new_vehicle_id,
                            'driver_id': new_driver_id, 'price': new_price,
                            'departure_date_form': new_departure_date_str,
                            'departure_time_form': new_departure_hour_minute_str
                        })

                        if not form_data_error:
                            ticket_to_edit.route_id = new_route_id
                            ticket_to_edit.vehicle_id = new_vehicle_id
                            ticket_to_edit.driver_id = new_driver_id
                            ticket_to_edit.price = new_price
                            ticket_to_edit.departure_time = new_departure_datetime_obj
                            try:
                                db.session.commit()
                                flash(f"Tiket #{ticket_id} berhasil diperbarui.", "success")
                                return redirect(url_for('show_tickets_page'))
                            except Exception as e:
                                db.session.rollback()
                                logging.error(f"Error updating ticket {ticket_id}: {e}", exc_info=True)
                                flash("Gagal memperbarui tiket karena kesalahan internal. Cek log server.", "danger")
                                form_data_error = True

            except ValueError as ve:
                flash(f"Format input ID, Harga, Tanggal atau Jam tidak valid: {ve}", "danger")
                form_data_error = True
            except Exception as e:
                logging.error(f"Error during ticket edit validation/save: {e}", exc_info=True)
                flash("Terjadi kesalahan tak terduga saat memperbarui tiket. Cek log server.", "danger")
                form_data_error = True

        return render_template('edit_ticket.html', ticket=current_form_ticket_data, title=f"Edit Tiket #{ticket_id}", **related_data)

    ticket_to_edit.departure_date_form = ticket_to_edit.departure_time.strftime('%Y-%m-%d') if ticket_to_edit.departure_time else ""
    ticket_to_edit.departure_time_form = ticket_to_edit.departure_time.strftime('%H:%M') if ticket_to_edit.departure_time else ""
    return render_template('edit_ticket.html', ticket=ticket_to_edit, title=f"Edit Tiket #{ticket_id}", **related_data)

@app.route('/delete-ticket/<int:ticket_id>', methods=['POST'])
def delete_ticket(ticket_id):
    ticket_to_delete = db.session.get(Ticket, ticket_id)
    if not ticket_to_delete:
        flash("Tiket tidak ditemukan.", "danger")
        return redirect(url_for('show_tickets_page'))

    try:
        booking_check_resp = requests.get(f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings?ticket_id={ticket_id}', timeout=30) # Timeout lebih panjang
        booking_check_resp.raise_for_status()
        existing_bookings = booking_check_resp.json()

        if existing_bookings is None:
            flash(f"Gagal memvalidasi booking terkait karena layanan booking tidak memberikan respons valid. Tiket #{ticket_id} tidak dihapus.", "warning")
            return redirect(url_for('show_tickets_page'))
        
        if not isinstance(existing_bookings, list):
            logger.error(f"TicketService: Booking service returned unexpected format for ticket {ticket_id} bookings: {existing_bookings}")
            flash(f"Format data booking dari layanan booking tidak valid. Tiket #{ticket_id} tidak dihapus.", "warning")
            return redirect(url_for('show_tickets_page'))

        active_bookings = [b for b in existing_bookings if b.get('payment_status') in ['unpaid', 'paid']]
        if active_bookings:
            flash(f"Gagal hapus tiket #{ticket_id}. Masih ada {len(active_bookings)} booking aktif yang terkait.", "danger")
            return redirect(url_for('show_tickets_page'))

        db.session.delete(ticket_to_delete)
        db.session.commit()
        flash(f"Tiket #{ticket_id} berhasil dihapus.", "success")
    except requests.exceptions.Timeout:
        logging.error(f"TicketService: Timeout checking bookings for ticket {ticket_id}.")
        flash(f"Gagal menghubungi layanan booking untuk validasi (timeout). Tiket #{ticket_id} tidak dihapus.", "warning")
    except requests.exceptions.ConnectionError as ce:
        logging.error(f"TicketService: Connection error checking bookings for ticket {ticket_id}: {ce}")
        flash(f"Tidak dapat terhubung ke layanan booking untuk validasi. Tiket #{ticket_id} tidak dihapus.", "warning")
    except requests.exceptions.HTTPError as http_err:
        logging.error(f"TicketService: HTTP error checking bookings for ticket {ticket_id}: {http_err.response.status_code} - {http_err.response.text}")
        flash(f"Gagal memvalidasi booking (HTTP Error {http_err.response.status_code}). Tiket #{ticket_id} tidak dihapus.", "warning")
    except Exception as e:
        db.session.rollback()
        logging.error(f"TicketService: Error deleting ticket {ticket_id}: {e}", exc_info=True)
        flash(f"Gagal hapus tiket #{ticket_id} karena kesalahan internal. Cek log server.", "danger")

    return redirect(url_for('show_tickets_page'))

@app.route('/tickets', methods=['GET'])
def get_all_tickets_api():
    tickets_from_db = Ticket.query.order_by(Ticket.departure_time.desc()).all()
    results = []

    # Mengambil data rute, kendaraan, dan driver secara batch
    # Menggunakan or {} untuk default ke dict kosong jika fetch_external_service_data mengembalikan None
    routes_map = {r['id']: r for r in (fetch_external_service_data(f'{SERVICE_URLS["ROUTE_SERVICE"]}/api/routes', "routes for API") or []) if isinstance(r, dict) and r.get('id')}
    vehicles_map = {v['id']: v for v in (fetch_external_service_data(f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles', "vehicles for API") or []) if isinstance(v, dict) and v.get('id')}
    drivers_map = {d['id']: d for d in (fetch_external_service_data(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers', "drivers for API") or []) if isinstance(d, dict) and d.get('id')}

    for t in tickets_from_db:
        route_info = routes_map.get(t.route_id, {})
        vehicle_info = vehicles_map.get(t.vehicle_id, {})
        driver_info = drivers_map.get(t.driver_id, {}) # Ini adalah objek driver lengkap, bukan hanya nama

        booked_seats_count = get_booked_seats_count(t.id)
        available_seats = max(0, vehicle_info.get('capacity', 0) - (booked_seats_count if booked_seats_count is not None else 0))
        booked_seats_info_error = booked_seats_count is None

        ticket_dict = t.to_dict()
        ticket_dict.update({
            "vehicle_capacity": vehicle_info.get('capacity', 0),
            "route_origin": route_info.get('origin', 'N/A'),
            "route_destination": route_info.get('destination', 'N/A'),
            "route_duration": route_info.get('duration', 'N/A'),
            "route_distance": route_info.get('distance', 'N/A'),
            "available_seats": available_seats,
            "booked_seats_info_error": booked_seats_info_error,
            # Tambahkan objek driver dan vehicle bersarang.
            # Pastikan selalu ada, bahkan jika data aslinya tidak ditemukan, untuk mencegah UndefinedError.
            "driver": {
                "id": driver_info.get('id'),
                "name": driver_info.get('name', 'N/A'),
                "age": driver_info.get('age'),
                "active": driver_info.get('active')
            } if driver_info else {'name': '-'}, # Default jika driver_info kosong/None
            "vehicle": {
                "id": vehicle_info.get('id'),
                "type": vehicle_info.get('type', 'N/A'),
                "plate": vehicle_info.get('plate', 'N/A'),
                "capacity": vehicle_info.get('capacity')
            } if vehicle_info else {'type': 'N/A', 'plate': 'N/A', 'capacity': 0} # Default jika vehicle_info kosong/None
        })
        results.append(ticket_dict)
    return jsonify(results)

@app.route('/tickets/<int:ticket_id_param>', methods=['GET'])
def get_single_ticket_api(ticket_id_param):
    ticket_obj = db.session.get(Ticket, ticket_id_param)
    if not ticket_obj:
        return jsonify({"error": "Ticket not found"}), 404

    route_info = fetch_external_service_data(f'{SERVICE_URLS["ROUTE_SERVICE"]}/api/routes/{ticket_obj.route_id}', "single route") or {}
    vehicle_info = fetch_external_service_data(f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{ticket_obj.vehicle_id}', "single vehicle") or {}
    driver_info = fetch_external_service_data(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers/{ticket_obj.driver_id}', "single driver") or {}

    booked_seats_count = get_booked_seats_count(ticket_obj.id)
    available_seats = max(0, vehicle_info.get('capacity', 0) - (booked_seats_count if booked_seats_count is not None else 0))
    booked_seats_info_error = booked_seats_count is None

    ticket_dict = ticket_obj.to_dict()
    ticket_dict.update({
        "vehicle_type": vehicle_info.get('type', 'N/A'),
        "vehicle_plate": vehicle_info.get('plate', 'N/A'),
        "vehicle_capacity": vehicle_info.get('capacity', 0),
        "route_origin": route_info.get('origin', 'N/A'),
        "route_destination": route_info.get('destination', 'N/A'),
        "route_duration": route_info.get('duration', 'N/A'),
        "route_distance": route_info.get('distance', 'N/A'),
        "available_seats": available_seats,
        "booked_seats_info_error": booked_seats_info_error,
        # Tambahkan objek driver dan vehicle bersarang.
        "driver": {
            "id": driver_info.get('id'),
            "name": driver_info.get('name', 'N/A'),
            "age": driver_info.get('age'),
            "active": driver_info.get('active')
        } if driver_info else {'name': '-'}, # Default jika driver_info kosong/None
        "vehicle": {
            "id": vehicle_info.get('id'),
            "type": vehicle_info.get('type', 'N/A'),
            "plate": vehicle_info.get('plate', 'N/A'),
            "capacity": vehicle_info.get('capacity')
        } if vehicle_info else {'type': 'N/A', 'plate': 'N/A', 'capacity': 0} # Default jika vehicle_info kosong/None
    })
    return jsonify(ticket_dict)

if __name__ == '__main__':
    with app.app_context():
        # Use inspect to check if the table exists before creating
        inspector = inspect(db.engine)
        if not inspector.has_table(Ticket.__tablename__):
            db.create_all()
            if Ticket.query.count() == 0:
                initial_tickets = [
                    Ticket(route_id=1, vehicle_id=1, driver_id=4, price=120000, departure_time=datetime.datetime(2025, 6, 24, 18, 47)),
                    Ticket(route_id=2, vehicle_id=2, driver_id=3, price=250000, departure_time=datetime.datetime(2025, 7, 10, 9, 0)),
                    Ticket(route_id=3, vehicle_id=1, driver_id=1, price=100000, departure_time=datetime.datetime(2025, 6, 30, 14, 30)),
                ]
                db.session.bulk_save_objects(initial_tickets)
                db.session.commit()
                print("Initial tickets seeded for TicketService.")
        else:
            print("Database table 'ticket' already exists. Skipping creation.")
    app.run(port=5003, debug=True)