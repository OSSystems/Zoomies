"""PIN hashes in the crypt(3) format of /etc/shadow, through libxcrypt.

Python no longer ships a crypt module, so libxcrypt is called directly.
"""

import ctypes
import hmac
import os

_libcrypt = None


def _lib():
    global _libcrypt
    if _libcrypt is None:
        lib = ctypes.CDLL(os.environ.get("ZOOMIES_LIBCRYPT", "libcrypt.so.2"))
        lib.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        lib.crypt.restype = ctypes.c_char_p
        lib.crypt_gensalt.argtypes = [ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_int]
        lib.crypt_gensalt.restype = ctypes.c_char_p
        _libcrypt = lib
    return _libcrypt


def usable(stored):
    """Whether the hash can match anything: "!" and "*" lock an account."""
    return bool(stored) and not stored.startswith(("!", "*"))


def matches(secret, stored):
    if not secret or not usable(stored):
        return False
    result = _lib().crypt(str(secret).encode(), stored.encode())
    # A failed crypt() answers "*0" or "*1", which never equals a usable hash.
    return bool(result) and hmac.compare_digest(result, stored.encode())


def new(secret):
    """A yescrypt hash of the secret with a fresh random salt."""
    lib = _lib()
    # No random bytes given: libxcrypt takes them from the kernel.
    setting = lib.crypt_gensalt(b"$y$", 0, None, 0)
    if not setting:
        raise OSError("crypt_gensalt failed")
    result = lib.crypt(str(secret).encode(), setting)
    if not result or not usable(result.decode()):
        raise OSError("crypt failed")
    return result.decode()
