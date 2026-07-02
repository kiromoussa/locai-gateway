from locai_gateway.redact import apply, redact_messages, scan


def test_scan_detects_email_and_ssn():
    result = scan("contact me at a@b.com, ssn 123-45-6789")
    assert "email" in result.matched_types
    assert "ssn" in result.matched_types
    assert "a@b.com" not in result.redacted_text
    assert "123-45-6789" not in result.redacted_text


def test_apply_off_mode_is_a_noop():
    text, matched, blocked = apply("email a@b.com", "off")
    assert text == "email a@b.com"
    assert matched == []
    assert blocked is False


def test_apply_mask_mode_redacts_and_reports():
    text, matched, blocked = apply("email a@b.com", "mask")
    assert "a@b.com" not in text
    assert matched == ["email"]
    assert blocked is False


def test_apply_block_mode_flags_without_forwarding():
    text, matched, blocked = apply("email a@b.com", "block")
    assert matched == ["email"]
    assert blocked is True


def test_redact_messages_walks_string_and_block_content():
    messages = [
        {"role": "user", "content": "my email is a@b.com"},
        {"role": "user", "content": [{"type": "text", "text": "call 555-123-4567"}]},
    ]
    out, matched, blocked = redact_messages(messages, "mask")
    assert "a@b.com" not in out[0]["content"]
    assert "555-123-4567" not in out[1]["content"][0]["text"]
    assert set(matched) == {"email", "phone_us"}
    assert blocked is False
