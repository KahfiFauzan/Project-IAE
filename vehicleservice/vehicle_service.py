import os
import datetime
import json
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.types import TypeDecorator, Text
import logging

# Konfigurasi logging dasar
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

app = Flask(__name__)
app.secret_key = '2a3b4c5d6e7f8a9d0e1f2a3b4c5d6e7f8a9d0e1f2a3b4c5d6e7f8a9d0e1f2a3b'

# Konfigurasi Database
base_dir = os.path.abspath(os.path.dirname(__file__))
db_folder = os.path.join(base_dir, 'databases')
os.makedirs(db_folder, exist_ok=True) # Pastikan folder 'databases' ada
db_path = os.path.join(db_folder, 'vehicles.db')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + db_path
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Custom Type for JSON (untuk SQLAlchemy JSON type jika SQLite tidak mendukung native JSON)
class JSONEncodedDict(TypeDecorator):
    impl = Text # Use TEXT for storage

    def process_bind_param(self, value, dialect):
        if value is not None:
            return json.dumps(value)
        return value

    def process_result_value(self, value, dialect):
        if value is not None:
            return json.loads(value)
        return value

# Model SQLAlchemy
class Vehicle(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(50), nullable=False)
    plate = db.Column(db.String(20), nullable=False, unique=True)
    capacity = db.Column(db.Integer, nullable=False)
    seat_layout_definition = db.Column(db.JSON, nullable=True)

    def __repr__(self):
        return f'<Vehicle {self.type} ({self.plate})>'

    def to_dict(self):
        """Mengubah objek Vehicle menjadi dictionary untuk API."""
        return {
            'id': self.id,
            'type': self.type,
            'plate': self.plate,
            'capacity': self.capacity,
            'seat_layout_definition': self.seat_layout_definition
        }

# Context Processor untuk tahun saat ini (footer)
@app.context_processor
def inject_current_year():
    """Menyuntikkan tahun saat ini ke semua template."""
    return {'current_year': datetime.date.today().year}

# --- Route untuk UI (Web Pages) ---
@app.route('/')
def show_vehicles():
    """Menampilkan halaman manajemen kendaraan dengan daftar kendaraan."""
    vehicles = Vehicle.query.order_by(Vehicle.type).all()
    return render_template('vehicle.html', vehicles=vehicles, title="Manajemen Kendaraan")

@app.route('/add-vehicle', methods=['POST'])
def add_vehicle():
    """Menambahkan kendaraan baru ke database."""
    v_type = request.form.get('type', '').strip()
    plate = request.form.get('plate', '').strip().upper()
    capacity_str = request.form.get('capacity')
    seat_layout_json_str = request.form.get('seat_layout_definition', '').strip()

    # Validasi input dasar
    if not all([v_type, plate, capacity_str]):
        flash('Kolom Jenis, Plat, dan Kapasitas harus diisi.', 'danger')
        return redirect(url_for('show_vehicles'))

    try:
        capacity = int(capacity_str)
        if capacity <= 0:
            flash('Kapasitas harus lebih besar dari 0.', 'danger')
            return redirect(url_for('show_vehicles'))
    except ValueError:
        flash('Kapasitas harus berupa angka yang valid.', 'danger')
        return redirect(url_for('show_vehicles'))

    # Validasi JSON seat_layout_definition
    seat_layout_data = None
    if seat_layout_json_str:
        try:
            parsed_layout = json.loads(seat_layout_json_str)
            # Minimal cek struktur dasar JSON
            if not isinstance(parsed_layout, dict) or \
               not all(k in parsed_layout for k in ["rows", "cols_per_row", "total_seats_generated"]):
                flash('Format JSON denah kursi tidak lengkap (butuh "rows", "cols_per_row", "total_seats_generated"). Denah tidak disimpan.', 'warning')
            elif parsed_layout.get("total_seats_generated") != capacity:
                flash(f'Kapasitas ({capacity}) tidak sesuai dengan total_seats_generated ({parsed_layout.get("total_seats_generated")}) dalam denah kursi. Harap perbaiki. Denah tidak disimpan.', 'warning')
            else:
                seat_layout_data = parsed_layout
        except json.JSONDecodeError:
            flash('Format JSON untuk denah kursi tidak valid. Denah tidak disimpan. Biarkan kosong jika tidak ada.', 'warning')
        except Exception as e:
            logging.error(f"Error processing seat layout JSON: {e}")
            flash('Terjadi kesalahan saat memproses denah kursi. Denah tidak disimpan.', 'warning')

    # Cek duplikasi plat nomor
    existing_vehicle_plate = Vehicle.query.filter(Vehicle.plate == plate).first()
    if existing_vehicle_plate:
        flash(f"Kendaraan dengan plat nomor {plate} sudah ada.", 'warning')
        return redirect(url_for('show_vehicles'))

    try:
        new_vehicle = Vehicle(type=v_type, plate=plate, capacity=capacity, seat_layout_definition=seat_layout_data)
        db.session.add(new_vehicle)
        db.session.commit()
        flash(f"Kendaraan {v_type} ({plate}) berhasil ditambahkan.", 'success')
    except Exception as e:
        db.session.rollback()
        logging.error(f"Error adding vehicle: {e}")
        flash("Gagal menambahkan kendaraan karena kesalahan internal. Cek log server.", 'danger')
    return redirect(url_for('show_vehicles'))

