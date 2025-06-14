import os
import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError, ProgrammingError

app = Flask(__name__)
app.secret_key = os.getenv('ROUTE_SERVICE_SECRET_KEY', 'ROUTE_SERVICE_SUPER_SECRET_KEY_DEV') # Unique and from ENV

base_dir = os.path.abspath(os.path.dirname(__file__))
db_folder = os.path.join(base_dir, 'databases')
os.makedirs(db_folder, exist_ok=True)
db_path = os.path.join(db_folder, 'routes.db')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + db_path
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

class Route(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    origin = db.Column(db.String(100), nullable=False)
    destination = db.Column(db.String(100), nullable=False)
    duration = db.Column(db.String(50), nullable=False)
    distance = db.Column(db.String(50), nullable=False)

    def __repr__(self):
        return f"<Route {self.id}: {self.origin} - {self.destination}>"

    def to_dict(self):
        return {
            'id': self.id,
            'origin': self.origin,
            'destination': self.destination,
            'duration': self.duration,
            'distance': self.distance
        }

@app.context_processor
def inject_current_year():
    return {'current_year': datetime.date.today().year}

@app.route('/')
def show_routes():
    try:
        routes = Route.query.order_by(Route.origin, Route.destination).all()
    except (OperationalError, ProgrammingError):
        db.session.rollback()
        print("Database table 'route' not found or schema invalid. Attempting to recreate.")
        db.create_all()
        routes = []
        flash("Database rute sedang diperbarui. Silakan refresh halaman.", "info")
    return render_template('route.html', routes=routes, title="Manajemen Rute")

@app.route('/add-route', methods=['POST'])
def add_route():
    origin = request.form.get('origin', '').strip()
    destination = request.form.get('destination', '').strip()
    duration = request.form.get('duration', '').strip()
    distance = request.form.get('distance', '').strip()

    if not all([origin, destination, duration, distance]):
        flash('Semua kolom (Asal, Tujuan, Durasi, Jarak) harus diisi.', 'danger')
        return redirect(url_for('show_routes'))

    try:
        new_route = Route(origin=origin, destination=destination, duration=duration, distance=distance)
        db.session.add(new_route)
        db.session.commit()
        flash(f"Rute '{origin} - {destination}' berhasil ditambahkan.", 'success')
    except Exception as e:
        db.session.rollback()
        print(f"Error adding route: {e}")
        flash("Gagal menambahkan rute karena kesalahan internal.", 'danger')
    return redirect(url_for('show_routes'))

@app.route('/edit-route/<int:route_id>', methods=['GET', 'POST'])
def edit_route(route_id):
    route_to_edit = db.session.get(Route, route_id)
    if not route_to_edit:
        flash("Rute tidak ditemukan.", "danger")
        return redirect(url_for('show_routes'))

    if request.method == 'POST':
        new_origin = request.form.get('origin', '').strip()
        new_destination = request.form.get('destination', '').strip()
        new_duration = request.form.get('duration', '').strip()
        new_distance = request.form.get('distance', '').strip()

        if not all([new_origin, new_destination, new_duration, new_distance]):
            flash('Semua kolom (Asal, Tujuan, Durasi, Jarak) harus diisi saat mengedit.', 'danger')
            return render_template('edit_route.html', route=route_to_edit, title=f"Edit Rute #{route_to_edit.id}")

        route_to_edit.origin = new_origin
        route_to_edit.destination = new_destination
        route_to_edit.duration = new_duration
        route_to_edit.distance = new_distance
        try:
            db.session.commit()
            flash(f"Rute #{route_id} ('{new_origin} - {new_destination}') berhasil diperbarui.", "success")
        except Exception as e:
            db.session.rollback()
            print(f"Error updating route: {e}")
            flash("Gagal memperbarui rute karena kesalahan internal.", "danger")
        return redirect(url_for('show_routes'))

    return render_template('edit_route.html', route=route_to_edit, title=f"Edit Rute #{route_to_edit.id}")

@app.route('/delete-route/<int:route_id>', methods=['POST'])
def delete_route(route_id):
    route_to_delete = db.session.get(Route, route_id)
    if route_to_delete:
        try:
            db.session.delete(route_to_delete)
            db.session.commit()
            flash(f"Rute #{route_id} ('{route_to_delete.origin} - {route_to_delete.destination}') berhasil dihapus.", "success")
        except Exception as e:
            db.session.rollback()
            print(f"Error deleting route: {e}")
            flash(f"Gagal menghapus rute #{route_id}. Mungkin rute ini masih dirujuk oleh data tiket.", "danger")
    else:
        flash("Rute tidak ditemukan untuk dihapus.", "warning")
    return redirect(url_for('show_routes'))

@app.route('/api/routes', methods=['GET'])
def api_routes():
    routes = Route.query.all()
    return jsonify([
        {
            'id': r.id,
            'origin': r.origin,
            'destination': r.destination,
            'duration': r.duration,
            'distance': r.distance
        } for r in routes
    ])

@app.route('/api/routes/<int:route_id>', methods=['GET'])
def get_route_api(route_id):
    route = db.session.get(Route, route_id)
    if route:
        return jsonify({
            'id': route.id,
            'origin': route.origin,
            'destination': route.destination,
            'duration': route.duration,
            'distance': route.distance
        })
    return jsonify({"error": "Route not found"}), 404

if __name__ == '__main__':
    with app.app_context():
        print("--- Initiating aggressive Route DB migration for development ---")
        try:
            # Drop all existing tables (use with caution in production!)
            db.drop_all()
            print("Dropped existing Route table.")
        except Exception as e:
            print(f"Warning: Could not drop existing Route table (might not exist): {e}")

        # Create all tables according to the latest schema
        db.create_all()
        print("Created new Route table with updated schema.")

        # Seed initial data if the table is empty after creation
        if Route.query.count() == 0:
            initial_routes = [
                Route(origin='Bekasi', destination='Bogor', duration='3 Jam', distance='40 KM'),
                Route(origin='Jakarta', destination='Bandung', duration='4 Jam', distance='150 KM'),
                Route(origin='Yogyakarta', destination='Semarang', duration='4 Jam', distance='350 KM'),
                Route(origin='Bogor', destination='Bekasi', duration='3 Jam', distance='40 KM')
            ]
            db.session.bulk_save_objects(initial_routes)
            db.session.commit()
            print("Initial routes seeded for RouteService.")
        else:
            print("Route database already has data after creation. Skipping initial seeding (unexpected but handled).")
        print("--- Route DB migration completed ---")
    app.run(port=5005, debug=True)