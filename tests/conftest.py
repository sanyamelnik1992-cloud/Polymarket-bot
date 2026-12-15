"""Suite-wide fixtures. reports/137: the shared day fuse (risk.peer_state_files) is OFF in tests: the live configs name the server's real
state files under data/state/, and the deploy gate runs this suite in the server's repo, so on a losing day every test that builds a bot
from a live config would be blocked (14 Dec: the first deploy of the fuse was rolled back for that). tests/test_lock_peer_fuse.py
switches it on for itself with its own temporary files."""
import pytest

PEER_FUSE_IN_TESTS = False


@pytest.fixture(autouse=True)
def _no_real_peer_state(monkeypatch):
    monkeypatch.setattr("pmbot.bot.lock.PEER_FUSE", PEER_FUSE_IN_TESTS)
