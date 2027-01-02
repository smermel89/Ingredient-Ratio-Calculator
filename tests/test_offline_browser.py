"""Opens the real app in a browser, switches the server off, and checks the kept pages still open.
Skipped where Playwright or a browser isn't installed."""
import threading
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from werkzeug.serving import make_server  # noqa: E402

from recipehelper.config import Config  # noqa: E402
from recipehelper.web import create_app  # noqa: E402
from test_web import make_bread  # noqa: E402


def test_kept_pages_open_with_the_server_off(tmp_path):
    app = create_app(Config(data_dir=str(tmp_path), timezone="America/New_York", secure_cookies=False))
    make_bread(app.test_client())
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            srv.shutdown()
            pytest.skip(f"no browser: {e}")
        page = browser.new_context().new_page()
        page.goto(base + "/settings")
        for _ in range(60):
            if "Ready" in page.inner_text("#offline-status"):
                break
            page.wait_for_timeout(250)
        assert "Offline: Ready" in page.inner_text("#offline-status")
        page.goto(base + "/recipes/1")
        srv.shutdown()
        srv.server_close()
        time.sleep(0.3)
        for path, title in (("/", "Recipe Helper"), ("/list", "Recipes"), ("/recipes/1", "Bread"),
                            ("/reports", "Reports")):
            resp = page.goto(base + path, wait_until="domcontentloaded")
            assert resp.status == 200 and title in page.title(), path
        page.wait_for_selector(".offline-bar", timeout=10000)
        resp = page.goto(base + "/recipes/999", wait_until="domcontentloaded")
        assert resp.status == 503 and "Not kept" in page.title()
        browser.close()
