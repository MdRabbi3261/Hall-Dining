import os, qrcode
from flask import current_app

def generate_qr(code: str) -> str:
    qr_folder = current_app.config["QR_FOLDER"]
    os.makedirs(qr_folder, exist_ok=True)
    path = os.path.join(qr_folder, f"{code}.png")
    img = qrcode.make(code)
    img.save(path)
    return path.replace("app/", "", 1) if path.startswith("app/") else path