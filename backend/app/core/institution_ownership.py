import hashlib
import secrets
from datetime import timedelta

import dns.exception
import dns.resolver
from fastapi import HTTPException
from jose import JWTError

from app.core.security import create_access_token, decode_access_token


CHALLENGE_PURPOSE = "verify_institution_dns"
CHALLENGE_LIFETIME = timedelta(hours=24)
DNS_RECORD_PREFIX = "_ekeekrta-verification"


def registration_domain(institution_email: str, administrator_email: str) -> str:
    domain = institution_email.rsplit("@", 1)[1].lower()
    if administrator_email.rsplit("@", 1)[1].lower() != domain:
        raise HTTPException(422, "Administrator email must use the institution email domain")
    if not domain.isascii() or len(f"{DNS_RECORD_PREFIX}.{domain}") > 253:
        raise HTTPException(422, "Use an ASCII institution email domain that supports the verification record")
    return domain


def _record_value(nonce: str) -> str:
    return f"ekeekrta-verification={hashlib.sha256(nonce.encode('ascii')).hexdigest()}"


def create_ownership_challenge(institution_email: str, administrator_email: str) -> dict:
    domain = registration_domain(institution_email, administrator_email)
    nonce = secrets.token_urlsafe(32)
    challenge = create_access_token({
        "purpose": CHALLENGE_PURPOSE,
        "institution_email": institution_email,
        "administrator_email": administrator_email,
        "nonce": nonce,
    }, expires_delta=CHALLENGE_LIFETIME)
    return {
        "challenge": challenge,
        "record_name": f"{DNS_RECORD_PREFIX}.{domain}",
        "record_value": _record_value(nonce),
        "expires_in_hours": int(CHALLENGE_LIFETIME.total_seconds() / 3600),
    }


def verify_ownership_challenge(institution_email: str, administrator_email: str, challenge: str) -> None:
    domain = registration_domain(institution_email, administrator_email)
    try:
        claims = decode_access_token(challenge)
    except JWTError:
        raise HTTPException(422, "The verification challenge is invalid or expired. Request a new record.") from None
    nonce = claims.get("nonce")
    if (claims.get("purpose") != CHALLENGE_PURPOSE or not isinstance(nonce, str)
            or claims.get("institution_email") != institution_email
            or claims.get("administrator_email") != administrator_email):
        raise HTTPException(422, "The verification challenge does not match these emails. Request a new record.")

    try:
        records = dns.resolver.resolve(f"{DNS_RECORD_PREFIX}.{domain}.", "TXT", lifetime=4, search=False)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        records = ()
    except dns.exception.DNSException:
        raise HTTPException(503, "The DNS check is temporarily unavailable. Try again shortly.") from None
    expected = _record_value(nonce).encode("ascii")
    if not any(secrets.compare_digest(b"".join(record.strings), expected) for record in records):
        raise HTTPException(422, "The required DNS TXT record is not visible yet. Check its name and value, then try again.")