@app.route('/edit-vehicle/<int:vehicle_id>', methods=['GET', 'POST'])
def edit_vehicle(vehicle_id):
    """Menampilkan dan memproses form edit kendaraan."""
    vehicle_to_edit = db.session.get(Vehicle, vehicle_id)
    if not vehicle_to_edit:
        flash("Kendaraan tidak ditemukan.", "danger")
        return redirect(url_for('show_vehicles'))

    # Siapkan string JSON untuk ditampilkan di form (jika ada)
    seat_layout_str_for_template = ""
    if vehicle_to_edit.seat_layout_definition:
        try:
            seat_layout_str_for_template = json.dumps(vehicle_to_edit.seat_layout_definition, indent=2)
        except TypeError: # Jika data JSON di DB rusak atau tidak bisa di-serialize
            logging.error(f"TypeError when dumping seat_layout_definition for vehicle {vehicle_id}: {vehicle_to_edit.seat_layout_definition}")
            seat_layout_str_for_template = str(vehicle_to_edit.seat_layout_definition) # Fallback ke string representasi

    if request.method == 'POST':
        new_type = request.form.get('type', '').strip()
        new_plate = request.form.get('plate', '').strip().upper()
        new_capacity_str = request.form.get('capacity')
        new_seat_layout_json_str = request.form.get('seat_layout_definition', '').strip()

        form_has_error = False
        new_capacity = vehicle_to_edit.capacity # Default to current capacity if error
        new_seat_layout_data = vehicle_to_edit.seat_layout_definition # Default to current layout if error
        user_input_seat_layout_str = new_seat_layout_json_str # Keep user input for form repopulation

        if not all([new_type, new_plate, new_capacity_str]):
            flash('Kolom Jenis, Plat, dan Kapasitas harus diisi.', 'danger')
            form_has_error = True
        else:
            try:
                new_capacity = int(new_capacity_str)
                if new_capacity <= 0:
                    flash('Kapasitas harus lebih besar dari 0.', 'danger')
                    form_has_error = True
                # No need to generate default here if JSON is empty, it will be handled by API endpoint or before commit
            except ValueError:
                flash('Kapasitas harus berupa angka yang valid.', 'danger')
                form_has_error = True

        # Validasi JSON denah kursi yang baru dimasukkan (jika diisi)
        if new_seat_layout_json_str:
            try:
                parsed_layout = json.loads(new_seat_layout_json_str)
                if not isinstance(parsed_layout, dict) or \
                   not all(k in parsed_layout for k in ["rows", "cols_per_row", "total_seats_generated"]):
                    flash('JSON denah kursi tidak lengkap (butuh "rows", "cols_per_row", "total_seats_generated"). Perubahan denah diabaikan.', 'warning')
                    # Keep old layout data in new_seat_layout_data
                elif not form_has_error and parsed_layout.get("total_seats_generated") != new_capacity:
                    flash(f'Kapasitas ({new_capacity}) tidak sesuai dengan total_seats_generated ({parsed_layout.get("total_seats_generated")}) dalam denah. Harap perbaiki. Denah tidak disimpan.', 'warning')
                    # Keep old layout data
                else:
                    new_seat_layout_data = parsed_layout
            except json.JSONDecodeError:
                flash('Format JSON denah kursi tidak valid. Perubahan denah diabaikan.', 'warning')
                # Keep old layout data
            except Exception as e:
                logging.error(f"Error processing new seat layout JSON: {e}")
                flash('Terjadi kesalahan saat memproses denah kursi. Perubahan denah diabaikan.', 'warning')
        elif not new_seat_layout_json_str and not form_has_error:
            # If user explicitly cleared the field AND no other form errors, then generate default layout
            new_seat_layout_data = generate_default_seat_layout(new_capacity) if new_capacity > 0 else None


        # Cek duplikasi plat nomor untuk kendaraan lain (saat mengedit)
        if not form_has_error and new_plate != vehicle_to_edit.plate:
            existing_vehicle_plate = Vehicle.query.filter(Vehicle.id != vehicle_id, Vehicle.plate == new_plate).first()
            if existing_vehicle_plate:
                flash(f"Plat nomor {new_plate} sudah digunakan oleh kendaraan lain.", 'warning')
                form_has_error = True

        if not form_has_error:
            vehicle_to_edit.type = new_type
            vehicle_to_edit.plate = new_plate
            vehicle_to_edit.capacity = new_capacity
            vehicle_to_edit.seat_layout_definition = new_seat_layout_data
            try:
                db.session.commit()
                flash(f"Kendaraan #{vehicle_id} berhasil diperbarui.", "success")
                return redirect(url_for('show_vehicles'))
            except Exception as e:
                db.session.rollback()
                logging.error(f"Error updating vehicle: {e}")
                flash("Gagal memperbarui kendaraan karena kesalahan internal. Cek log server.", "danger")

        # Jika ada error form, render ulang halaman edit dengan data yang di-submit
        temp_vehicle_data = {
            'id': vehicle_id,
            'type': new_type,
            'plate': new_plate,
            'capacity': new_capacity,
            'seat_layout_definition': new_seat_layout_data
        }
        return render_template('edit_vehicle.html',
                               vehicle=temp_vehicle_data,
                               title=f"Edit Kendaraan #{vehicle_id}",
                               seat_layout_str_input=user_input_seat_layout_str)

    # Untuk GET request: tampilkan form edit dengan data kendaraan saat ini
    return render_template('edit_vehicle.html',
                           vehicle=vehicle_to_edit,
                           title=f"Edit Kendaraan #{vehicle_to_edit.id}",
                           seat_layout_str_input=seat_layout_str_for_template)


