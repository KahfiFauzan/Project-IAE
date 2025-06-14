import os
import datetime
import random
import string
import requests
import json
import logging
from functools import lru_cache
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect

# Basic logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('payment_service.log')
    ]
)

logger = logging.getLogger('PaymentService')

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY_PAYMENT', 'b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4')
# Database configuration
base_dir = os.path.abspath(os.path.dirname(__file__))
db_folder = os.path.join(base_dir, 'databases')
os.makedirs(db_folder, exist_ok=True)
db_path = os.path.join(db_folder, 'payments.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# URLs for other Microservices
SERVICE_URLS = {
    'BOOKING_SERVICE': os.getenv('BOOKING_SERVICE_URL', 'http://localhost:5001'),
    'TICKET_SERVICE': os.getenv('TICKET_SERVICE_URL', 'http://localhost:5003'),
    'DRIVER_SERVICE': os.getenv('DRIVER_SERVICE_URL', 'http://localhost:5004'),
    'VEHICLE_SERVICE': os.getenv('VEHICLE_SERVICE_URL', 'http://localhost:5008'),
    'ROUTE_SERVICE': os.getenv('ROUTE_SERVICE_URL', 'http://localhost:5005')
}

# SQLAlchemy Model
class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, nullable=False, unique=True)
    amount = db.Column(db.Integer, nullable=False)
    payment_status = db.Column(db.String(20), default='pending', nullable=False)
    payment_code_used = db.Column(db.String(10), nullable=True)
    transaction_id = db.Column(db.String(50), unique=True, nullable=True)
    customer_name = db.Column(db.String(100), nullable=True)
    route_info = db.Column(db.String(255), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.now)

    def __repr__(self):
        return f'<Payment {self.id} for Booking {self.booking_id} Status: {self.payment_status}>'

    def to_dict(self):
        return {
            'id': self.id,
            'booking_id': self.booking_id,
            'amount': self.amount,
            'payment_status': self.payment_status,
            'payment_code_used': self.payment_code_used,
            'transaction_id': self.transaction_id,
            'customer_name': self.customer_name,
            'route_info': self.route_info,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

@lru_cache(maxsize=128)
def fetch_external_service_data(url, service_name, timeout=5):
    try:
        logger.info(f"PaymentService: Fetching {service_name} from {url}...")
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        logger.info(f"PaymentService: Successfully fetched {service_name} from {url}")
        return data
    except requests.exceptions.Timeout:
        logger.error(f"PaymentService: Timeout fetching {service_name} from {url}")
        return None
    except requests.exceptions.ConnectionError as ce:
        logger.error(f"PaymentService: Connection error fetching {service_name} from {url}: {ce}")
        return None
    except requests.exceptions.HTTPError as http_err:
        logger.error(f"PaymentService: HTTP error fetching {service_name} from {url}: {http_err.response.status_code} - {http_err.response.text}")
        return None
    except json.JSONDecodeError as jde:
        logger.error(f"PaymentService: JSON decode error fetching {service_name} from {url}: {jde}. Response text: {resp.text if 'resp' in locals() else 'N/A'}")
        return None
    except Exception as e:
        logger.error(f"PaymentService: Unexpected error fetching {service_name} from {url}: {str(e)}", exc_info=True)
        return None

def get_formatted_route_info(booking_details):
    route_info = 'N/A'
    if booking_details and isinstance(booking_details, dict):
        ticket_id = booking_details.get('ticket_id')
        if ticket_id:
            ticket_details = fetch_external_service_data(
                f'{SERVICE_URLS["TICKET_SERVICE"]}/tickets/{ticket_id}',
                "ticket details for route info extraction"
            )
            if ticket_details and isinstance(ticket_details, dict):
                route_id = ticket_details.get('route_id')
                if route_id:
                    route_data = fetch_external_service_data(
                        f'{SERVICE_URLS["ROUTE_SERVICE"]}/routes/{route_id}',
                        "route data for formatting"
                    )
                    if route_data and isinstance(route_data, dict):
                        origin = route_data.get('origin', 'N/A')
                        destination = route_data.get('destination', 'N/A')
                        route_info = f"{origin} - {destination}"
                    else:
                        route_info = ticket_details.get('route_destination', 'N/A')
    return route_info

def update_booking_status_in_bookingservice(booking_id, status):
    url = f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/{booking_id}/update_status'
    payload = {'status': status}
    try:
        logger.info(f"PaymentService: Sending status update for booking {booking_id} to '{status}' at {url}...")
        resp = requests.post(url, json=payload, timeout=5)
        resp.raise_for_status()
        logger.info(f"PaymentService: Successfully updated booking {booking_id} status to '{status}' in BookingService.")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"PaymentService: Failed to update booking status for {booking_id} in BookingService: {e}", exc_info=True)
        return False

