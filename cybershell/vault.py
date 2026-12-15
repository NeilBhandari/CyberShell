"""Opt-in, user-scoped provider credentials. No plaintext fallback."""

import hashlib
import os
import sys
import tempfile
from pathlib import Path

from .models import ROOT

SERVICE = "CyberShell/API/"
USER = "api-key"
directory = ROOT / ".cybershell" / ".credentials"


class Unavailable(Exception):
    pass


class Windows:
    """DPAPI current-user scope. Only encrypted bytes reach the filesystem."""

    def __init__(self):
        import win32crypt

        self.crypto = win32crypt

    def path(self, service):
        return directory / (hashlib.sha256(service.encode()).hexdigest() + ".dpapi")

    def get_password(self, service, user):
        try:
            data = self.path(service).read_bytes()
        except FileNotFoundError:
            return None
        return self.crypto.CryptUnprotectData(data, service.encode(), None, None, 1)[
            1
        ].decode("ascii")

    def set_password(self, service, user, value):
        # CRYPTPROTECT_UI_FORBIDDEN only. Never set CRYPTPROTECT_LOCAL_MACHINE.
        data = self.crypto.CryptProtectData(
            value.encode("ascii"), "CyberShell", service.encode(), None, None, 1
        )
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            path = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                os.replace(path, self.path(service))
            finally:
                stream.close()
                path.unlink(missing_ok=True)

    def delete_password(self, service, user):
        self.path(service).unlink(missing_ok=True)


def backend():
    if sys.platform == "win32":
        return "Windows DPAPI", Windows()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        return "macOS Keychain", Keyring()
    if sys.platform.startswith("linux") and os.getenv("DBUS_SESSION_BUS_ADDRESS"):
        from keyring.backends.SecretService import Keyring

        return "Secret Service", Keyring()
    return "", None


def target(provider):
    scope = hashlib.sha256(str(directory.resolve()).encode()).hexdigest()[:20]
    return SERVICE + scope + "/" + provider


def read(provider):
    try:
        name, ring = backend()
        return name, ring.get_password(target(provider), USER) if ring else None
    except Exception:
        raise Unavailable(
            "Cannot access the credential store. Unlock it or use a session key."
        ) from None


def write(provider, value):
    try:
        _, ring = backend()
        if not ring:
            raise Unavailable()
        service = target(provider)
        if value is None:
            ring.delete_password(service, USER)
        else:
            ring.set_password(service, USER, value)
        if ring.get_password(service, USER) != value:
            raise Unavailable()
    except Exception:
        raise Unavailable(
            "Could not confirm the credential change. Check your system credential store."
        ) from None