@app.route('/delete-vehicle/<int:vehicle_id>', methods=['POST'])
def delete_vehicle(vehicle_id): # <-- PERBAIKAN: Menerima vehicle_id dari URL
    """Menghapus kendaraan dari database."""
    
    # Baris ini tidak lagi diperlukan karena ID sudah didapat dari parameter fungsi
    # vehicle_id = request.form.get('vehicle_id', type=int) 
    
    vehicle_to_delete = db.session.get(Vehicle, vehicle_id)
    if vehicle_to_delete:
        try:
            db.session.delete(vehicle_to_delete)
            db.session.commit()
            flash(f"Kendaraan #{vehicle_id} ('{vehicle_to_delete.plate}') berhasil dihapus.", "success")
        except Exception as e:
            db.session.rollback()
            logging.error(f"Error deleting vehicle: {e}")
            flash(f"Gagal menghapus kendaraan #{vehicle_id}. Mungkin masih terkait dengan data tiket.", "danger")
    else:
        flash("Kendaraan tidak ditemukan.", "warning")
    return redirect(url_for('show_vehicles'))

# --- API Endpoints ---
@app.route('/api/vehicles', methods=['GET'])
def api_vehicles():
    """Mengembalikan daftar semua kendaraan dalam format JSON."""
    vehicles = Vehicle.query.all()
    # Menggunakan to_dict() method dari model Vehicle
    return jsonify([v.to_dict() for v in vehicles])

