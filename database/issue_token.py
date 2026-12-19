"""Issue or renew ingestion JWT."""

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from dotenv import dotenv_values, set_key


def main() -> None:
    env = Path(__file__).resolve().parents[1] / ".env"
    if not env.is_file():
        raise SystemExit("Set database passwords in .env")

    secret = dotenv_values(env).get("PGRST_JWT_SECRET")
    if not secret or secret == "change-me-jwt-secret-at-least-32-chars":
        secret = secrets.token_urlsafe(48)
        set_key(env, "PGRST_JWT_SECRET", secret)
    if len(secret.encode()) < 32:
        raise SystemExit("PGRST_JWT_SECRET must be at least 32 bytes.")

    expires = datetime.now(UTC) + timedelta(days=90)
    token = jwt.encode({"role": "ingestion", "exp": expires}, secret, algorithm="HS256")
    set_key(env, "POSTGREST_AUTH_TOKEN", token)
    print(f"Ingestion token issued. Renew before {expires:%Y-%m-%d %H:%M UTC}.")


if __name__ == "__main__":
    main()
