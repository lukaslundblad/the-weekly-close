"""Verify HTTPS certificates with the operating system's trust store.

Python's own ``ssl`` module only sees the certificates OpenSSL can find. On
Windows that can miss the root a site needs (``CERTIFICATE_VERIFY_FAILED:
unable to get local issuer certificate``), and every urllib call (Riksbank,
Finansinspektionen, Cision, Gemini, ntfy) then fails. ``truststore`` makes
``ssl`` ask Windows, macOS or Linux to verify instead, the way a browser
does. yfinance uses its own HTTP client and is not affected.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_done = False


def use_system_certificates() -> bool:
    """Switch ``ssl`` to the system trust store once per process; never raises.

    Returns True when the system store is in use. When truststore can't load,
    Python's default verification stays in place (still verifying, never off).
    """
    global _done
    if _done:
        return True
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception as exc:  # an old OS or missing package: keep the default
        log.warning("using Python's default certificate check: %r", exc)
        return False
    _done = True
    return True
