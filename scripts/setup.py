"""Create the local Compose environment once without printing credentials."""

import os
from pathlib import Path
import secrets


def main():
    root = Path(__file__).resolve().parents[1]
    path = root / ".env"
    options = dict(
        line.split("=", 1)
        for line in (root / ".env.example").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    for name in (
        "MIDPOINT_DB_PASSWORD",
        "MIDPOINT_ADMIN_PASSWORD",
        "ORANGEHRM_DB_PASSWORD",
        "ORANGEHRM_DB_ROOT_PASSWORD",
    ):
        options[name] = "Aa7" + secrets.token_hex(24)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(".env already exists. Existing credentials were kept.")
        return
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.writelines(f"{key}={value}\n" for key, value in options.items())
    print("Created .env. Start the stack with docker compose up --wait --wait-timeout 600.")


if __name__ == "__main__":
    main()
