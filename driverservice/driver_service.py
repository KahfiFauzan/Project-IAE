import os
import datetime
import logging
import requests # Though not used in this service, good to keep if inter-service calls were added
from flask import Flask, render_template, request, jsonify, redirect, flash, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect # For database migration check

# --- Logging Configuration ---
logger = logging.getLogger('DriverService')
logger.setLevel(logging.INFO)

stream_handler = logging.StreamHandler()
file_handler = logging.FileHandler('driver_service.log')

formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
stream_handler.setFormatter(formatter)
file_handler.setFormatter(formatter)

logger.addHandler(stream_handler)
logger.addHandler(file_handler)

# --- Flask App Initialization ---
app = Flask(__name__)
# Get secret key from environment variable, fallback to a strong development key
app.secret_key = os.getenv('DRIVER_SERVICE_SECRET_KEY', 'a_very_secret_and_random_key_for_dev_driverservice_12345')

# --- Database Configuration ---
base_dir = os.path.abspath(os.path.dirname(__file__))
db_folder = os.path.join(base_dir, 'databases')
os.makedirs(db_folder, exist_ok=True) # Ensure the 'databases' directory exists

db_path = os.path.join(db_folder, 'drivers.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False # Disable Flask-SQLAlchemy event system

db = SQLAlchemy(app)

# --- SQLAlchemy Model ---
class Driver(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    active = db.Column(db.Boolean, default=True)

    def __repr__(self):
        return f'<Driver {self.id}: {self.name}>'

    def to_dict(self):
        """Converts a Driver object to a dictionary for JSON serialization."""
        return {
            'id': self.id,
            'name': self.name,
            'age': self.age,
            'active': self.active
        }

# --- Context Processor ---
@app.context_processor
def inject_current_year():
    """Injects the current year into all templates."""
    return {'current_year': datetime.date.today().year}

# --- Routes for UI (Web Pages) ---
@app.route('/')
def show_drivers_page():
    """Renders the driver management page with a list of all drivers."""
    drivers = Driver.query.order_by(Driver.name).all()
    logger.info(f"UI: Displaying {len(drivers)} drivers.")
    return render_template('driver.html', drivers=drivers, title="Manajemen Driver")

@app.route('/add-driver', methods=['POST'])
def add_driver():
    """Handles adding a new driver from the UI form."""
    name = request.form.get('name', '').strip()
    age_str = request.form.get('age')
    active = request.form.get('active') == 'on' # Checkbox value 'on' if checked

    if not name or not age_str:
        flash('Nama dan umur driver harus diisi.', 'danger')
        logger.warning("Attempt to add driver with missing name or age.")
        return redirect(url_for('show_drivers_page'))

    try:
        age = int(age_str)
        if not (18 <= age <= 70):
            flash('Umur driver harus valid (antara 18 dan 70 tahun).', 'warning')
            logger.warning(f"Attempt to add driver with invalid age: {age}")
            return redirect(url_for('show_drivers_page'))
    except ValueError:
        flash('Umur harus berupa angka.', 'danger')
        logger.error(f"Attempt to add driver with non-integer age: '{age_str}'")
        return redirect(url_for('show_drivers_page'))

    try:
        new_driver = Driver(name=name, age=age, active=active)
        db.session.add(new_driver)
        db.session.commit()
        flash(f"Driver '{name}' berhasil ditambahkan.", 'success')
        logger.info(f"New driver added: ID={new_driver.id}, Name='{name}'.")
    except Exception as e:
        db.session.rollback()
        logger.exception(f"Error adding driver '{name}': {e}") # Log with traceback
        flash("Gagal menambahkan driver karena kesalahan internal. Cek log server.", 'danger')
    return redirect(url_for('show_drivers_page'))

@app.route('/edit-driver/<int:driver_id>', methods=['GET', 'POST'])
def edit_driver(driver_id):
    """Renders and handles the form for editing an existing driver."""
    driver_to_edit = db.session.get(Driver, driver_id)
    if not driver_to_edit:
        flash("Driver tidak ditemukan.", "danger")
        logger.warning(f"Attempt to edit non-existent driver with ID: {driver_id}")
        return redirect(url_for('show_drivers_page'))

    if request.method == 'POST':
        new_name = request.form.get('name', '').strip()
        new_age_str = request.form.get('age')
        # Checkbox: if 'active' is present in form, it's 'on', otherwise it's not checked
        new_active = ('active' in request.form)

        form_error = False

        if not new_name or not new_age_str:
            flash('Nama dan umur harus diisi saat mengedit.', 'danger')
            form_error = True
            logger.warning(f"Missing fields during edit for driver {driver_id}.")
        else:
            try:
                new_age = int(new_age_str)
                if not (18 <= new_age <= 70):
                    flash('Umur driver harus valid (antara 18 dan 70 tahun).', 'warning')
                    form_error = True
                    logger.warning(f"Invalid age during edit for driver {driver_id}: {new_age}")
            except ValueError:
                flash('Umur harus berupa angka.', 'danger')
                form_error = True
                logger.error(f"Non-integer age during edit for driver {driver_id}: '{new_age_str}'")

        if not form_error:
            driver_to_edit.name = new_name
            driver_to_edit.age = new_age
            driver_to_edit.active = new_active
            try:
                db.session.commit()
                flash(f"Driver #{driver_id} ('{new_name}') berhasil diperbarui.", "success")
                logger.info(f"Driver {driver_id} updated: Name='{new_name}', Age={new_age}, Active={new_active}.")
                return redirect(url_for('show_drivers_page'))
            except Exception as e:
                db.session.rollback()
                logger.exception(f"Error updating driver {driver_id}: {e}")
                flash("Gagal memperbarui driver.", "danger")

        # If there was a form error, re-render the edit page with submitted data
        # This preserves user input in case of validation errors
        driver_data_for_form = {
            'id': driver_id,
            'name': new_name if new_name else driver_to_edit.name, # Use submitted name if available
            'age': int(new_age_str) if new_age_str and new_age_str.isdigit() else driver_to_edit.age,
            'active': new_active # Use submitted active status
        }
        return render_template('edit_driver.html', driver=driver_data_for_form, title=f"Edit Driver #{driver_id}")

    # For GET request, render with existing driver data
    return render_template('edit_driver.html', driver=driver_to_edit, title=f"Edit Driver #{driver_to_edit.id}")

@app.route('/delete-driver/<int:driver_id>', methods=['POST'])
def delete_driver(driver_id):
    """Handles deleting a driver."""
    driver_to_delete = db.session.get(Driver, driver_id)
    if not driver_to_delete:
        flash("Driver tidak ditemukan untuk dihapus.", "warning")
        logger.warning(f"Attempt to delete non-existent driver with ID: {driver_id}")
    else:
        try:
            # Before deleting, check if this driver is assigned to any active tickets
            # This requires inter-service communication. Assuming TicketService has an API.
            # You might want to implement a check here against TicketService
            # Example (pseudo-code, you'd need to implement this in TicketService first):
            # ticket_service_url = os.getenv('TICKET_SERVICE_URL', 'http://ticket-service:5003')
            # resp = requests.get(f'{ticket_service_url}/api/tickets?driver_id={driver_id}&active=true')
            # if resp.status_code == 200 and resp.json():
            #    flash(f"Driver '{driver_to_delete.name}' tidak dapat dihapus karena masih terhubung dengan tiket aktif.", "danger")
            #    logger.warning(f"Driver {driver_id} cannot be deleted due to active tickets.")
            #    return redirect(url_for('show_drivers_page'))

            db.session.delete(driver_to_delete)
            db.session.commit()
            flash(f"Driver #{driver_id} ('{driver_to_delete.name}') berhasil dihapus.", "success")
            logger.info(f"Driver {driver_id} deleted: Name='{driver_to_delete.name}'.")
        except Exception as e:
            db.session.rollback()
            logger.exception(f"Error deleting driver {driver_id}: {e}")
            flash(f"Gagal menghapus driver #{driver_id}. Mungkin masih terkait dengan data tiket atau masalah internal.", "danger")
    return redirect(url_for('show_drivers_page'))

# --- API Endpoints ---
@app.route('/api/drivers', methods=['GET'])
def api_get_drivers():
    """
    API endpoint to retrieve a list of drivers.
    Supports filtering by 'active' status (e.g., /api/drivers?active=true).
    """
    active_only_str = request.args.get('active', default=None)
    query = Driver.query

    if active_only_str is not None:
        if active_only_str.lower() == 'true':
            query = query.filter_by(active=True)
        elif active_only_str.lower() == 'false':
            query = query.filter_by(active=False)
        else:
            logger.warning(f"API: Invalid 'active' filter value: '{active_only_str}'. Ignoring filter.")
            # Optionally, return 400 Bad Request here for invalid filter values

    drivers = query.order_by(Driver.name).all()
    logger.info(f"API: Returning {len(drivers)} drivers (active_only={active_only_str}).")
    return jsonify([d.to_dict() for d in drivers])

@app.route('/api/drivers/<int:driver_id>', methods=['GET'])
def api_get_driver(driver_id):
    """API endpoint to retrieve a single driver by ID."""
    driver = db.session.get(Driver, driver_id)
    if driver:
        logger.info(f"API: Returning driver {driver_id}.")
        return jsonify(driver.to_dict())
    logger.info(f"API: Driver {driver_id} not found.")
    return jsonify({'error': 'Driver not found'}), 404

# --- Database Migration and Seeding ---
def migrate_database():
    """Creates database tables if they don't exist."""
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if not inspector.has_table(Driver.__tablename__):
                db.create_all()
                logger.info("Database tables created for DriverService.")
            else:
                logger.info("Database tables already exist for DriverService. Skipping creation.")
        except Exception as e:
            logger.exception(f"Error during database migration for DriverService: {e}")

def seed_initial_drivers():
    """Seeds initial driver data if the database table is empty."""
    with app.app_context(): # Ensure we are in application context for DB operations
        if Driver.query.count() == 0:
            initial_drivers = [
                Driver(name='Rudi Hartono', age=35, active=True),
                Driver(name='Agus Salim', age=42, active=False),
                Driver(name='Siti Aminah', age=29, active=True),
                Driver(name='Budi Santoso', age=38, active=True)
            ]
            db.session.bulk_save_objects(initial_drivers)
            db.session.commit()
            logger.info("Initial drivers seeded for DriverService.")
        else:
            logger.info("Driver database already has data. Skipping initial seeding.")

# --- Main Execution ---
if __name__ == '__main__':
    # Ensure database is set up and seeded before running the app
    with app.app_context():
        migrate_database()
        seed_initial_drivers()
    app.run(port=5004, debug=True, use_reloader=True, host='0.0.0.0') # Listen on all interfaces for Docker