# Author: @SaadZarook
"""Resolve secret references to credentials at run time. Values are never logged.

A keyring: secret lives only in the operating system's keychain. ProbeOwl picks that keychain
itself, from the classes named below, and never asks keyring for its default backend: that can be
a chain that falls back to a file or the registry when the keychain fails, or whatever
PYTHON_KEYRING_BACKEND or a keyringrc.cfg names. With none of them available, a save is refused
and a read finds nothing; no other backend is ever tried.
"""

import hmac
import importlib
import os
import re
import sys
from collections.abc import Callable
from typing import Final, NoReturn
from urllib.parse import quote, quote_plus

from keyring.backend import KeyringBackend
from keyring.errors import KeyringError

from probeowl.errors import ConfigError, KeychainUnavailable

# The operating system's keychains, by platform, in the order they are tried.
KEYCHAINS: dict[str, tuple[tuple[str, str], ...]] = {
    "win32": (("keyring.backends.Windows", "WinVaultKeyring"),),
    "darwin": (("keyring.backends.macOS", "Keyring"),),
    "linux": (
        ("keyring.backends.SecretService", "Keyring"),
        ("keyring.backends.kwallet", "DBusKeyring"),
        ("keyring.backends.kwallet", "DBusKeyringKWallet4"),
    ),
}
NO_KEYCHAIN = (
    "there is no system keychain on this machine: ProbeOwl keeps passwords only in Windows "
    "Credential Manager, the macOS Keychain, or Secret Service or KWallet on Linux"
)


HIDDEN: Final = "***"


class Secret:
    """A password or a token, which nothing can print (#327).

    Its str, repr and any format of it are ***, so a traceback that shows a fixture or a local,
    a log line and an error message all show *** and never the value. reveal() is the one way
    to the value, called only where it is handed over: to a database driver, a request's
    header, or the keychain. It is never pickled, and it is not hashable, so it is no key.
    """

    __slots__ = ("__value",)
    __hash__ = None  # type: ignore[assignment]

    def __init__(self, value: str) -> None:
        self.__value = value

    def reveal(self) -> str:
        """The value itself. Keep it in no variable that outlives the hand-over."""
        return self.__value

    def __repr__(self) -> str:
        return HIDDEN

    def __str__(self) -> str:
        return HIDDEN

    def __format__(self, spec: str) -> str:
        return HIDDEN

    def __bool__(self) -> bool:
        return bool(self.__value)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Secret):
            return NotImplemented
        return hmac.compare_digest(self.__value.encode(), other.reveal().encode())

    def __reduce__(self) -> NoReturn:
        raise TypeError("a secret is never pickled or copied to another process")

    def taken_out_of(self, text: str, mark: str) -> str:
        """text with mark wherever it held this secret, as it is or as a driver may echo it.

        A driver's error can repeat what it was handed in the form it sent or printed it:
        brace-escaped as in an ODBC connection string, percent-encoded as in a URL, or with
        backslashes and quotes escaped as repr writes them. Each form is taken out, longest
        first. The value never leaves this class to do it.
        """
        if not self.__value:
            return text
        for form in _echoed_forms(self.__value):
            text = text.replace(form, mark)
        return text

    def without_line_break(self) -> "Secret":
        """This secret without line breaks at its end (CR, LF or both), as one pasted or
        exported from a file carries; nothing else is ever changed (#84)."""
        return Secret(self.__value.rstrip("\r\n"))

    def ends_with_line_break(self) -> bool:
        """Whether without_line_break would change it."""
        return self.__value != self.__value.rstrip("\r\n")


def _echoed_forms(value: str) -> list[str]:
    """value and each way a driver may write it in an error, longest first."""
    escaped = value.replace("\\", "\\\\")
    encoded = [quote(value, safe=""), quote(value), quote_plus(value)]
    forms = {
        value,
        value.replace("}", "}}"),  # inside ODBC's PWD={...}
        *encoded,
        *(_LOWER_HEX.sub(lambda match: match.group().lower(), form) for form in encoded),
        repr(value)[1:-1],
        escaped,
        escaped.replace("'", "\\'"),
        escaped.replace('"', '\\"'),
    }
    return sorted(forms, key=len, reverse=True)


