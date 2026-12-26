from abc import ABC, abstractmethod

import keyring
from keyring.errors import PasswordDeleteError

from app.core.errors import AppError

SERVICE_NAME = "KilnCrewAgent"


def make_key_hint(secret: str) -> str:
    cleaned = secret.strip()
    if len(cleaned) <= 4:
        return "****"
    return f"...{cleaned[-4:]}"


class BaseSecretStore(ABC):
    @abstractmethod
    def set_secret(self, key: str, value: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_secret(self, key: str) -> str | None:
        raise NotImplementedError

    @abstractmethod
    def delete_secret(self, key: str) -> None:
        raise NotImplementedError

    def has_secret(self, key: str) -> bool:
        val = self.get_secret(key)
        return bool(val and val.strip())


class OSKeyringSecretStore(BaseSecretStore):
    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self._service_name = service_name

    def set_secret(self, key: str, value: str) -> None:
        try:
            keyring.set_password(self._service_name, key, value)
        except Exception as exc:
            raise AppError(
                "SECRET_STORE_ERROR",
                "Failed to store secret in OS Credential Manager.",
                500,
            ) from exc

    def get_secret(self, key: str) -> str | None:
        try:
            return keyring.get_password(self._service_name, key)
        except Exception:
            return None

    def delete_secret(self, key: str) -> None:
        try:
            keyring.delete_password(self._service_name, key)
        except PasswordDeleteError:
            return
        except Exception as exc:
            raise AppError(
                "SECRET_STORE_ERROR",
                "Failed to delete secret from OS Credential Manager.",
                500,
            ) from exc


class InMemorySecretStore(BaseSecretStore):
    """Hermetic secret store for automated tests."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def set_secret(self, key: str, value: str) -> None:
        self._data[key] = value

    def get_secret(self, key: str) -> str | None:
        return self._data.get(key)

    def delete_secret(self, key: str) -> None:
        self._data.pop(key, None)
