from PIL import Image, ImageDraw, ImageFont
import qrcode

def create_label_image(charge: object, filepath: str):
    label_width_px = 50 * 8    # 400 px
    label_height_px = 30 * 8   # 240 px

    qr_size = 160  # QR-Code Größe (160x160 px)
    spacing = 10   # Abstand zwischen QR-Code und Text

    # QR-Code erzeugen
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=4,
        border=1,
    )
    qr_url = f"http://192.168.1.101:5000/charge/{charge.id}"
    qr.add_data(qr_url)
    qr.make(fit=True)

    qr_img = qr.make_image(fill_color="black", back_color="white").convert("L")
    qr_img = qr_img.resize((qr_size, qr_size), Image.Resampling.LANCZOS)

    # Schrift laden
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except IOError:
        font = ImageFont.load_default()

    # Textgröße mit textbbox ermitteln
    dummy_img = Image.new("L", (1, 1))
    draw_dummy = ImageDraw.Draw(dummy_img)
    bbox = draw_dummy.textbbox((0, 0), charge.chargencode, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    # Gesamtbreite (QR + Abstand + Text)
    total_width = qr_size + spacing + text_width
    total_height = max(qr_size, text_height)

    # Positionen berechnen, um alles zentriert auf Label zu platzieren
    start_x = (label_width_px - total_width) // 2
    start_y = (label_height_px - total_height) // 2

    # Label erstellen
    label = Image.new("L", (label_width_px, label_height_px), color=255)
    draw = ImageDraw.Draw(label)

    # QR-Code einfügen
    label.paste(qr_img, (start_x, start_y + (total_height - qr_size) // 2))

    # Text rechts neben QR-Code
    text_x = start_x + qr_size + spacing
    text_y = start_y + (total_height - text_height) // 2
    draw.text((text_x, text_y), charge.chargencode, font=font, fill=0)

    # Label um 90 Grad drehen
    label = label.rotate(90, expand=True)

    # Bild speichern
    label.save(filepath)
    print(f"Label {filepath} wurde erstellt.")