@app.context_processor
def inject_current_year():
    return {'current_year': datetime.date.today().year}

def enrich_payment_data(payments_list):
    enriched_payments = []
    all_drivers = fetch_external_service_data(f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers', "all drivers data") or []
    all_vehicles = fetch_external_service_data(f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles', "all vehicles data") or []
    all_routes = fetch_external_service_data(f'{SERVICE_URLS["ROUTE_SERVICE"]}/api/routes', "all routes data") or []

    driver_names_dict = {d.get('id'): d.get('name', 'N/A') for d in all_drivers if isinstance(d, dict) and d.get('id') is not None}
    vehicle_info_dict = {v.get('id'): v for v in all_vehicles if isinstance(v, dict) and v.get('id') is not None}
    routes_dict = {r.get('id'): r for r in all_routes if isinstance(r, dict) and r.get('id') is not None}

    for payment in payments_list:
        payment.display_route = 'Tidak tersedia'
        payment.display_departure_time = 'Tidak tersedia'
        payment.display_driver_name = 'Tidak tersedia'
        payment.display_vehicle_plate = 'Tidak tersedia'
        payment.display_route_duration = 'N/A'
        payment.display_route_distance = 'N/A'

        booking_details = fetch_external_service_data(
            f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/{payment.booking_id}',
            f"booking details for payment ID {payment.id}"
        )

        if booking_details and isinstance(booking_details, dict):
            ticket_id = booking_details.get('ticket_id')
            ticket_details = fetch_external_service_data(
                f'{SERVICE_URLS["TICKET_SERVICE"]}/tickets/{ticket_id}',
                f"ticket details for booking {payment.booking_id}"
            )

            if ticket_details and isinstance(ticket_details, dict):
                route_id = ticket_details.get('route_id')
                route_data = routes_dict.get(route_id)

                if route_data:
                    origin = route_data.get('origin', 'N/A')
                    destination = route_data.get('destination', 'N/A')
                    payment.display_route = f"{origin} - {destination}" if origin != 'N/A' and origin else f"{destination}"
                    payment.display_route_duration = route_data.get('duration', 'N/A')
                    payment.display_route_distance = route_data.get('distance', 'N/A')
                else:
                    payment.display_route = ticket_details.get('route_destination', 'N/A')
                    logger.warning(f"PaymentService: Route data not found for route_id {route_id}. Falling back to ticket destination.")

                if ticket_details.get('departure_time'):
                    try:
                        dt_obj = datetime.datetime.fromisoformat(ticket_details['departure_time'])
                        payment.display_departure_time = dt_obj.strftime('%d %B %Y, %H:%M')
                    except ValueError:
                        payment.display_departure_time = 'Invalid Time Format'
                        logger.error(f"PaymentService: Invalid departure_time format from TicketService: {ticket_details.get('departure_time')}")

                driver_id = ticket_details.get('driver_id')
                payment.display_driver_name = driver_names_dict.get(driver_id, 'N/A')
                if payment.display_driver_name == 'N/A' and driver_id:
                    logger.warning(f"PaymentService: Driver name not found for driver_id {driver_id}. Check DriverService data.")

                vehicle_id = ticket_details.get('vehicle_id')
                vehicle_data = vehicle_info_dict.get(vehicle_id)
                if vehicle_data:
                    payment.display_vehicle_plate = f"{vehicle_data.get('type', 'N/A')} ({vehicle_data.get('plate', 'N/A')})"
                else:
                    payment.display_vehicle_plate = 'N/A'
                    logger.warning(f"PaymentService: Vehicle data not found for vehicle_id {vehicle_id}. Displaying N/A.")
            else:
                logger.warning(f"PaymentService: Could not fetch ticket details for booking {payment.booking_id}. Displaying N/A for related fields.")
        else:
            logger.warning(f"PaymentService: Could not fetch booking details for payment {payment.id}. Displaying N/A for related fields.")

        enriched_payments.append(payment)
    return enriched_payments

@app.route('/')
def index():
    success_message = session.pop('payment_success_message', None)
    status_filter = request.args.get('status_filter', 'all')

    query = Payment.query
    if status_filter and status_filter != 'all':
        query = query.filter_by(payment_status=status_filter)

    payments_data = query.order_by(Payment.created_at.desc()).all()
    enriched_payments = enrich_payment_data(payments_data)

    return render_template('payment_status.html',
                           payments=enriched_payments,
                           title="Riwayat & Status Pembayaran",
                           success_message=success_message,
                           current_filter=status_filter)

@app.route('/start_payment/<int:booking_id>', methods=['GET'])
def start_payment(booking_id):
    booking = fetch_external_service_data(f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/{booking_id}', "booking detail")
    if not booking or not isinstance(booking, dict):
        flash(f"Booking #{booking_id} tidak ditemukan atau layanan booking error.", 'danger')
        return redirect(url_for('index'))

    existing_payment = Payment.query.filter_by(booking_id=booking_id).first()

    if booking.get('payment_status') == 'paid':
        formatted_route = get_formatted_route_info(booking)

        if not existing_payment:
            new_payment = Payment(
                booking_id=booking_id,
                amount=booking.get('total_price'),
                payment_status='completed',
                payment_code_used=booking.get('payment_code'),
                customer_name=booking.get('customer_name'),
                route_info=formatted_route,
                paid_at=datetime.datetime.now()
            )
            db.session.add(new_payment)
            db.session.commit()
            logger.info(f"PaymentService: Created payment record for already paid booking {booking_id}.")
        elif existing_payment.payment_status != 'completed':
            existing_payment.payment_status = 'completed'
            existing_payment.paid_at = datetime.datetime.now()
            existing_payment.route_info = formatted_route
            db.session.commit()
            logger.info(f"PaymentService: Updated existing payment record for booking {booking_id} to completed.")
        flash(f"Pembayaran untuk Booking #{booking_id} sudah lunas.", 'info')
        return redirect(url_for('index'))

    if booking.get('payment_status') == 'cancelled':
        flash(f"Booking #{booking_id} sudah dibatalkan dan tidak bisa dibayar.", 'warning')
        return redirect(url_for('index'))

    return redirect(url_for('pay', booking_id=booking_id))

@app.route('/pay/<int:booking_id>', methods=['GET', 'POST'])
def pay(booking_id):
    try:
        # Fetch booking data with fallback to handle partial failures
        booking_data_from_service = fetch_external_service_data(
            f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/{booking_id}',
            f"booking detail for payment form {booking_id}"
        )
        if not booking_data_from_service or not isinstance(booking_data_from_service, dict):
            flash(f"Detail Booking #{booking_id} tidak ditemukan atau ada masalah dengan layanan booking.", 'danger')
            return redirect(url_for('index'))

        # Check payment status
        if booking_data_from_service.get('payment_status') in ['paid', 'cancelled']:
            status_msg = "lunas" if booking_data_from_service.get('payment_status') == 'paid' else "dibatalkan dan tidak bisa dibayar"
            flash(f"Booking #{booking_id} sudah {status_msg}.", 'info' if status_msg == "lunas" else 'warning')
            return redirect(url_for('index'))

        payment_code_from_booking = booking_data_from_service.get('payment_code')
        if not payment_code_from_booking:
            flash("Kode pembayaran untuk booking ini tidak ditemukan di data booking.", 'danger')
            return redirect(url_for('index'))

        # Prepare display info with fallback values
        display_info = {
            'route_info': get_formatted_route_info(booking_data_from_service),
            'departure_time': "Tidak tersedia",
            'driver_name': "Tidak tersedia",
            'vehicle_plate': "Tidak tersedia"
        }

        ticket_details = fetch_external_service_data(
            f'{SERVICE_URLS["TICKET_SERVICE"]}/tickets/{booking_data_from_service.get("ticket_id")}',
            "ticket details for payment confirmation"
        )

        if ticket_details and isinstance(ticket_details, dict):
            if ticket_details.get('departure_time'):
                try:
                    dt_obj = datetime.datetime.fromisoformat(ticket_details['departure_time'])
                    display_info['departure_time'] = dt_obj.strftime('%d %B %Y, %H:%M')
                except ValueError:
                    display_info['departure_time'] = 'Invalid Time Format'

            route_data = fetch_external_service_data(
                f'{SERVICE_URLS["ROUTE_SERVICE"]}/routes/{ticket_details.get("route_id")}', "route data"
            )
            if route_data and isinstance(route_data, dict):
                origin = route_data.get('origin', 'N/A')
                destination = route_data.get('destination', 'N/A')
                display_info['route_info'] = f"{origin} - {destination}"
            else:
                display_info['route_info'] = f"{ticket_details.get('route_destination', 'N/A')}"

            driver_data = fetch_external_service_data(
                f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers/{ticket_details.get("driver_id")}', "driver data"
            )
            if driver_data and isinstance(driver_data, dict):
                display_info['driver_name'] = driver_data.get('name', 'N/A')

            vehicle_data = fetch_external_service_data(
                f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{ticket_details.get("vehicle_id")}', "vehicle data"
            )
            if vehicle_data and isinstance(vehicle_data, dict):
                display_info['vehicle_plate'] = f"{vehicle_data.get('type', 'N/A')} ({vehicle_data.get('plate', 'N/A')})"
            else:
                display_info['vehicle_plate'] = 'N/A'

        if request.method == 'POST':
            entered_payment_code = request.form.get('payment_code', '').strip()

            if entered_payment_code.upper() != payment_code_from_booking.upper():
                flash("Kode pembayaran salah.", 'danger')
                return render_template('payment_confirm.html',
                                       booking_data=booking_data_from_service,
                                       title=f"Konfirmasi Pembayaran Booking #{booking_data_from_service.get('id')}",
                                       payment_code_to_display=payment_code_from_booking,
                                       error="Kode pembayaran yang Anda masukkan salah.",
                                       **display_info)

            payment_to_process = Payment.query.filter_by(booking_id=booking_data_from_service.get('id')).first()
            if not payment_to_process:
                payment_to_process = Payment(booking_id=booking_data_from_service.get('id'))
                db.session.add(payment_to_process)

            payment_to_process.amount = booking_data_from_service.get('total_price')
            payment_to_process.payment_status = 'completed'
            payment_to_process.payment_code_used = payment_code_from_booking
            payment_to_process.customer_name = booking_data_from_service.get('customer_name')
            payment_to_process.route_info = display_info['route_info']
            payment_to_process.paid_at = datetime.datetime.now()

            try:
                if update_booking_status_in_bookingservice(booking_data_from_service.get("id"), 'paid'):
                    db.session.commit()
                    session['payment_success_message'] = f"Pembayaran untuk booking #{booking_data_from_service.get('id')} berhasil!"
                    logger.info(f"PaymentService: Payment for booking {booking_data_from_service.get('id')} processed successfully and synced with BookingService.")
                    return redirect(url_for('index'))
                else:
                    db.session.rollback()
                    flash("Gagal mengupdate status booking di layanan booking. Pembayaran dibatalkan.", 'danger')
                    logger.error(f"PaymentService: Failed to update booking status for booking {booking_data_from_service.get('id')} in BookingService.")
            except Exception as e_db:
                db.session.rollback()
                logger.error(f"PaymentService: Database error while saving payment for booking {booking_data_from_service.get('id')}: {e_db}", exc_info=True)
                flash("Terjadi kesalahan internal saat menyimpan pembayaran.", 'danger')

            return render_template('payment_confirm.html',
                                   booking_data=booking_data_from_service,
                                   title=f"Konfirmasi Pembayaran Booking #{booking_data_from_service.get('id')}",
                                   payment_code_to_display=payment_code_from_booking,
                                   **display_info)

        return render_template('payment_confirm.html',
                               booking_data=booking_data_from_service,
                               title=f"Konfirmasi Pembayaran Booking #{booking_data_from_service.get('id')}",
                               payment_code_to_display=payment_code_from_booking,
                               **display_info)

    except Exception as e:
        logger.error(f"Error in payment process for booking {booking_id}: {str(e)}", exc_info=True)
        flash("Terjadi kesalahan saat memuat halaman pembayaran. Silakan coba lagi.", 'danger')
        return redirect(url_for('index'))

@app.route('/edit-payment-status/<int:payment_id>', methods=['GET', 'POST'])
def edit_payment_status(payment_id):
    payment_to_edit = db.session.get(Payment, payment_id)
    if not payment_to_edit:
        flash("Data pembayaran tidak ditemukan.", "danger")
        return redirect(url_for('index'))

    booking_details = fetch_external_service_data(
        f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/{payment_to_edit.booking_id}', 
        "booking detail for edit payment status"
    )
    
    display_info = {
        'route_info': 'N/A',
        'departure_time': 'N/A',
        'driver_name': 'N/A',
        'vehicle_plate': 'N/A'
    }

    if booking_details and isinstance(booking_details, dict):
        ticket_details = fetch_external_service_data(
            f'{SERVICE_URLS["TICKET_SERVICE"]}/tickets/{booking_details.get("ticket_id")}', 
            f"ticket details for booking {payment_to_edit.booking_id}"
        )
        
        if ticket_details and isinstance(ticket_details, dict):
            route_data = fetch_external_service_data(
                f'{SERVICE_URLS["ROUTE_SERVICE"]}/routes/{ticket_details.get("route_id")}', 
                "route data"
            )
            if route_data and isinstance(route_data, dict):
                origin = route_data.get('origin', 'N/A')
                destination = route_data.get('destination', 'N/A')
                display_info['route_info'] = f"{origin} - {destination}"
            else:
                display_info['route_info'] = ticket_details.get('route_destination', 'N/A')
            
            if ticket_details.get('departure_time'):
                try:
                    dt_obj = datetime.datetime.fromisoformat(ticket_details['departure_time'])
                    display_info['departure_time'] = dt_obj.strftime('%d %B %Y, %H:%M')
                except ValueError:
                    display_info['departure_time'] = 'Invalid Time Format'

            driver_data = fetch_external_service_data(
                f'{SERVICE_URLS["DRIVER_SERVICE"]}/api/drivers/{ticket_details.get("driver_id")}', 
                "driver data"
            )
            if driver_data and isinstance(driver_data, dict):
                display_info['driver_name'] = driver_data.get('name', 'N/A')

            vehicle_data = fetch_external_service_data(
                f'{SERVICE_URLS["VEHICLE_SERVICE"]}/api/vehicles/{ticket_details.get("vehicle_id")}', 
                "vehicle data"
            )
            if vehicle_data and isinstance(vehicle_data, dict):
                display_info['vehicle_plate'] = f"{vehicle_data.get('type', 'N/A')} ({vehicle_data.get('plate', 'N/A')})"
            else:
                display_info['vehicle_plate'] = 'N/A'

    if request.method == 'POST':
        new_status = request.form.get('status')
        allowed_statuses = ['pending', 'completed', 'failed', 'refunded', 'cancelled_by_admin']
        if new_status not in allowed_statuses:
            flash(f"Status pembayaran '{new_status}' tidak valid.", "danger")
        else:
            try:
                new_booking_service_status = 'unpaid'
                if new_status == 'completed':
                    new_booking_service_status = 'paid'
                elif new_status == 'cancelled_by_admin':
                    new_booking_service_status = 'cancelled'

                if booking_details and booking_details.get('payment_status') != new_booking_service_status:
                    if not update_booking_status_in_bookingservice(payment_to_edit.booking_id, new_booking_service_status):
                        flash(f"Gagal mengupdate status di layanan booking. Perubahan status pembayaran tidak disimpan.", "danger")
                        return render_template('edit_payment_status.html', payment=payment_to_edit, booking=booking_details, title=f"Edit Status Payment #{payment_id}", **display_info)

                payment_to_edit.payment_status = new_status
                payment_to_edit.paid_at = datetime.datetime.now() if new_status == 'completed' else None
                payment_to_edit.route_info = get_formatted_route_info(booking_details)
                db.session.commit()
                flash(f"Status Payment ID #{payment_id} (Booking #{payment_to_edit.booking_id}) diubah menjadi '{new_status}'.", "success")
                return redirect(url_for('index'))
            except Exception as e_db:
                db.session.rollback()
                logging.error(f"PaymentService: Failed to save payment status change for payment {payment_id}: {e_db}", exc_info=True)
                flash(f"Gagal menyimpan perubahan status pembayaran: {e_db}", "danger")
        
        return render_template('edit_payment_status.html',
                               payment=payment_to_edit,
                               booking=booking_details,
                               title=f"Edit Status Payment #{payment_id}",
                               **display_info)

    return render_template('edit_payment_status.html',
                           payment=payment_to_edit,
                           booking=booking_details,
                           title=f"Edit Status Payment #{payment_id}",
                           **display_info)

# --- API Endpoints ---
@app.route('/api/payments', methods=['GET'])
def get_payments_api():
    payments = Payment.query.order_by(Payment.created_at.desc()).all()
    return jsonify([p.to_dict() for p in payments])

@app.route('/api/payments', methods=['POST'])
def create_payment_api():
    try:
        logger.info(f"PaymentService: Received payment request from {request.remote_addr}")
        data = request.get_json()
        logger.info(f"PaymentService: Received payment data: {data}")

        if not data:
            logger.error("PaymentService: No data received in request")
            return jsonify({'success': False, 'error': 'No data received'}), 400

        booking_id = data.get('booking_id')
        payment_code_provided = data.get('payment_code_used')
        amount = data.get('amount')

        if not all([booking_id, payment_code_provided, amount]):
            logger.error("PaymentService: Missing required fields in request")
            return jsonify({'success': False, 'error': 'Missing required fields (booking_id, payment_code_used, amount)'}), 400

        try:
            amount = int(amount)
            if amount <= 0:
                logger.error(f"PaymentService: Invalid amount: {amount}")
                return jsonify({'success': False, 'error': 'Invalid amount'}), 400
        except ValueError:
            logger.error(f"PaymentService: Amount is not a valid number: {amount}")
            return jsonify({'success': False, 'error': 'Amount must be a positive number'}), 400

        booking_details = fetch_external_service_data(
            f'{SERVICE_URLS["PAYMENT_SERVICE"]}/api/bookings/{booking_id}',
            f"booking details for payment creation API {booking_id}"
        )
        if not booking_details or not isinstance(booking_details, dict):
            logger.error(f"PaymentService: Booking {booking_id} not found or invalid data from BookingService.")
            return jsonify({'success': False, 'error': 'Booking not found or invalid data from BookingService.'}), 404

        if booking_details.get('payment_code') != payment_code_provided:
            logger.error(f"PaymentService: Mismatch payment code for booking {booking_id}. Provided: {payment_code_provided}, Expected: {booking_details.get('payment_code')}")
            return jsonify({'success': False, 'error': 'Invalid payment code provided for this booking.'}), 400

        if booking_details.get('payment_status') == 'paid':
            logger.warning(f"PaymentService: Attempted to process payment for already paid booking {booking_id}")
            return jsonify({'success': False, 'error': 'This booking has already been paid.'}), 400
        if booking_details.get('payment_status') == 'cancelled':
            logger.warning(f"PaymentService: Attempted to process payment for cancelled booking {booking_id}")
            return jsonify({'success': False, 'error': 'This booking has been cancelled.'}), 400
        if booking_details.get('total_price') != amount:
            logger.warning(f"PaymentService: Amount mismatch for booking {booking_id}. Expected {booking_details.get('total_price')}, Got {amount}")
            return jsonify({'success': False, 'error': f'Amount mismatch. Expected {booking_details.get("total_price")}.'}), 400

        route_display_info_for_payment_record = get_formatted_route_info(booking_details)
        transaction_id = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))

        payment = Payment(
            booking_id=booking_id,
            amount=amount,
            payment_status='completed',
            payment_code_used=payment_code_provided,
            transaction_id=transaction_id,
            paid_at=datetime.datetime.now(),
            customer_name=booking_details.get('customer_name'),
            route_info=route_display_info_for_payment_record
        )
        db.session.add(payment)
        
        if not update_booking_status_in_bookingservice(booking_id, 'paid'):
            db.session.rollback()
            logger.error(f"PaymentService: CRITICAL: Failed to sync booking status for {booking_id} after payment. Payment recorded, but BookingService not updated.")
            return jsonify({'success': False, 'error': 'Payment recorded, but failed to update booking status in BookingService. Please contact support.'}), 500

        db.session.commit()
        logger.info(f"PaymentService: Payment record created for booking {booking_id} with ID: {payment.id}")

        return jsonify({
            'success': True,
            'payment_id': payment.id,
            'transaction_id': transaction_id,
            'booking_id': booking_id,
            'status': 'completed'
        }), 200

    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        logging.error(f"PaymentService: Error processing payment via API: {error_msg}", exc_info=True)
        return jsonify({
            'success': False,
            'error': error_msg,
            'error_type': type(e).__name__
        }), 500

@app.route('/api/payments/<int:payment_id>', methods=['GET'])
def get_single_payment_api(payment_id):
    payment = db.session.get(Payment, payment_id)
    if not payment:
        return jsonify({"error": "Payment record not found"}), 404
    return jsonify(payment.to_dict())

@app.route('/api/payments/process_direct', methods=['POST'])
def process_payment_direct():
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data received'}), 400

        booking_id = data.get('booking_id')
        payment_code_used = data.get('payment_code_used')
        amount = data.get('amount')

        if not all([booking_id, payment_code_used, amount]):
            return jsonify({'success': False, 'error': 'Missing required fields (booking_id, payment_code_used, amount)'}), 400

        try:
            amount = int(amount)
            if amount <= 0:
                return jsonify({'success': False, 'error': 'Invalid amount'}), 400
        except ValueError:
            return jsonify({'success': False, 'error': 'Amount must be a positive number'}), 400

        booking_details = fetch_external_service_data(
            f'{SERVICE_URLS["BOOKING_SERVICE"]}/api/bookings/{booking_id}',
            f"booking details for direct payment {booking_id}"
        )
        if not booking_details or not isinstance(booking_details, dict):
            logger.error(f"PaymentService (direct): Booking {booking_id} not found or invalid data from BookingService.")
            return jsonify({'success': False, 'error': 'Booking not found or invalid data from BookingService.'}), 404

        if booking_details.get('payment_code') != payment_code_used:
            logger.error(f"PaymentService (direct): Mismatch payment code for booking {booking_id}. Provided: {payment_code_used}, Expected: {booking_details.get('payment_code')}")
            return jsonify({'success': False, 'error': 'Invalid payment code provided for this booking.'}), 400

        if booking_details.get('payment_status') == 'paid':
            return jsonify({'success': False, 'error': 'This booking has already been paid.'}), 400
        if booking_details.get('payment_status') == 'cancelled':
            return jsonify({'success': False, 'error': 'This booking has been cancelled.'}), 400
        if booking_details.get('total_price') != amount:
            logger.warning(f"PaymentService (direct): Amount mismatch for booking {booking_id}. Expected {booking_details.get('total_price')}, Got {amount}")
            return jsonify({'success': False, 'error': f'Amount mismatch. Expected {booking_details.get("total_price")}.'}), 400

        transaction_id = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))

        payment_to_process = Payment.query.filter_by(booking_id=booking_id).first()
        if not payment_to_process:
            payment_to_process = Payment(booking_id=booking_id)
            db.session.add(payment_to_process)
        elif payment_to_process.payment_status == 'completed':
            return jsonify({'success': False, 'error': 'Payment for this booking already completed'}), 400

        formatted_route_for_direct_payment = get_formatted_route_info(booking_details)

        payment_to_process.payment_status = 'completed'
        payment_to_process.payment_code_used = payment_code_used
        payment_to_process.amount = amount
        payment_to_process.transaction_id = transaction_id
        payment_to_process.customer_name = booking_details.get('customer_name')
        payment_to_process.route_info = formatted_route_for_direct_payment
        payment_to_process.paid_at = datetime.datetime.now()

        if not update_booking_status_in_bookingservice(booking_id, 'paid'):
            db.session.rollback()
            logger.error(f"PaymentService (direct): CRITICAL: Failed to sync booking status for {booking_id} after direct payment. Payment recorded, but BookingService not updated.")
            return jsonify({'success': False, 'error': 'Payment recorded, but failed to update booking status in BookingService. Please contact support.'}), 500

        db.session.commit()
        logger.info(f"PaymentService (direct): Payment processed successfully for booking {booking_id}. Tx ID: {transaction_id}")

        return jsonify({
            'success': True,
            'payment_id': payment_to_process.id,
            'transaction_id': transaction_id,
            'booking_id': booking_id,
            'status': 'completed'
        }), 200

    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        logging.error(f"PaymentService (direct): Error processing direct payment: {error_msg}", exc_info=True)
        return jsonify({
            'success': False,
            'error': error_msg,
            'error_type': type(e).__name__
        }), 500

def seed_initial_payments():
    pass

def migrate_payment_database():
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if not inspector.has_table(Payment.__tablename__):
                db.create_all()
                print("Payment database tables created.")
            else:
                print("Payment database tables already exist. Skipping creation.")
        except Exception as e:
            print(f"Error during payment database migration: {str(e)}")

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5002))  # Allow port to be set via environment variable
    with app.app_context():
        migrate_payment_database()
        seed_initial_payments()
app.run(port=5002, debug=True, use_reloader=True)