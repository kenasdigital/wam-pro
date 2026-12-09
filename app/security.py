import os
from pathlib import Path
from dotenv import load_dotenv
from cryptography.fernet import Fernet

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_FILE, override=False)


def get_fernet():
    key = os.getenv("WAM_ENCRYPTION_KEY")

    if not key:
        raise RuntimeError(
            "WAM_ENCRYPTION_KEY belum tersedia di file .env"
        )

    return Fernet(key.encode())


def encrypt_secret(value):
    if not value:
        raise ValueError("Token tidak boleh kosong.")

    return get_fernet().encrypt(value.encode()).decode()


def decrypt_secret(value):
    if not value:
        raise ValueError("Token terenkripsi kosong.")

    return get_fernet().decrypt(value.encode()).decode()
