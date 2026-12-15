#!/usr/bin/env python3
"""Unit tests for meme_server machinery (cooldown, meme_info, fuzzy lookup)."""

import importlib.machinery
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

# Add parent dir so we can import meme_server
sys.path.insert(0, str(Path(__file__).parent.parent))
import meme_server


def _clear_drops():
    if meme_server.DROPS_FILE.exists():
        meme_server.DROPS_FILE.unlink()


def test_cooldown_clear_when_no_drops():
    _clear_drops()
    state = meme_server._cooldown_state()
    assert state["state"] == "clear"
    assert state["threshold"] == 0.0
    assert state["last_drop_secs"] is None
    print("  PASS  cooldown clear on fresh start")


def test_cooldown_tight_immediately_after_drop():
    _clear_drops()
    meme_server._record_drop()
    state = meme_server._cooldown_state()
    assert state["state"] == "tight"
    assert state["threshold"] > 0.7
    print(f"  PASS  cooldown tight after drop (threshold={state['threshold']:.2f})")


def test_cooldown_decays_over_time():
    _clear_drops()
    # Simulate a drop 5 minutes ago
    old_ts = time.time() - 300
    meme_server.DROPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    meme_server.DROPS_FILE.write_text(json.dumps([old_ts]))
    state = meme_server._cooldown_state()
    assert state["state"] == "clear"
    assert state["threshold"] < 0.1
    print(f"  PASS  cooldown clear after 5 min (threshold={state['threshold']:.3f})")
    _clear_drops()


def test_record_drop_keeps_last_20():
    _clear_drops()
    for _ in range(25):
        meme_server._record_drop()
    drops = meme_server._load_drops()
    assert len(drops) == 20
    print("  PASS  drops file capped at 20 entries")
    _clear_drops()


def test_meme_info_exact_match():
    result = json.loads(meme_server.meme_info("surprised-pikachu"))
    assert result["name"] == "surprised-pikachu"
    assert "key" in result
    assert "deploy_when" in result
    assert "too_much_if" in result
    assert "mechanism" in result
    assert isinstance(result["mechanism"], list)
    assert "text_dependent" in result
    print(f"  PASS  meme_info exact match (mechanism={result['mechanism']})")


def test_meme_info_fuzzy_match():
    result = json.loads(meme_server.meme_info("surprised-pikach"))  # typo
    assert result["name"] == "surprised-pikachu"
    print("  PASS  meme_info fuzzy match on typo")


def test_meme_info_not_found():
    result = meme_server.meme_info("totally-made-up-meme-xyz")
    assert "not found" in result
    print("  PASS  meme_info returns not-found for unknown name")


def test_drop_meme_not_found_message():
    _clear_drops()
    result = meme_server.drop_meme("definitely-not-a-meme")
    assert "not found" in result
    assert "meme_info" in result
    print("  PASS  drop_meme not-found message references meme_info")


def test_drop_meme_renders_and_records_drop():
    _clear_drops()
    with (
        patch.object(meme_server, "_resolve_img_url", return_value="https://media.tenor.com/x.gif"),
        patch.object(meme_server, "_cached_gif", return_value="/nonexistent/test.gif"),
        patch.object(meme_server, "_render_delayed"),
    ):
        result = meme_server.drop_meme("success-kid")
    assert "success-kid" in result
    drops = meme_server._load_drops()
    assert len(drops) == 1
    print(f"  PASS  drop_meme renders and records drop (result={result!r})")
    _clear_drops()


def test_drop_meme_cooldown_warning():
    _clear_drops()
    meme_server._record_drop()  # simulate recent drop
    with (
        patch.object(meme_server, "_resolve_img_url", return_value="https://media.tenor.com/x.gif"),
        patch.object(meme_server, "_cached_gif", return_value="/nonexistent/test.gif"),
        patch.object(meme_server, "_render_delayed"),
    ):
        result = meme_server.drop_meme("this-is-fine")
    assert "cooldown" in result
    assert "⚠️" in result, f"expected tight cooldown warning (⚠️), got: {result!r}"
    print(f"  PASS  drop_meme shows cooldown after recent drop (result={result!r})")
    _clear_drops()


