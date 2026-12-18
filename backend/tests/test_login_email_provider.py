"""Login code emails go through Brevo when BREVO_API_KEY is set, otherwise Resend."""
from __future__ import annotations

from flowradar.users import Users


class _Resp:
    def __init__(self, status: int) -> None:
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def text(self) -> str:
        return "{}"


class _Session:
    def __init__(self, status: int = 201) -> None:
        self.calls: list[tuple[str, dict, dict]] = []
        self.status = status

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append((url, headers, json))
        return _Resp(self.status)


def _users(tmp_path, session, **kw) -> Users:
    return Users("", tmp_path / "u.db", session, **kw)


def test_brevo_request_shape(tmp_path):
    u = _users(tmp_path, None, mail_from="FlowRadar <login@flowradar.dpdns.org>", brevo_key=" xkeysib-test ")
    assert u.can_email
    url, headers, body = u._mail_request("a@b.com", "Hi", "text")
    assert url == "https://api.brevo.com/v3/smtp/email"
    assert headers["api-key"] == "xkeysib-test"
    assert body == {"sender": {"email": "login@flowradar.dpdns.org", "name": "FlowRadar"},
                    "to": [{"email": "a@b.com"}], "subject": "Hi", "textContent": "text"}


def test_brevo_bare_sender_and_brevo_wins_over_resend(tmp_path):
    u = _users(tmp_path, None, mail_from="me@gmail.com", resend_key="re_x", brevo_key="xkeysib-y")
    url, _, body = u._mail_request("a@b.com", "s", "t")
    assert url.startswith("https://api.brevo.com/")
    assert body["sender"] == {"email": "me@gmail.com"}


def test_resend_still_works_without_brevo(tmp_path):
    u = _users(tmp_path, None, mail_from="FlowRadar <login@x.org>", resend_key="re_x")
    url, headers, body = u._mail_request("a@b.com", "s", "t")
    assert url == "https://api.resend.com/emails"
    assert headers == {"Authorization": "Bearer re_x"}
    assert body == {"from": "FlowRadar <login@x.org>", "to": ["a@b.com"], "subject": "s", "text": "t"}


def test_no_key_means_no_email(tmp_path):
    assert not _users(tmp_path, None, mail_from="me@gmail.com").can_email


async def test_code_email_sent_through_brevo(tmp_path):
    s = _Session(201)
    u = _users(tmp_path, s, mail_from="FlowRadar <login@flowradar.dpdns.org>", brevo_key="xkeysib-test")
    await u._send_code("new@example.com", "verify", "1.2.3.4")
    (url, headers, body), = s.calls
    assert url == "https://api.brevo.com/v3/smtp/email" and headers["api-key"] == "xkeysib-test"
    assert body["to"] == [{"email": "new@example.com"}]
    assert "Your FlowRadar code is" in body["textContent"]


async def test_brevo_error_gives_a_plain_message(tmp_path):
    import pytest
    from flowradar.users import UserError
    u = _users(tmp_path, _Session(401), mail_from="me@gmail.com", brevo_key="bad")
    with pytest.raises(UserError, match="couldn't send"):
        await u._send_code("new@example.com", "verify", "1.2.3.4")
