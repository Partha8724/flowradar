"""Deleting an account (Google Play requires an in-app way to do it): password asked again, everything removed."""
from __future__ import annotations

import pytest

from flowradar.users import UserError, Users, _hash_pw


async def _signed_in(tmp_path):
    u = Users("", tmp_path / "u.db", None)
    await u._q("INSERT INTO users (id, email, pw, verified, created) VALUES (?, ?, ?, 1, 0)",
               ("uid1", "a@example.com", _hash_pw("right password 1")))
    await u._q("INSERT INTO user_licenses (license_id, user_id, plan, exp, created) VALUES ('lic1', 'uid1', 'pro', 0, 0)")
    await u._q("INSERT INTO user_codes (email, purpose, code, expires) VALUES ('a@example.com', 'reset', 'x', 9999999999)")
    token = await u._new_session("uid1", "1.2.3.4")
    return u, token


async def test_wrong_password_deletes_nothing(tmp_path):
    u, token = await _signed_in(tmp_path)
    user = await u.user_for(token)
    with pytest.raises(UserError, match="password"):
        await u.delete_account(user, "wrong password")
    assert await u.user_for(token) is not None
    assert await u.get("uid1") is not None


async def test_delete_removes_account_sessions_codes_and_links(tmp_path):
    u, token = await _signed_in(tmp_path)
    other_token = await u._new_session("uid1", "5.6.7.8")
    user = await u.user_for(token)
    await u.delete_account(user, "right password 1")
    assert await u.get("uid1") is None
    assert await u.user_for(token) is None and await u.user_for(other_token) is None
    assert await u._q("SELECT * FROM user_licenses WHERE user_id = 'uid1'", fetch=True) == []
    assert await u._q("SELECT * FROM user_codes WHERE email = 'a@example.com'", fetch=True) == []


async def test_trial_stays_used_after_delete_and_sign_up_again(tmp_path):
    u, token = await _signed_in(tmp_path)
    user = await u.user_for(token)
    await u.mark_trial(user)
    await u.delete_account(await u.user_for(token), "right password 1")
    u._reserve_send = lambda email, ip: None
    u._send_later = lambda email, purpose, ip: None
    await u.sign_up("a@example.com", "another password 2", "1.2.3.4")
    again = await u._user_by_email("a@example.com")
    assert again is not None and again["trial_used"] == 1
    # an email that never had a trial starts fresh
    await u.sign_up("b@example.com", "another password 2", "1.2.3.4")
    assert (await u._user_by_email("b@example.com"))["trial_used"] == 0


def test_payment_log_forgets_a_deleted_accounts_email():
    from flowradar.payments import Payments
    from tests.test_payments import cfg_on
    p = Payments(cfg_on())
    p.paid_log = [{"tx": "t1", "email": "a@example.com", "amount": 9.99},
                  {"tx": "t2", "email": "b@example.com", "amount": 5.99}]
    assert p.forget_email("a@example.com") == 1
    assert p.paid_log == [{"tx": "t1", "amount": 9.99}, {"tx": "t2", "email": "b@example.com", "amount": 5.99}]
    assert p.forget_email("") == 0
