from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class TokenVault:
    def __init__(self, key: str | None = None) -> None:
        configured_key = key if key is not None else get_settings().token_encryption_key
        if not configured_key:
            raise ValueError("TOKEN_ENCRYPTION_KEY is not configured")
        try:
            self._fernet = Fernet(configured_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise ValueError("TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc

    def encrypt(self, token: str) -> str:
        return self._fernet.encrypt(token.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeEncodeError) as exc:
            raise ValueError("Stored OAuth token cannot be decrypted") from exc
