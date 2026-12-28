import pytest

from oncall.redact import redact

# A made-up token, joined here because secret scanners take a whole one for real.
JWT_PARTS = ["eyJhbGciOiJFUzI1NiJ9", "eyJzdWIiOiIxIn0", "c2lnbmF0dXJl"]
JWT = ".".join(JWT_PARTS)


@pytest.mark.parametrize(
    "secret, text",
    [
        ("nam.h+x@mail.example.com", "email sent successfully to nam.h+x@mail.example.com"),
        ("203.113.5.77", '"remote#addr":"203.113.5.77"'),
        ("2402:800:61c7::1f", "request from 2402:800:61c7::1f refused"),
        ("203.113.5.77", "from ::ffff:203.113.5.77"),
        (JWT, f"invalid token {JWT}"),
        ("abc123def", "Authorization: Bearer abc123def"),
        ("hunter2", "connecting with password=hunter2 now"),
        ("hunter2", '{"password":"hunter2","user":"vod"}'),
        ("hunter2", "dial postgres://vod_user:hunter2@db:5432/vod"),
        ("s3cr3tvalue", "GET /auth/google/callback?access_token=s3cr3tvalue&x=1"),
        ("8f14e45fceea", "refresh token: 8f14e45fceea"),
    ],
)
def test_private_data_is_removed(secret, text):
    assert secret not in redact(text)


@pytest.mark.parametrize(
    "text",
    [
        "14:02:11 vod started, version 1.36.4",
        "2026-12-28T04:47:20Z timeout after 5.0.1",
        'password authentication failed for user "vod_user"',
        "failed to refresh token: connection refused",
        "dial tcp 172.29.0.5:5432: connect: connection refused",
        "listening on 127.0.0.1:8000 and [::1]:8000",
        "requestId 5d3b4c4e-2f6a-4a51-9d0e-0a7c8d1e2f3b",
        "traceId 4bf92f3577b34da6a3ce929d0e0e4736",
    ],
)
def test_useful_text_stays(text):
    assert redact(text) == text
