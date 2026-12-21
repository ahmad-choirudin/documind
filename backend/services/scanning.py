"""Optional malware scanning of uploads through a ClamAV daemon (clamd).

Disabled unless CLAMAV_HOST is set. Uses clamd's INSTREAM protocol over TCP,
so no extra Python dependency is needed.
"""
import logging
import socket
import struct

logger = logging.getLogger(__name__)

CHUNK_SIZE = 64 * 1024


class MalwareDetected(Exception):
    """The scanner reported the file as infected."""


class ScannerUnavailable(Exception):
    """The scanner could not be reached or gave an unusable answer."""


def scan_stream(fileobj, host, port=3310, timeout=10):
    """Send a file-like object to clamd. Returns None if clean."""
    reply = b""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(b"zINSTREAM\0")
            fileobj.seek(0)
            while True:
                chunk = fileobj.read(CHUNK_SIZE)
                if not chunk:
                    break
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            while b"\0" not in reply and b"\n" not in reply:
                data = sock.recv(4096)
                if not data:
                    break
                reply += data
    except OSError as exc:
        raise ScannerUnavailable(str(exc)) from exc
    finally:
        try:
            fileobj.seek(0)
        except (OSError, ValueError):
            pass

    text = reply.strip(b"\0\n ").decode("utf-8", errors="replace")
    if text.endswith("OK"):
        return None
    if text.endswith("FOUND"):
        raise MalwareDetected(text)
    raise ScannerUnavailable(f"Unexpected scanner reply: {text or 'empty'}")


def scan_upload(upload):
    """Scan an uploaded file according to Django settings."""
    from django.conf import settings

    host = getattr(settings, "CLAMAV_HOST", "")
    if not host:
        return None
    try:
        return scan_stream(
            upload,
            host,
            getattr(settings, "CLAMAV_PORT", 3310),
            getattr(settings, "CLAMAV_TIMEOUT", 10),
        )
    except ScannerUnavailable:
        if getattr(settings, "SCAN_FAIL_CLOSED", True):
            raise
        logger.warning("Malware scanner unavailable; accepting upload (SCAN_FAIL_CLOSED=False).")
        return None
