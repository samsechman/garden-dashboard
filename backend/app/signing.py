"""
HMAC-SHA256 request signing.

Outbound (signing):
    signer = RequestSigner(key_id="weather", secret="...")
    headers = signer.sign("GET", "/api/forecast")
    httpx.get(url, headers=headers)

Inbound (verification):
    result = signer.verify(
        method     = request.method,
        endpoint   = request.url.path,
        ts_header  = request.headers.get(TIMESTAMP_HEADER, ""),
        kid_header = request.headers.get(KEY_ID_HEADER, ""),
        nonce_header = request.headers.get(NONCE_HEADER, ""),
        sig_header = request.headers.get(SIGNATURE_HEADER, ""),
    )
    if not result.valid:
        raise 401

Add a new external API by instantiating a fresh RequestSigner with its own
key_id/secret pair — nothing else changes.
"""

import hashlib
import hmac
import logging
import secrets
import threading
import time
from dataclasses import dataclass

TIMESTAMP_HEADER = "X-Timestamp"
KEY_ID_HEADER    = "X-Key-Id"
NONCE_HEADER     = "X-Nonce"
SIGNATURE_HEADER = "X-Signature"

MAX_AGE_SECONDS = 60

_log = logging.getLogger("signing")


@dataclass(frozen=True)
class SignatureResult:
    valid: bool
    # One of: "ok" | "expired" | "bad_timestamp" | "wrong_key" | "invalid_signature" | "replay"
    reason: str


def _build_message(method: str, timestamp: int, endpoint: str, key_id: str, nonce: str) -> bytes:
    return f"{method.upper()}:{timestamp}:{endpoint}:{key_id}:{nonce}".encode()


def _hmac_hex(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


class RequestSigner:
    """
    One instance per key/secret pair.  Thread-safe via an internal lock on the
    nonce store; all other state is immutable after __init__.
    """

    def __init__(
        self,
        key_id: str,
        secret: str,
        max_age_seconds: int = MAX_AGE_SECONDS,
    ) -> None:
        if not key_id:
            raise ValueError("key_id must not be empty.")
        if not secret:
            raise ValueError("secret must not be empty.")
        self.key_id = key_id
        self._secret = secret
        self.max_age_seconds = max_age_seconds
        # nonce → expiry timestamp (float). Guarded by _nonce_lock.
        self._seen_nonces: dict[str, float] = {}
        self._nonce_lock = threading.Lock()

    # ── Outbound ──────────────────────────────────────────────────────────────

    def sign(
        self,
        method: str,
        endpoint: str,
        timestamp: int | None = None,
        nonce: str | None = None,
    ) -> dict[str, str]:
        """
        Return the four signing headers to attach to an outbound HTTP request.

        ``timestamp`` and ``nonce`` are exposed for testing; leave them None in
        production to use the current UTC epoch and a fresh random nonce.
        """
        ts = timestamp if timestamp is not None else int(time.time())
        n  = nonce    if nonce    is not None else secrets.token_hex(16)
        sig = _hmac_hex(self._secret, _build_message(method, ts, endpoint, self.key_id, n))
        return {
            TIMESTAMP_HEADER: str(ts),
            KEY_ID_HEADER:    self.key_id,
            NONCE_HEADER:     n,
            SIGNATURE_HEADER: sig,
        }

    # ── Inbound ───────────────────────────────────────────────────────────────

    def verify(
        self,
        method: str,
        endpoint: str,
        ts_header: str,
        kid_header: str,
        nonce_header: str,
        sig_header: str,
    ) -> SignatureResult:
        """
        Verify a signed inbound request.

        Check order: key_id → timestamp parse → timestamp window → HMAC →
        nonce (replay). The nonce is only stored on cryptographically valid
        signatures so an attacker cannot exhaust the nonce store with garbage.

        All failures are logged as warnings so anomalous traffic is always
        captured server-side.  Returns a :class:`SignatureResult` so callers can
        act on the reason without parsing log messages.
        """
        # 1. key_id must match this signer's identity
        if kid_header != self.key_id:
            _log.warning(
                "signature_rejected reason=wrong_key endpoint=%s presented_kid=%s expected_kid=%s",
                endpoint, kid_header, self.key_id,
            )
            return SignatureResult(valid=False, reason="wrong_key")

        # 2. Timestamp must be a parseable integer
        try:
            ts = int(ts_header)
        except (ValueError, TypeError):
            _log.warning(
                "signature_rejected reason=bad_timestamp endpoint=%s raw_ts=%r",
                endpoint, ts_header,
            )
            return SignatureResult(valid=False, reason="bad_timestamp")

        # 3. Timestamp must be within the allowed window
        age = int(time.time()) - ts
        if abs(age) > self.max_age_seconds:
            _log.warning(
                "signature_rejected reason=expired endpoint=%s age_seconds=%d",
                endpoint, age,
            )
            return SignatureResult(valid=False, reason="expired")

        # 4. Constant-time HMAC comparison — guards against timing side-channels
        expected = _hmac_hex(self._secret, _build_message(method, ts, endpoint, self.key_id, nonce_header))
        if not hmac.compare_digest(expected, sig_header):
            _log.warning(
                "signature_rejected reason=invalid_signature endpoint=%s",
                endpoint,
            )
            return SignatureResult(valid=False, reason="invalid_signature")

        # 5. Nonce check — replay detection. Only reached for cryptographically
        #    valid signatures to prevent nonce-store exhaustion via bad sigs.
        if not self._add_nonce(nonce_header, ts):
            _log.warning(
                "signature_rejected reason=replay endpoint=%s",
                endpoint,
            )
            return SignatureResult(valid=False, reason="replay")

        return SignatureResult(valid=True, reason="ok")

    # ── Nonce store ───────────────────────────────────────────────────────────

    def _add_nonce(self, nonce: str, ts: int) -> bool:
        """
        Record *nonce* as seen.  Returns True if it is new, False if already seen.
        Expires nonces at ts + 2 * max_age_seconds; by that point the timestamp
        window check would reject any replay anyway.
        """
        expire_at = float(ts) + self.max_age_seconds * 2
        with self._nonce_lock:
            self._purge_expired(time.time())
            if nonce in self._seen_nonces:
                return False
            self._seen_nonces[nonce] = expire_at
            return True

    def _purge_expired(self, now: float) -> None:
        self._seen_nonces = {k: v for k, v in self._seen_nonces.items() if v > now}
