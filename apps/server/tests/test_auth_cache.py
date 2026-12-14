from fastapi import HTTPException
import pytest

from app.auth import (
    create_jwt_token,
    decode_jwt_token,
    hash_password,
    verify_password,
)


def test_jwt_roundtrip_and_type_validation():
    token, exp = create_jwt_token(
        "11111111-1111-1111-1111-111111111111",
        "user@example.com",
        token_type="access",
        token_version=3,
    )
    assert exp > 0
    payload = decode_jwt_token(token, expected_type="access")
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["email"] == "user@example.com"
    assert payload["ver"] == 3

    with pytest.raises(HTTPException) as exc_info:
        decode_jwt_token(token, expected_type="refresh")
    assert exc_info.value.status_code == 401


def test_jwt_rejects_expired_and_tampered_tokens():
    expired_token, _ = create_jwt_token(
        "11111111-1111-1111-1111-111111111111",
        "user@example.com",
        ttl_sec=-10,
    )
    with pytest.raises(HTTPException) as exc_info:
        decode_jwt_token(expired_token, expected_type="access")
    assert exc_info.value.status_code == 401

    tampered = expired_token[:-4] + "aaaa"
    with pytest.raises(HTTPException) as exc_info2:
        decode_jwt_token(tampered, expected_type="access")
    assert exc_info2.value.status_code == 401


def test_scrypt_password_hash_and_verify():
    hashed = hash_password("strong-pass-123")
    assert hashed.startswith("scrypt$")
    assert verify_password("strong-pass-123", hashed) is True
    assert verify_password("wrong-pass", hashed) is False
    assert verify_password("strong-pass-123", "invalid-format") is False