@app.route('/api/vehicles/<int:vehicle_id>', methods=['GET'])
def get_vehicle_api(vehicle_id):
    """Mengembalikan detail kendaraan tunggal dalam format JSON."""
    vehicle = db.session.get(Vehicle, vehicle_id)
    if vehicle:
        return jsonify(vehicle.to_dict())
    return jsonify({"error": "Vehicle not found"}), 404

def generate_default_seat_layout(capacity):
    """
    Menggenerate layout kursi default berdasarkan kapasitas.
    Ini adalah fungsi helper baru.
    """
    rows = 0
    cols_per_row_list = []
    gaps_after_col = []
    disabled_seats = []
    total_seats_generated = 0

    if capacity <= 0:
        return {
            "rows": 0, "cols_per_row": [], "gaps_after_col": [],
            "disabled_seats": [], "total_seats_generated": 0,
            "message": "Kapasitas 0, tidak ada layout."
        }

    # Custom layouts for known vehicle types based on typical capacities and user's images
    # Elf/Minibus/HiAce-like layout (gambar 4)
    if capacity <= 15: # General logic for smaller vehicles like Minibus, Elf, HiAce
        if capacity == 10: # HiAce Premio custom layout
            rows = 3
            cols_per_row_list = [2, 4, 4] # Total 10
            gaps_after_col = [1, 2] # Gap setelah col 1 di baris 1 (2 kursi), dan setelah col 2 di baris 2 & 3 (4 kursi)
        elif capacity == 12: # Minibus custom layout
            rows = 3
            cols_per_row_list = [4, 4, 4] # Total 12
            gaps_after_col = [2] # 2-2 configuration
        elif capacity == 16: # Elf Long custom layout
            rows = 4
            cols_per_row_list = [4, 4, 4, 4] # Total 16
            gaps_after_col = [2] # 2-2 configuration
        else: # Generic small vehicle, try to fit 3-4 seats per row
            seats_per_row = 3 if capacity < 10 else 4 # Default to 3 for very small, 4 for others
            rows = (capacity + seats_per_row - 1) // seats_per_row
            remaining_seats = capacity
            for _ in range(rows):
                current_row_seats = min(seats_per_row, remaining_seats)
                cols_per_row_list.append(current_row_seats)
                remaining_seats -= current_row_seats
            gaps_after_col = [1] if seats_per_row == 3 else [2] # Simple gap for 3 or 4 seats per row
        total_seats_generated = sum(cols_per_row_list)
        # Ensure total_seats_generated matches capacity after summing
        if total_seats_generated != capacity:
             logging.warning(f"Default layout generation for capacity {capacity} resulted in {total_seats_generated} seats. Adjusting total_seats_generated to match capacity.")
             total_seats_generated = capacity
             # Re-adjust cols_per_row_list to match exactly if needed, e.g., by adding/removing from last row
             if total_seats_generated > sum(cols_per_row_list):
                 diff = total_seats_generated - sum(cols_per_row_list)
                 if cols_per_row_list: cols_per_row_list[-1] += diff
                 else: cols_per_row_list.append(diff)
             elif total_seats_generated < sum(cols_per_row_list):
                 diff = sum(cols_per_row_list) - total_seats_generated
                 if cols_per_row_list and cols_per_row_list[-1] >= diff: cols_per_row_list[-1] -= diff


    elif capacity > 15: # General logic for larger vehicles like Buses (gambar 3)
        if capacity == 30: # Medium Bus custom layout
            rows = 8 # Total 8 baris (A-H)
            # Disesuaikan dari gambar user: A=1, B-G=4, H=5. Total 1+6*4+5 = 30
            cols_per_row_list = [1, 4, 4, 4, 4, 4, 4, 5]
            gaps_after_col = [2] # Aisle after 2nd seat for 4-seat rows
            total_seats_generated = 30
        elif capacity == 47: # Contoh Bus Besar (gambar 3) - NEW CUSTOM LAYOUT
            rows = 12 # 12 baris (A-L)
            cols_per_row_list = [4] * 11 # 11 baris masing-masing 4 kursi = 44 kursi
            cols_per_row_list.append(3) # Baris terakhir 3 kursi = 47 total
            gaps_after_col = [2] # Umumnya 2-2
            total_seats_generated = 47
        else: # Generic large vehicle, try to fit 4-5 seats per row
            seats_per_row = 4
            rows = (capacity + seats_per_row - 1) // seats_per_row
            remaining_seats = capacity
            for _ in range(rows):
                current_row_seats = min(seats_per_row, remaining_seats)
                cols_per_row_list.append(current_row_seats)
                remaining_seats -= current_row_seats
            gaps_after_col = [2]
            total_seats_generated = sum(cols_per_row_list)
            if total_seats_generated != capacity:
                 diff = total_seats_generated - sum(cols_per_row_list)
                 if cols_per_row_list: cols_per_row_list[-1] += diff
                 else: cols_per_row_list.append(diff)
                 total_seats_generated = sum(cols_per_row_list) # Update sum

    return {
        "rows": rows,
        "cols_per_row": cols_per_row_list,
        "gaps_after_col": gaps_after_col,
        "disabled_seats": disabled_seats,
        "total_seats_generated": total_seats_generated,
        "message": f"Layout default digenerate berdasarkan kapasitas ({capacity}). Definisikan layout spesifik untuk hasil optimal."
    }


