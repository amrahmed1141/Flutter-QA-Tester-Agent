from flutter_qa.util import redact


def test_registered_value_is_masked() -> None:
    redact.register("s3cr3t-value")
    assert redact.redact("token=s3cr3t-value end") == "token=[REDACTED] end"


def test_short_and_empty_values_are_ignored() -> None:
    redact.register("abc")
    redact.register(None)
    redact.register("   ")
    assert redact.redact("abc") == "abc"


def test_register_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("QA_PASSWORD", "hunter2-hunter2")
    monkeypatch.delenv("QA_MISSING", raising=False)
    assert redact.register_env(["QA_PASSWORD", "QA_MISSING"]) == ["QA_PASSWORD"]
    assert "hunter2" not in redact.redact("login with hunter2-hunter2")


def test_jwt_bearer_email_phone() -> None:
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    text = (
        f"Authorization: Bearer abcdefgh12345678 jwt={jwt} mail amr@example.com "
        "phone +20 100 123 4567 local 01001234567"
    )
    out = redact.redact(text)
    assert "abcdefgh12345678" not in out and "Bearer [REDACTED:token]" in out
    assert jwt not in out and "[REDACTED:jwt]" in out
    assert "amr@example.com" not in out and "[REDACTED:email]" in out
    assert "+20 100 123 4567" not in out and "01001234567" not in out
    assert out.count("[REDACTED:phone]") == 2


def test_logcat_prefix_is_not_mistaken_for_a_phone() -> None:
    line = "12-27 11:30:01.123  4321  4350 I flutter : hello"
    assert redact.redact(line) == line


def test_empty_text() -> None:
    assert redact.redact("") == ""
