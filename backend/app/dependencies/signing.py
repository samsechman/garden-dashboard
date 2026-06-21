import logging

from fastapi import Depends, HTTPException, Request, status

from ..signing import KEY_ID_HEADER, NONCE_HEADER, SIGNATURE_HEADER, TIMESTAMP_HEADER, RequestSigner

_log = logging.getLogger("signing")


def require_signed_request(signer: RequestSigner):
    """
    FastAPI dependency factory.  Usage:

        @router.get("/sensor-data",
                    dependencies=[Depends(require_signed_request(my_signer))])
        def get_data(): ...

    Returns 401 on any signing failure so callers can't distinguish *which*
    check failed (avoids leaking information about what's wrong with their
    request).
    """

    def _verify(request: Request) -> None:
        ts    = request.headers.get(TIMESTAMP_HEADER, "")
        kid   = request.headers.get(KEY_ID_HEADER, "")
        nonce = request.headers.get(NONCE_HEADER, "")
        sig   = request.headers.get(SIGNATURE_HEADER, "")

        if not ts or not kid or not nonce or not sig:
            _log.warning(
                "signature_rejected reason=missing_headers endpoint=%s "
                "has_ts=%s has_kid=%s has_nonce=%s has_sig=%s",
                request.url.path,
                bool(ts), bool(kid), bool(nonce), bool(sig),
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing signature headers.",
            )

        result = signer.verify(request.method, request.url.path, ts, kid, nonce, sig)
        if not result.valid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid request signature.",
            )

    return Depends(_verify)
