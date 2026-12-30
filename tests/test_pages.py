"""Opens every page of every role in Streamlit's test runner and fails on any exception."""
import os

import pytest
from streamlit.testing.v1 import AppTest

import config as cfg

APP = os.path.join(cfg.BASE_DIR, "app.py")
PAGES = {"demo_seeker": 7, "demo_investor": 5, "mablaw": 19}


def start(username=None):
    at = AppTest.from_file(APP, default_timeout=90)
    if username:
        import auth
        at.session_state["user"] = auth.current_user({"username": username})
    return at.run()


def banner_title(at):
    return next((m.value.split("<h1>")[1].split("</h1>")[0] for m in at.markdown if "<h1>" in m.value), None)


def errors(at):
    return [e.value for e in at.exception]


@pytest.mark.parametrize("username", PAGES)
def test_every_page_opens(demo, username):
    at = start(username)
    pages = at.sidebar.radio(key="nav").options
    assert len(pages) == PAGES[username]
    titles = set()
    for page in pages:
        at.sidebar.radio(key="nav").set_value(page).run()
        titles.add(banner_title(at))
        assert not errors(at), f"{username} / {page}: {errors(at)}"
    assert None not in titles and len(titles) == len(pages), titles      # every page really showed its own content


@pytest.mark.parametrize("role,n", [(cfg.ROLE_SEEKER, 7), (cfg.ROLE_INVESTOR, 5), (cfg.ROLE_FIRM, 19)])
def test_pages_open_for_a_new_account_without_claims(fresh, role, n):
    import auth
    fresh.insert_user("newbie", auth.hash_password("Abc12345"), "New User", role)
    with fresh.connect() as c:
        c.execute("DELETE FROM claims")
    at = start("newbie")
    pages = at.sidebar.radio(key="nav").options
    assert len(pages) == n
    for page in pages:
        at.sidebar.radio(key="nav").set_value(page).run()
        assert not errors(at), f"{role} / {page}: {errors(at)}"


def test_sign_in_page(demo):
    at = start()
    assert not errors(at)
    assert [t.label for t in at.tabs] == ["Login", "Sign Up"]           # no setup once the law firm exists
    assert cfg.ROLE_FIRM not in at.selectbox[0].options


def test_first_start_shows_setup(fresh):
    at = start()
    assert not errors(at)
    assert at.tabs[0].label == "Law Firm Setup"
