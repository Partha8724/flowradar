from flowradar.server import plans_html


def test_public_prices_follow_checkout():
    state = {"plans": [{"key": "lite", "name": "Lite", "price": 0.99, "days": 30},
                       {"key": "pro", "name": "Pro", "price": 1.99, "days": 30}]}
    upi = {"enabled": True, "prices": {"lite": 127, "pro": 0}}
    html = plans_html(state, upi)
    assert "0.99 USDT" in html and "1.99 USDT" in html
    assert "₹127 by UPI" in html and html.count("by UPI") == 1
    assert "₹" not in plans_html(state)
    assert "₹" not in plans_html(state, {**upi, "enabled": False})