def test_all_memes_have_mechanism():
    memes = meme_server._load_db()
    missing = [m["name"] for m in memes if not m.get("mechanism")]
    assert not missing, f"Missing mechanism: {missing}"
    print(f"  PASS  all {len(memes)} memes have mechanism field")


def test_all_memes_have_alt_text():
    memes = meme_server._load_db()
    missing = [m["name"] for m in memes if not m.get("alt_text")]
    assert not missing, f"Missing alt_text: {missing}"
    print(f"  PASS  all {len(memes)} memes have alt_text field")


def test_meme_info_includes_alt_text():
    result = json.loads(meme_server.meme_info("surprised-pikachu"))
    assert "alt_text" in result, "meme_info should include alt_text"
    assert result["alt_text"], "alt_text should be non-empty"
    print("  PASS  meme_info includes alt_text")


def test_list_memes_carries_the_whole_roster():
    """list_memes is the roster's only home now that CLAUDE.md no longer carries
    it, so every meme must appear with its key, and the legend and worked
    examples must come along — that guidance lives nowhere else."""
    result = meme_server.list_memes()
    memes = meme_server._load_db()
    assert f"{len(memes)} memes." in result, "roster is missing its count header"
    for m in memes:
        assert m["name"] in result, f"{m['name']} missing from the roster table"
        key = m.get("key", "")
        if key:
            assert key[:40] in result, f"{m['name']} listed without its key"
    for legend in ("incongruity", "benign_violation", "superiority", "relief"):
        assert legend in result, f"mechanism legend missing {legend}"
    assert "Non-drops" in result, "worked examples missing from list_memes"
    print(f"  PASS  list_memes carries all {len(memes)} memes, the legend, and the examples")


def test_cached_gif_rejects_bad_host():
    """_cached_gif must refuse unknown hosts to prevent SSRF."""
    try:
        meme_server._cached_gif("test", "https://evil.example.com/x.gif")
        raise AssertionError("should have raised ValueError")
    except ValueError as e:
        assert "untrusted" in str(e).lower() or "Refusing" in str(e)
    print("  PASS  _cached_gif rejects unknown host")


def test_cached_gif_accepts_trusted_hosts():
    """_cached_gif should accept all known image CDNs."""
    from unittest.mock import MagicMock, patch

    trusted = [
        "https://media1.tenor.com/a.gif",
        "https://media.giphy.com/a.gif",
        "https://i.imgur.com/a.gif",
        "https://i.kym-cdn.com/a.gif",
    ]
    for url in trusted:
        dest = meme_server.GIF_CACHE / "test-trust.gif"
        dest.unlink(missing_ok=True)
        mock_response = MagicMock()
        mock_response.__enter__ = lambda s: s
        mock_response.__exit__ = MagicMock(return_value=False)
        mock_response.read.return_value = b"GIF89a"
        with patch("meme_server.urllib.request.urlopen", return_value=mock_response):
            meme_server._cached_gif("test-trust", url)
        dest.unlink(missing_ok=True)
    print(f"  PASS  _cached_gif accepts all {len(trusted)} trusted hosts")


def test_find_returns_none_for_unknown():
    memes = meme_server._load_db()
    result = meme_server._find(memes, "zzzz-completely-unknown-xyz")
    assert result is None
    print("  PASS  _find returns None for completely unknown name")


def test_find_exact_over_fuzzy():
    """Exact match must win even when another name is also close."""
    memes = meme_server._load_db()
    result = meme_server._find(memes, "doge")
    assert result is not None and result["name"] == "doge"
    print("  PASS  _find exact match 'doge' wins over fuzzy candidates")


def test_parent_death_signal_noop_off_linux():
    """On non-Linux, the parent-death guard is a no-op and returns False."""
    import sys as _sys

    orig = meme_server.sys.platform
    try:
        meme_server.sys.platform = "darwin"
        assert meme_server._install_parent_death_signal() is False
    finally:
        meme_server.sys.platform = orig
    _ = _sys  # keep import used
    print("  PASS  parent-death guard is a no-op off Linux")