@app.route('/api/vehicles/<int:vehicle_id>/seat_layout', methods=['GET'])
def get_vehicle_seat_layout_api(vehicle_id):
    """
    Mengembalikan definisi layout kursi kendaraan dalam format JSON.
    Jika tidak ada layout spesifik, akan digenerate default.
    """
    vehicle = db.session.get(Vehicle, vehicle_id)
    if not vehicle:
        return jsonify({"error": "Vehicle not found"}), 404

    # Jika definisi layout sudah tersimpan di DB dan valid, gunakan itu
    if vehicle.seat_layout_definition and isinstance(vehicle.seat_layout_definition, dict):
        # Validasi sederhana: apakah jumlah kursi di definisi sesuai kapasitas
        if vehicle.seat_layout_definition.get("total_seats_generated") == vehicle.capacity:
            return jsonify(vehicle.seat_layout_definition)
        else:
            logging.warning(f"Vehicle {vehicle.id} ('{vehicle.type}') has inconsistent stored seat_layout (generated: {vehicle.seat_layout_definition.get('total_seats_generated')}, actual capacity: {vehicle.capacity}). Regenerating default layout.")
            # Jika tidak konsisten, generate ulang default
            return jsonify(generate_default_seat_layout(vehicle.capacity))
    else:
        # Jika tidak ada definisi layout tersimpan, generate default
        return jsonify(generate_default_seat_layout(vehicle.capacity))