_LOWER_HEX = re.compile(r"%[0-9A-F]{2}")


# What reads the secret a reference names: resolve_secret, or a stand-in for a draft or a test.
SecretReader = Callable[[str], Secret]


def resolve_secret(ref: str) -> Secret:
    """Return the credential a keyring: or env: reference points at."""
    if ref.startswith("keyring:"):
        return _from_keyring(ref.removeprefix("keyring:"))
    if ref.startswith("env:"):
        return _from_env(ref.removeprefix("env:"))
    if ref.startswith("vault://"):
        raise ConfigError("vault references are not supported yet")
    raise ConfigError(
        f"unknown secret reference {ref!r}: use keyring:<service>/<username> or env:<VARIABLE>"
    )


def _from_keyring(target: str) -> Secret:
    service, _, username = target.partition("/")
    if not service or not username:
        raise ConfigError(f"keyring reference needs <service>/<username>, got {target!r}")
    value = read_keychain(service, username)
    if value is None:
        raise ConfigError(
            f"no keychain entry for service {service!r} and user {username!r}; "
            f"add it with: keyring set {service} {username}"
        )
    return value


def save_secret(service: str, username: str, value: Secret) -> None:
    """Save a credential in the system keychain; KeychainUnavailable if there is none.

    A failed write is refused, never retried in another backend.
    """
    keychain = _keychain()
    try:
        keychain.set_password(service, username, value.reveal())
    except KeyringError as err:
        raise KeychainUnavailable(f"the system keychain could not be written: {err}") from err


def check_keychain() -> None:
    """KeychainUnavailable, saying why, if no system keychain can hold a credential."""
    _keychain()


def _from_env(name: str) -> Secret:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"environment variable {name} is not set")
    return Secret(value)


def _keychain() -> KeyringBackend:
    """This machine's system keychain, from KEYCHAINS only; KeychainUnavailable if none works."""
    for module, name in KEYCHAINS.get(sys.platform, ()):
        try:
            backend: type[KeyringBackend] = getattr(importlib.import_module(module), name)
        except (ImportError, AttributeError):
            continue  # this keyring release has no such class
        if backend.viable:
            return backend()
    raise KeychainUnavailable(NO_KEYCHAIN)


def keychain_entry(ref: str) -> tuple[str, str] | None:
    """The (service, username) a keyring: reference names; None for any other reference."""
    if not ref.startswith("keyring:"):
        return None
    service, _, username = ref.removeprefix("keyring:").partition("/")
    if not service or not username:
        raise ConfigError(f"keyring reference needs <service>/<username>, got {ref!r}")
    return service, username


def secret_saved(ref: str) -> bool:
    """Whether this machine has the secret a keyring: reference names. Never returns the value.

    True for any other reference: an env: variable is read where it is needed, as before.
    """
    entry = keychain_entry(ref)
    return entry is None or read_keychain(*entry) is not None


def read_keychain(service: str, username: str) -> Secret | None:
    """The keychain's value for this entry, or None when there is none. Never logged."""
    keychain = _keychain()
    try:
        value = keychain.get_password(service, username)
    except KeyringError as err:
        raise KeychainUnavailable(f"the system keychain could not be read: {err}") from err
    return None if value is None else Secret(value)


def delete_keychain(service: str, username: str) -> None:
    """Remove the entry from the keychain it is saved in; nothing if there is none."""
    keychain = _keychain()
    try:
        if keychain.get_password(service, username) is not None:
            keychain.delete_password(service, username)
    except KeyringError as err:
        raise KeychainUnavailable(f"the system keychain could not be written: {err}") from err
