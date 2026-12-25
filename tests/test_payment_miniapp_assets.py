from pathlib import Path

STATIC = Path(__file__).parents[1] / "src" / "vpn_bot" / "web" / "static"


def test_payment_miniapp_makes_logo_choices_primary():
    html = (STATIC / "payment.html").read_text(encoding="utf-8")
    assert "Payment Mini App" in html
    assert 'id="methods" aria-live="polite"' in html
    assert "m.logo" in html
    assert "m.display_name} logo" in html


def test_payment_logo_assets_are_present_and_square():
    for name in ("kbz.png", "wave.png", "aya.png"):
        asset = STATIC / "payment-logos" / name
        assert asset.is_file()
        header = asset.read_bytes()[:24]
        assert header[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(header[16:20], "big") == int.from_bytes(header[20:24], "big")