# --- Database Seeding ---
def seed_initial_vehicles():
    """Menambahkan data kendaraan awal jika database kosong."""
    # Menambahkan kendaraan baru jika tidak ada data sama sekali atau jika kita ingin mengupdate layout
    # Untuk pengujian, pastikan Anda menghapus file vehicles.db Anda
    # Fungsi ini akan dijalankan SETIAP KALI service dimulai karena aggressive migration di bawah
    initial_vehicles = [
        Vehicle(type='Minibus', plate='D 1234 AB', capacity=12,
                seat_layout_definition={
                    "rows": 3,
                    "cols_per_row": [4,4,4], # 4 seats per row
                    "gaps_after_col": [2],   # Aisle after 2nd seat (2-2 configuration)
                    "disabled_seats": [],
                    "total_seats_generated": 12
                }),
        Vehicle(type='Elf Long', plate='B 5678 CD', capacity=16,
                seat_layout_definition={
                    "rows": 4,
                    "cols_per_row": [4,4,4,4], # 4 seats per row
                    "gaps_after_col": [2],   # Aisle after 2nd seat (2-2 configuration)
                    "disabled_seats": [],
                    "total_seats_generated": 16
                }),
        Vehicle(type='HiAce Premio', plate='E 9012 EF', capacity=10,
                seat_layout_definition={
                    "rows": 3,
                    "cols_per_row": [2,4,4], # Baris 1: 2, Baris 2 & 3: 4
                    "gaps_after_col": [1,2], # Gap setelah col 1 di baris 1 (kursi 2), dan setelah col 2 di baris 2 & 3 (4 kursi)
                    "disabled_seats": ["C4"], # Contoh kursi C4 dinonaktifkan
                    "total_seats_generated": 10
                }),
        # MEDIUM BUS - NEW LAYOUT SESUAI GAMBAR PENGGUNA
        Vehicle(type='Medium Bus', plate='F 3456 GH', capacity=30,
                seat_layout_definition={
                    "rows": 8, # Total 8 baris (A-H)
                    "cols_per_row": [1, 4, 4, 4, 4, 4, 4, 5], # A=1, B-G=4, H=5. Total 1+6*4+5 = 30
                    "gaps_after_col": [2], # Gap setelah col 2 untuk baris yang memiliki 4 kursi (misal B,C,D,E,F,G)
                    "disabled_seats": [], # Tidak ada kursi dinonaktifkan secara default
                    "total_seats_generated": 30
                }),
         # NEW: Bus Besar (47 kursi) - Contoh layout bus besar dari gambar
        Vehicle(type='Bus Besar', plate='H 4747 AA', capacity=47,
                seat_layout_definition={
                    "rows": 12, # Total 12 baris
                    "cols_per_row": [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 3], # 11 baris @4, 1 baris @3 = 44+3 = 47
                    "gaps_after_col": [2], # Gap setelah col 2 (untuk layout 2-2)
                    "disabled_seats": [],
                    "total_seats_generated": 47
                }),
         # Tambahkan kendaraan baru jika diperlukan
        Vehicle(type='Van', plate='G 7890 IJ', capacity=7,
                seat_layout_definition={
                    "rows": 2,
                    "cols_per_row": [3, 4], # Baris 1: 3, Baris 2: 4
                    "gaps_after_col": [1, 2], # Gap setelah col 1 (depan) dan col 2 (tengah)
                    "disabled_seats": [],
                    "total_seats_generated": 7
                })
    ]
    # Hapus data lama dan tambahkan yang baru
    db.session.bulk_save_objects(initial_vehicles)
    db.session.commit()
    print(f"Initial vehicles seeded for VehicleService. Total {len(initial_vehicles)} vehicles.")


if __name__ == '__main__':
    with app.app_context():
        # --- AGGRESSIVE DATABASE MIGRATION FOR DEVELOPMENT ---
        # Ini akan menghapus dan membuat ulang tabel Vehicle setiap kali service dimulai.
        # HATI-HATI: Ini akan menghapus semua data kendaraan Anda! Gunakan hanya untuk pengembangan.
        print("--- Initiating aggressive Vehicle DB migration for development ---")
        try:
            db.drop_all() # Hapus semua tabel Vehicle yang ada
            print("Dropped existing Vehicle table.")
        except Exception as e:
            print(f"Warning: Could not drop existing Vehicle table (might not exist): {e}")

        db.create_all() # Buat ulang semua tabel dengan skema terbaru
        print("Created new Vehicle table with updated schema.")

        seed_initial_vehicles() # Selalu isi data setelah pembuatan ulang
        print("--- Vehicle DB migration and seeding completed ---")

    app.run(port=5008, debug=True)