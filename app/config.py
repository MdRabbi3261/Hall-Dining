import os

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev")
    SQLALCHEMY_DATABASE_URI = os.getenv("SQLALCHEMY_DATABASE_URI")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    MAIL_SERVER = os.getenv("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "1025"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "False") == "True"
    MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "False") == "True"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER")

    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "app/static/uploads")
    QR_FOLDER = os.getenv("QR_FOLDER", "app/static/qr")

    BABEL_DEFAULT_LOCALE = os.getenv("BABEL_DEFAULT_LOCALE", "en")
    BABEL_SUPPORTED_LOCALES = os.getenv("BABEL_SUPPORTED_LOCALES", "en,bn").split(",")

    AVATAR_FOLDER = os.getenv("AVATAR_FOLDER", "app/static/uploads/avatars")
    AVATAR_MAX_BYTES = int(os.getenv("AVATAR_MAX_BYTES", str(2 * 1024 * 1024)))  # 2MB

    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(4 * 1024 * 1024)))  # 4 MB hard cap

    # New: time/meal windows (Bangladesh defaults)
    TIMEZONE = os.getenv("TIMEZONE", "Asia/Dhaka")
    LUNCH_CUTOFF = os.getenv("LUNCH_CUTOFF", "12:30")   # HH:MM 24h
    DINNER_CUTOFF = os.getenv("DINNER_CUTOFF", "19:30") # HH:MM 24h

    MAIL_SUPPRESS_SEND = os.getenv("MAIL_SUPPRESS_SEND", "False") == "True"  # default True for dev

    MEAL_TOKEN_LIMIT = int(os.getenv("MEAL_TOKEN_LIMIT", "4"))