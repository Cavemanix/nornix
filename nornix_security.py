"""Secure storage for Nornix secrets using native desktop credential stores.

Windows uses Credential Manager, macOS uses the login Keychain, and other
platforms return False so the app can use its documented local fallback.
The module deliberately has no GUI or application dependencies.
"""
import ctypes
import sys
import subprocess
import shlex
from ctypes import wintypes

# Keep the service/account pair stable so upgrades can find existing credentials.
_TARGET = "Nornix/JoobleApiKey"
_ACCOUNT = "Nornix"
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2
_ERROR_NOT_FOUND = 1168


class _CredentialW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _advapi32():
    if not sys.platform.startswith("win"):
        return None
    return ctypes.WinDLL("Advapi32.dll", use_last_error=True)


def _mac_security(*args, input_text=None):
    """Call the built-in macOS Keychain utility without invoking a shell."""
    return subprocess.run(
        ["/usr/bin/security", *args],
        input=input_text,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def read_credential():
    """Return the saved Jooble key, or an empty string when unavailable."""
    try:
        if sys.platform == "darwin":
            result = _mac_security("find-generic-password", "-a", _ACCOUNT, "-s", _TARGET, "-w")
            return result.stdout.rstrip("\r\n") if result.returncode == 0 else ""
        api = _advapi32()
        if api is None:
            return ""
        api.CredReadW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            ctypes.POINTER(ctypes.POINTER(_CredentialW)),
        ]
        api.CredReadW.restype = wintypes.BOOL
        api.CredFree.argtypes = [ctypes.c_void_p]
        api.CredFree.restype = None
        credential = ctypes.POINTER(_CredentialW)()
        if not api.CredReadW(_TARGET, _CRED_TYPE_GENERIC, 0, ctypes.byref(credential)):
            return ""
        try:
            item = credential.contents
            if not item.CredentialBlob or not item.CredentialBlobSize:
                return ""
            raw = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize)
            return raw.decode("utf-16-le")
        finally:
            api.CredFree(credential)
    except Exception:
        return ""


def write_credential(value):
    """Save a secret in the native credential store. Never writes plaintext files on supported platforms."""
    if not isinstance(value, str) or not value:
        return False
    try:
        if sys.platform == "darwin":
            # Use security's interactive mode so the API key is not exposed in
            # process arguments. Keys with newlines/non-ASCII cannot safely be
            # round-tripped by the security CLI's text output.
            if (len(value) > 5000 or not value.isascii()
                    or any(ord(char) < 32 or ord(char) > 126 for char in value)):
                return False
            command = "add-generic-password -U -a " + shlex.quote(_ACCOUNT)
            command += " -s " + shlex.quote(_TARGET) + " -w " + shlex.quote(value)
            result = _mac_security("-i", input_text=command + "\n")
            return result.returncode == 0
        if not sys.platform.startswith("win"):
            return False
        raw = value.encode("utf-16-le")
        if len(raw) > 5120:
            return False
        api = _advapi32()
        if api is None:
            return False
        api.CredWriteW.argtypes = [ctypes.POINTER(_CredentialW), wintypes.DWORD]
        api.CredWriteW.restype = wintypes.BOOL
        blob = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        item = _CredentialW()
        item.Flags = 0
        item.Type = _CRED_TYPE_GENERIC
        item.TargetName = _TARGET
        item.Comment = "Nornix Jooble API key"
        item.CredentialBlobSize = len(raw)
        item.CredentialBlob = ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte))
        item.Persist = _CRED_PERSIST_LOCAL_MACHINE
        item.AttributeCount = 0
        item.Attributes = None
        item.TargetAlias = None
        item.UserName = "Nornix"
        return bool(api.CredWriteW(ctypes.byref(item), 0))
    except Exception:
        return False


def delete_credential():
    """Delete the saved key. Missing credentials count as an already-clean state."""
    try:
        if sys.platform == "darwin":
            result = _mac_security("delete-generic-password", "-a", _ACCOUNT, "-s", _TARGET)
            if result.returncode == 0:
                return True
            return "could not be found" in result.stderr.lower() or "item not found" in result.stderr.lower()
        api = _advapi32()
        if api is None:
            return False
        api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        api.CredDeleteW.restype = wintypes.BOOL
        ctypes.set_last_error(0)
        if api.CredDeleteW(_TARGET, _CRED_TYPE_GENERIC, 0):
            return True
        return ctypes.get_last_error() == _ERROR_NOT_FOUND
    except Exception:
        return False
