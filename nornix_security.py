"""Secure storage for Nornix secrets using the Windows Credential Manager.

The module deliberately has no GUI or application dependencies so it can be
used by both the source build and the PyInstaller executable.
"""
import ctypes
import sys
from ctypes import wintypes

_TARGET = "Nornix/JoobleApiKey"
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


def read_credential():
    """Return the saved Jooble key, or an empty string when unavailable."""
    try:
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
    """Save a secret in Windows Credential Manager. Never writes plaintext files."""
    if not sys.platform.startswith("win") or not isinstance(value, str) or not value:
        return False
    try:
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