def test_parent_death_signal_calls_prctl_on_linux():
    """On Linux, it must call prctl(PR_SET_PDEATHSIG=1, SIGTERM=15) and report success."""
    from unittest.mock import MagicMock, patch

    calls = []

    fake_libc = MagicMock()

    def _prctl(opt, sig, *rest):
        calls.append((opt, sig))
        return 0  # success

    fake_libc.prctl = _prctl

    with (
        patch.object(meme_server.sys, "platform", "linux"),
        patch("ctypes.CDLL", return_value=fake_libc),
        patch.object(meme_server.os, "getppid", return_value=4242),  # live parent
    ):
        ok = meme_server._install_parent_death_signal()

    assert ok is True, "should return True on successful prctl"
    assert calls == [(1, 15)], f"expected prctl(PR_SET_PDEATHSIG=1, SIGTERM=15), got {calls}"
    print("  PASS  parent-death guard calls prctl(PR_SET_PDEATHSIG, SIGTERM) on Linux")


# ── install ───────────────────────────────────────────────────────────────────


def _load_cli():
    path = str(Path(__file__).parent.parent / "meme")
    loader = importlib.machinery.SourceFileLoader("meme_cli", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("meme_cli", loader))
    loader.exec_module(module)
    return module


def _install_into(home: Path):
    """Run the installer against a throwaway home, with uv and claude absent."""
    cli = _load_cli()
    with (
        patch.object(cli.Path, "home", return_value=home),
        patch.object(cli.shutil, "which", return_value=None),
    ):
        cli.cmd_install()


def test_server_instructions_name_the_tool():
    assert "drop_meme" in (meme_server.mcp.instructions or "")


def test_install_creates_no_claude_md():
    with tempfile.TemporaryDirectory() as d:
        _install_into(Path(d))
        assert not (Path(d) / ".claude" / "CLAUDE.md").exists()


def test_install_clears_block_from_older_version():
    with tempfile.TemporaryDirectory() as d:
        md = Path(d) / ".claude" / "CLAUDE.md"
        md.parent.mkdir()
        md.write_text(
            "# Mine\n\n<!-- BEGIN meme-server-guidance -->\nold\n"
            "<!-- END meme-server-guidance -->\n\n## Also mine\n"
        )
        _install_into(Path(d))
        assert md.read_text() == "# Mine\n\n## Also mine\n"


def test_remove_block_leaves_unclosed_block_alone():
    cli = _load_cli()
    with tempfile.TemporaryDirectory() as d:
        md = Path(d) / "CLAUDE.md"
        text = "<!-- BEGIN meme-server-guidance -->\nno end marker\n"
        md.write_text(text)
        assert not cli._remove_guidance_block(md)
        assert md.read_text() == text


if __name__ == "__main__":
    tests = [
        test_cooldown_clear_when_no_drops,
        test_cooldown_tight_immediately_after_drop,
        test_cooldown_decays_over_time,
        test_record_drop_keeps_last_20,
        test_meme_info_exact_match,
        test_meme_info_fuzzy_match,
        test_meme_info_not_found,
        test_drop_meme_not_found_message,
        test_drop_meme_renders_and_records_drop,
        test_drop_meme_cooldown_warning,
        test_all_memes_have_mechanism,
        test_all_memes_have_alt_text,
        test_meme_info_includes_alt_text,
        test_list_memes_carries_the_whole_roster,
        test_cached_gif_rejects_bad_host,
        test_cached_gif_accepts_trusted_hosts,
        test_find_returns_none_for_unknown,
        test_find_exact_over_fuzzy,
        test_parent_death_signal_noop_off_linux,
        test_parent_death_signal_calls_prctl_on_linux,
        test_server_instructions_name_the_tool,
        test_install_creates_no_claude_md,
        test_install_clears_block_from_older_version,
        test_remove_block_leaves_unclosed_block_alone,
    ]

    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except Exception as e:
            print(f"  FAIL  {t.__name__}: {e}")
            failed += 1

    print(f"\n{passed}/{passed + failed} passed")
    sys.exit(0 if failed == 0 else 1)
