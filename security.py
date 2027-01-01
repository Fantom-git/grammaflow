"""Windows DPAPI secret protection for GrammaFlow API keys (zero external dependencies)."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import sys
from typing import Optional

DPAPI_PREFIX = "dpapi:"
_DPAPI_ENTROPY = b"GrammaFlow.DPAPI.v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def is_encrypted_secret(value: str) -> bool:
    """Return True if a stored secret string uses the DPAPI envelope."""
    return isinstance(value, str) and value.startswith(DPAPI_PREFIX)


def is_dpapi_available() -> bool:
    """Return True when native Windows DPAPI is available."""
    return sys.platform == "win32"


if sys.platform == "win32":

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL

    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL

    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _make_blob(raw: bytes) -> tuple[_DATA_BLOB, Optional[ctypes.Array]]:
        if not raw:
            return _DATA_BLOB(0, None), None
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        return blob, buf

    def _dpapi_protect(data: bytes) -> bytes:
        in_blob, _in_buf = _make_blob(data)
        ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "GrammaFlow Secret",
            ctypes.byref(ent_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError(f"CryptProtectData failed (winerr={ctypes.get_last_error()})")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            if out_blob.pbData:
                _kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))

    def _dpapi_unprotect(data: bytes) -> bytes:
        in_blob, _in_buf = _make_blob(data)
        ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(ent_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError(f"CryptUnprotectData failed (winerr={ctypes.get_last_error()})")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            if out_blob.pbData:
                _kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))

else:

    def _dpapi_protect(data: bytes) -> bytes:
        raise RuntimeError("Windows DPAPI is not available on this platform.")

    def _dpapi_unprotect(data: bytes) -> bytes:
        raise RuntimeError("Windows DPAPI is not available on this platform.")


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret using current-user Windows DPAPI (idempotent for prefixed values)."""
    if not plaintext:
        return ""
    if is_encrypted_secret(plaintext):
        return plaintext
    if not is_dpapi_available():
        return plaintext
    try:
        protected = _dpapi_protect(plaintext.encode("utf-8"))
        return DPAPI_PREFIX + base64.b64encode(protected).decode("ascii")
    except Exception:
        return plaintext


def decrypt_secret(stored: str) -> str:
    """Decrypt a DPAPI-protected secret, passing through legacy plaintext seamlessly."""
    if not stored:
        return ""
    if not is_encrypted_secret(stored):
        return stored
    if not is_dpapi_available():
        return ""
    encoded = stored[len(DPAPI_PREFIX) :]
    try:
        raw = base64.b64decode(encoded.encode("ascii"), validate=True)
        return _dpapi_unprotect(raw).decode("utf-8")
    except Exception:
        return ""
