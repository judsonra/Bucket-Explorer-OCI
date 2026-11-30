"""Cofre criptografado de conexões OCI.

As conexões (incluindo o conteúdo da chave privada) ficam num único arquivo
JSON criptografado com Fernet (AES-128-CBC + HMAC-SHA256). A chave do Fernet é
derivada da senha mestra com scrypt. Nada é gravado em texto puro.
"""
from __future__ import annotations

import base64
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from i18n import t

DEFAULT_PATH = Path(os.environ.get(
    "BUCKET_OCI_VAULT", Path.home() / ".config" / "app-bucket-oci" / "vault.json"))


@dataclass
class Connection:
    name: str
    user: str
    tenancy: str
    fingerprint: str
    region: str
    key_content: str
    pass_phrase: str = ""
    namespace: str = ""
    compartment_id: str = ""
    default_bucket: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def oci_config(self) -> dict:
        cfg = {
            "user": self.user.strip(),
            "tenancy": self.tenancy.strip(),
            "fingerprint": self.fingerprint.strip(),
            "region": self.region.strip(),
            "key_content": self.key_content,
        }
        if self.pass_phrase:
            cfg["pass_phrase"] = self.pass_phrase
        return cfg


class VaultError(Exception):
    pass


class Vault:
    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = Path(path)
        self._fernet: Fernet | None = None
        self._salt: bytes | None = None
        self.connections: dict[str, Connection] = {}

    # ---------- estado ----------
    @property
    def exists(self) -> bool:
        return self.path.exists()

    @property
    def unlocked(self) -> bool:
        return self._fernet is not None

    @staticmethod
    def _derive(password: str, salt: bytes) -> Fernet:
        kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
        return Fernet(base64.urlsafe_b64encode(kdf.derive(password.encode())))

    # ---------- abrir / criar ----------
    def create(self, password: str) -> None:
        if self.exists:
            raise VaultError(t("The vault already exists."))
        if len(password) < 8:
            raise VaultError(t("The master password must be at least 8 characters long."))
        self._salt = os.urandom(16)
        self._fernet = self._derive(password, self._salt)
        self.connections = {}
        self.save()

    def unlock(self, password: str) -> None:
        raw = json.loads(self.path.read_text())
        salt = base64.b64decode(raw["salt"])
        fernet = self._derive(password, salt)
        try:
            data = json.loads(fernet.decrypt(raw["data"].encode()))
        except InvalidToken as exc:
            raise VaultError(t("Incorrect master password.")) from exc
        self._salt, self._fernet = salt, fernet
        self.connections = {c["id"]: Connection(**c) for c in data.get("connections", [])}

    def lock(self) -> None:
        self._fernet = None
        self.connections = {}

    def change_password(self, old: str, new: str) -> None:
        if len(new) < 8:
            raise VaultError(t("The new password must be at least 8 characters long."))
        Vault(self.path).unlock(old)  # valida a senha antiga
        self._salt = os.urandom(16)
        self._fernet = self._derive(new, self._salt)
        self.save()

    # ---------- persistência ----------
    def save(self) -> None:
        if not self.unlocked:
            raise VaultError(t("The vault is locked."))
        payload = json.dumps({"connections": [asdict(c) for c in self.connections.values()]})
        doc = {
            "version": 1,
            "kdf": "scrypt",
            "salt": base64.b64encode(self._salt).decode(),
            "data": self._fernet.encrypt(payload.encode()).decode(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(doc, f)
        os.replace(tmp, self.path)

    # ---------- CRUD ----------
    def upsert(self, conn: Connection) -> None:
        if any(c.name == conn.name and c.id != conn.id for c in self.connections.values()):
            raise VaultError(t("A connection named '{name}' already exists.", name=conn.name))
        self.connections[conn.id] = conn
        self.save()

    def delete(self, conn_id: str) -> None:
        self.connections.pop(conn_id, None)
        self.save()

    def sorted(self) -> list[Connection]:
        return sorted(self.connections.values(), key=lambda c: c.name.lower())


def import_oci_profiles(config_path: str = "~/.oci/config") -> list[Connection]:
    """Lê os perfis do arquivo de config do OCI CLI e devolve conexões prontas."""
    import configparser

    path = Path(config_path).expanduser()
    if not path.exists():
        return []
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(path)
    out = []
    for name in ["DEFAULT", *cp.sections()]:
        sec = cp[name] if name != "DEFAULT" else cp.defaults()
        try:
            key_file = Path(sec["key_file"]).expanduser()
            out.append(Connection(
                name=name,
                user=sec["user"], tenancy=sec["tenancy"],
                fingerprint=sec["fingerprint"], region=sec["region"],
                key_content=key_file.read_text(),
                pass_phrase=sec.get("pass_phrase", ""),
            ))
        except (KeyError, OSError):
            continue
    return out
