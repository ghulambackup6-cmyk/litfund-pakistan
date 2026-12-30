import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


@pytest.fixture()
def fresh(tmp_path, monkeypatch):
    """An empty database in a temporary folder; the real data is never touched."""
    import config as cfg
    import database as db
    import risk_engine as risk
    import theme
    monkeypatch.setattr(cfg, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(cfg, "LEGACY_DB_PATH", str(tmp_path / "none.db"))
    monkeypatch.setattr(theme, "_PROFILE_FILE", str(tmp_path / "profiles.json"))
    risk.set_weights(None)
    db.initialize_database()
    yield db
    risk.set_weights(None)


@pytest.fixture()
def demo(fresh):
    import auth
    import config as cfg
    import demo_data
    fresh.insert_user("mablaw", auth.hash_password("Firm12345"), cfg.FIRM_NAME, cfg.ROLE_FIRM)
    demo_data.load("Demo12345")
    return fresh
