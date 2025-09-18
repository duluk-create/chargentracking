from flask import Flask, render_template, request, redirect, url_for, send_file, Response, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from io import StringIO, BytesIO, TextIOWrapper, BytesIO
from datetime import datetime
from sqlalchemy import or_
from PIL import Image, ImageDraw, ImageFont
import qrcode
import os
import csv
import io
import time
import requests
import label
import subprocess
import zipfile
import tempfile
import shutil
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename
import shutil


app = Flask(__name__)
app.secret_key = 'ein_geheimer_schluessel_12345'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///chargen.db'
app.config['UPLOAD_FOLDER'] = 'static/qr'
app.config['UPLOAD_FOLDER_BILDER'] = 'bilder'
os.makedirs(app.config['UPLOAD_FOLDER_BILDER'], exist_ok=True)

db = SQLAlchemy(app)

# Datenbankmodell
class Charge(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    datum = db.Column(db.Date, default=datetime.utcnow)
    typ = db.Column(db.String(50))
    behaelter = db.Column(db.String(50))
    ausgangsmaterial = db.Column(db.String(100))
    beimpft = db.Column(db.String(100))
    status = db.Column(db.String(50))
    qr_code_url = db.Column(db.String(200))
    notiz = db.Column(db.Text)
    chargencode = db.Column(db.String(50))
    bilder = db.relationship('Bild', back_populates='charge', cascade='all, delete-orphan')

    # Neue Felder für Chargencode-Generierung
    pilzart = db.Column(db.String(50))
    sterilitaet = db.Column(db.String(20))
    laufnummer = db.Column(db.Integer)


    @property
    def bild_url(self):
        if self.bilder:
            return self.bilder[0].pfad
        return None

    def __repr__(self):
        return f'<Charge {self.id}>'
    
class Bild(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pfad = db.Column(db.String(255), nullable=False)  # statt filename
    charge_id = db.Column(db.Integer, db.ForeignKey('charge.id', ondelete='CASCADE'), nullable=False)
    charge = db.relationship('Charge', back_populates='bilder')


def generiere_chargencode(typ, datum, pilzart, behaelter, sterilitaet, laufnummer):
    typ_code = {"Körnerbrut": "KB", "Hauptsubstrat": "HS", "Flüssigmyzel": "FM"}.get(typ, "XX")
    pilz_code = {"Austernseitling": "AS", "Blauer Austernseitling": "BAS", "Zitronenseitling": "ZS", "Rosenseitling": "RS", "Black King Oyster": "BKO","Shiitake": "SI", "Igelstachelbart": "IS"}.get(pilzart, "XX")
    behaelter_code = {"Beutel": "B", "Glas": "G", "Eimer": "E"}.get(behaelter, "X")
    steril_code = {"steril": "S", "nicht steril": "N", "pasteurisiert": "P"}.get(sterilitaet, "X")
    datum_code = datum.strftime("%d%m")  # z. B. 2105
    return f"{typ_code}{datum_code}{pilz_code}{behaelter_code}{steril_code}{laufnummer}"

# Startseite: Liste aller Chargen und Suchfunktion
@app.route('/')
def index():
    query = request.args.get('q', '').strip().lower()

    if query:
        chargen = Charge.query.filter(
            or_(
                Charge.typ.ilike(f'%{query}%'),
                Charge.behaelter.ilike(f'%{query}%'),
                Charge.ausgangsmaterial.ilike(f'%{query}%'),
                Charge.beimpft.ilike(f'%{query}%'),
                Charge.status.ilike(f'%{query}%'),
                Charge.notiz.ilike(f'%{query}%')
            )
        ).order_by(Charge.datum.desc()).all()
    else:
        chargen = Charge.query.order_by(Charge.datum.desc()).all()

    return render_template('index.html', chargen=chargen)


# Neue Charge anlegen
@app.route('/new', methods=['GET', 'POST'])
def new_charge():
    if request.method == 'POST':
        datum = datetime.strptime(request.form['datum'], '%d.%m.%Y')
        typ = request.form['typ']
        pilzart = request.form['pilzart']
        sterilitaet = request.form['sterilitaet']
        behaelter = request.form['behaelter']
        ausgangsmaterial = request.form['ausgangsmaterial']
        beimpft = request.form['beimpft']
        status = request.form['status']
        notiz = request.form['notiz']
        bilder = request.files.getlist('bilder')

        # Neue Eingabe für Anzahl
        anzahl = int(request.form.get('anzahl', 1))

        # Für jede Charge eine eigene Laufnummer und eigenen Datensatz
        for i in range(1, anzahl + 1):
            laufnummer = i
            chargencode = generiere_chargencode(typ, datum, pilzart, behaelter, sterilitaet, laufnummer)

            neue_charge = Charge(
                datum=datum, typ=typ, behaelter=behaelter,
                ausgangsmaterial=ausgangsmaterial, beimpft=beimpft,
                status=status, notiz=notiz,
                pilzart=pilzart, sterilitaet=sterilitaet,
                laufnummer=laufnummer, chargencode=chargencode
            )

            db.session.add(neue_charge)
            db.session.flush()  # um die ID zu bekommen

            # QR-Code generieren für jede Charge
            qr_path = os.path.join(app.config['UPLOAD_FOLDER'], f'{chargencode}.png')
            img = qrcode.make(f"http://192.168.1.101:5000/charge/{neue_charge.id}")
            img.save(qr_path)
            neue_charge.qr_code_url = qr_path

            # Bilder für jede Charge speichern (optional: gleiche Bilder mehrfach)
            if bilder:
                for bild in bilder:
                    if bild.filename != '':
                        filename = f"{int(time.time())}_{secure_filename(bild.filename)}"
                        absoluter_pfad = os.path.join(app.static_folder, app.config['UPLOAD_FOLDER_BILDER'], filename)
                        os.makedirs(os.path.dirname(absoluter_pfad), exist_ok=True)
                        bild.save(absoluter_pfad)
                        relativer_pfad = f"{app.config['UPLOAD_FOLDER_BILDER']}/{filename}"
                        bild_obj = Bild(charge_id=neue_charge.id, pfad=relativer_pfad)
                        db.session.add(bild_obj)

        db.session.commit()
        return redirect(url_for('index'))

    return render_template('new.html', today=datetime.today().strftime('%d.%m.%Y'))


# Einzelansicht einer Charge
@app.route('/charge/<int:id>')
def charge_detail(id):
    charge = Charge.query.get_or_404(id)
    return render_template('detail.html', charge=charge)

# Charge löschen
@app.route('/delete/<int:id>', methods=['POST'])
def delete_charge(id):
    charge = Charge.query.get_or_404(id)
    if charge.qr_code_url and os.path.exists(charge.qr_code_url):
        os.remove(charge.qr_code_url)
    db.session.delete(charge)
    db.session.commit()
    return redirect(url_for('index'))

# Charge bearbeiten
@app.route('/edit/<int:id>', methods=['GET', 'POST'])
def edit_charge(id):
    charge = Charge.query.get_or_404(id)
    if request.method == 'POST':
        try:
            charge.datum = datetime.strptime(request.form['datum'], '%d.%m.%Y')
            charge.typ = request.form['typ']
            charge.behaelter = request.form['behaelter']
            charge.ausgangsmaterial = request.form['ausgangsmaterial']
            charge.beimpft = request.form['beimpft']
            charge.status = request.form['status']
            charge.notiz = request.form['notiz']

            # Bilder löschen
            zu_loeschende_ids = request.form.getlist('delete_bilder')
            for bild_id in zu_loeschende_ids:
                bild = Bild.query.get(int(bild_id))
                if bild and bild.charge_id == charge.id:
                    pfad = os.path.join(app.static_folder, bild.pfad)
                    if os.path.exists(pfad):
                        os.remove(pfad)
                    db.session.delete(bild)

            # Neue Bilder speichern
            bilder = request.files.getlist('bilder')
            for bild in bilder:
                if bild and bild.filename and '.' in bild.filename:
                    filename = f"{int(time.time())}_{secure_filename(bild.filename)}"
                    absoluter_pfad = os.path.join(app.static_folder, app.config['UPLOAD_FOLDER_BILDER'], filename)
                    os.makedirs(os.path.dirname(absoluter_pfad), exist_ok=True)
                    bild.save(absoluter_pfad)
                    relativer_pfad = f"{app.config['UPLOAD_FOLDER_BILDER']}/{filename}"
                    bild_obj = Bild(charge_id=charge.id, pfad=relativer_pfad)
                    db.session.add(bild_obj)

            db.session.commit()
            return redirect(url_for('index'))

        except Exception as e:
            import traceback
            traceback.print_exc()
            flash(f"Fehler beim Speichern: {e}")
            return redirect(request.url)

    return render_template('edit.html', charge=charge)


# Export CSV

@app.route('/export_zip')
def export_zip():
    charges = Charge.query.all()

    csv_buffer = StringIO()
    csv_writer = csv.writer(csv_buffer, delimiter=';', lineterminator='\n')
    bom = '\ufeff'
    csv_buffer.write(bom)

    csv_writer.writerow([
        'id', 'datum', 'typ', 'behaelter', 'ausgangsmaterial',
        'beimpft', 'status', 'notiz', 'qr_code_url',
        'pilzart', 'sterilitaet', 'laufnummer', 'bilder' 
    ])

    for c in charges:
        bild_pfade = ",".join([b.pfad for b in c.bilder])  
        csv_writer.writerow([
            c.id, c.datum.strftime('%d.%m.%Y'), c.typ, c.behaelter,
            c.ausgangsmaterial, c.beimpft, c.status,
            (c.notiz or '').replace('\n', ' '), c.qr_code_url,
            c.pilzart, c.sterilitaet, c.laufnummer, bild_pfade
        ])

    zip_buffer = BytesIO()

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zipf:
        # CSV-Datei hinzufügen
        zipf.writestr('charges.csv', csv_buffer.getvalue())

        # Bilder + QR-Codes hinzufügen
        for charge in charges:
            # Bilder
            for bild in charge.bilder:
                try:
                    pfad = os.path.join(app.static_folder, bild.pfad)
                    if os.path.exists(pfad):
                        zipf.write(pfad, arcname=os.path.join('bilder', os.path.basename(pfad)))
                except Exception as e:
                    print(f"Fehler beim Hinzufügen des Bildes: {e}")
            
            # QR-Code
            if charge.qr_code_url and os.path.exists(charge.qr_code_url):
                try:
                    zipf.write(charge.qr_code_url, arcname=os.path.join('qr', os.path.basename(charge.qr_code_url)))
                except Exception as e:
                    print(f"Fehler beim Hinzufügen des QR-Codes: {e}")

    zip_buffer.seek(0)
    return send_file(zip_buffer, as_attachment=True, download_name='chargen_export.zip', mimetype='application/zip')


# Import CSV
@app.route('/import_zip', methods=['GET', 'POST'])
def import_zip():
    if request.method == 'POST':
        file = request.files.get('file')
        if not file or not file.filename.lower().endswith('.zip'):
            flash("Bitte eine ZIP-Datei hochladen.")
            return redirect(request.url)

        with tempfile.TemporaryDirectory() as tmpdirname:
            zip_path = os.path.join(tmpdirname, secure_filename(file.filename))
            file.save(zip_path)

            with zipfile.ZipFile(zip_path, 'r') as zipf:
                zipf.extractall(tmpdirname)

                csv_path = os.path.join(tmpdirname, 'charges.csv')
                if not os.path.exists(csv_path):
                    flash("CSV-Datei nicht gefunden.")
                    return redirect(request.url)

                with open(csv_path, newline='', encoding='utf-8-sig') as csvfile:
                    reader = csv.DictReader(csvfile, delimiter=';')
                    for row in reader:
                        datum = datetime.strptime(row['datum'], '%d.%m.%Y')
                        # Charge erzeugen, aber qr_code_url noch leer
                        charge = Charge(
                            datum=datum,
                            typ=row['typ'],
                            behaelter=row['behaelter'],
                            ausgangsmaterial=row['ausgangsmaterial'],
                            beimpft=row['beimpft'],
                            status=row['status'],
                            notiz=row['notiz'],
                            pilzart=row['pilzart'],
                            sterilitaet=row['sterilitaet'],
                            laufnummer=int(row['laufnummer']),
                            chargencode=generiere_chargencode(
                                row['typ'], datum, row['pilzart'],
                                row['behaelter'], row['sterilitaet'], int(row['laufnummer'])
                            )
                        )
                        db.session.add(charge)
                        db.session.flush()  # charge.id ist jetzt verfügbar

                        # Bilder importieren (wie gehabt)
                        bild_pfade = row.get('bilder', '')
                        for relpfad in bild_pfade.split(','):
                            relpfad = relpfad.strip()
                            if not relpfad:
                                continue
                            bildname = os.path.basename(relpfad)
                            bildquelle = os.path.join(tmpdirname, 'bilder', bildname)
                            if not os.path.exists(bildquelle):
                                continue
                            zielordner = os.path.join(app.static_folder, app.config['UPLOAD_FOLDER_BILDER'])
                            os.makedirs(zielordner, exist_ok=True)
                            zielpfad = os.path.join(zielordner, bildname)
                            shutil.copyfile(bildquelle, zielpfad)
                            relativer_pfad = f"{app.config['UPLOAD_FOLDER_BILDER']}/{bildname}"
                            bild_obj = Bild(charge_id=charge.id, pfad=relativer_pfad)
                            db.session.add(bild_obj)

                        # QR-Code importieren
                        qr_code_altpfad = row.get('qr_code_url', '').strip()
                        if qr_code_altpfad:
                            qr_name = os.path.basename(qr_code_altpfad)
                            qr_quelle = os.path.join(tmpdirname, 'qr', qr_name)
                            if os.path.exists(qr_quelle):
                                ziel_qr_ordner = os.path.join(app.config['UPLOAD_FOLDER'])
                                os.makedirs(ziel_qr_ordner, exist_ok=True)
                                ziel_qr_pfad = os.path.join(ziel_qr_ordner, qr_name)
                                shutil.copyfile(qr_quelle, ziel_qr_pfad)
                                charge.qr_code_url = os.path.join(app.config['UPLOAD_FOLDER'], qr_name)

                        db.session.commit()

        flash("Import erfolgreich.")
        return redirect(url_for('index'))

    return render_template('import.html')



# Kalender
@app.route('/kalender')
def kalender():
    return render_template('kalender.html')

@app.route('/api/kalender-events')
def kalender_events():
    events = []
    for charge in Charge.query.all():
        events.append({
            "title": f"{charge.typ} ({charge.status})",
            "start": charge.datum.strftime('%Y-%m-%d'),
            "url": url_for('edit_charge', id=charge.id) 
        })
    return jsonify(events)

# Bild löschen
@app.route('/delete_bild/<int:id>', methods=['POST'])
def delete_bild(id):
    bild = Bild.query.get_or_404(id)
    pfad = os.path.join(app.static_folder, bild.pfad)
    if os.path.exists(pfad):
        os.remove(pfad)
    db.session.delete(bild)
    db.session.commit()
    flash("Bild gelöscht.")
    return redirect(url_for('edit_charge', id=bild.charge_id))

# Label drucken
@app.route('/label')
def label_route():
    charge_id = request.args.get('id')
    if not charge_id:
        return abort(400, "Parameter 'id' fehlt")

    # Charge aus Datenbank laden
    charge = Charge.query.get(charge_id)
    if not charge:
        return abort(404, f"Charge mit ID {charge_id} nicht gefunden")

    filepath = f"./generated_labels/{charge.chargencode}.png"
    label.create_label_image(charge, filepath)

    return f"Label für {charge.chargencode} erstellt: {filepath}"

@app.route('/print_label', methods=['POST'])
def print_label():
    charge_id = request.args.get('id')
    if not charge_id:
        return "Kein 'id'-Parameter übergeben", 400

    # Charge aus DB laden
    charge = Charge.query.get(charge_id)
    if not charge:
        return f"Charge mit ID {charge_id} nicht gefunden", 404

    filepath = f"./generated_labels/{charge.chargencode}.png"
    label.create_label_image(charge, filepath)

    cmd = [
        "python", "-m", "NiimPrintX.cli", "-v", "print",
        "-m", "b1", "-d", "3", "-n", "1", "-r", "90",
        "-i", filepath
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        flash("Druck erfolgreich gestartet!")
    except subprocess.CalledProcessError as e:
        flash(f"Fehler beim Drucken: {e.stderr}")

    return redirect(url_for('index'))

# drucke Mehrere Chargen nacheinander aus:#
@app.route('/bulk_print', methods=['POST'])
def bulk_print():
    try:
        start_id = int(request.form['start_id'])
        end_id = int(request.form['end_id'])

        if start_id > end_id:
            start_id, end_id = end_id, start_id  # Swap falls vertauscht

        # Alle Chargen im Bereich laden
        charges = Charge.query.filter(Charge.id.between(start_id, end_id)).order_by(Charge.id.asc()).all()

        if not charges:
            flash("Keine Chargen im angegebenen Bereich gefunden.")
            return redirect(url_for('index'))

        # Druck-Command vorbereiten
        for charge in charges:
            filepath = f"./generated_labels/{charge.chargencode}.png"
            label.create_label_image(charge, filepath)

            cmd = [
                "python", "-m", "NiimPrintX.cli", "-v", "print",
                "-m", "b1", "-d", "3", "-n", "1", "-r", "90",
                "-i", filepath
            ]
            subprocess.run(cmd, capture_output=True, text=True)

        flash(f"Labels für Chargen {start_id} bis {end_id} wurden gedruckt!")
        return redirect(url_for('index'))

    except Exception as e:
        flash(f"Fehler beim Drucken: {e}")
        return redirect(url_for('index'))



# Initialisierung
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, host='0.0.0.0')
