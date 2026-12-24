"""End-to-end check in a real browser: python tests/e2e/browser_check.py"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright, expect

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = pathlib.Path(tempfile.mkdtemp())
env = dict(os.environ, CHESSAI_DB=str(OUT / "games.db"))
server = subprocess.Popen([sys.executable, "-m", "chessai", "web", "--port", "5123", "--no-browser"],
                          cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
URL = "http://127.0.0.1:5123"
for _ in range(50):
    try:
        urllib.request.urlopen(URL); break
    except OSError:
        time.sleep(0.2)
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        sq = lambda n: page.locator(f'[data-square="{n}"]')
        status = page.locator("#status")
        moves = page.locator("#moves button")
        mine = lambda: expect(status).to_have_text("White to move", timeout=20000)

        def start(variant="standard", human="white", level="3", fen=""):
            page.select_option("#variant", variant); page.select_option("#human", human)
            page.select_option("#level", level); page.fill("#fen-in", fen); page.click("#new")

        page.goto(URL); mine()
        sq("e2").click(); sq("e4").click(); expect(moves).to_have_count(2, timeout=20000); mine()
        sq("d2").drag_to(sq("d4")); expect(moves).to_have_count(4, timeout=20000); mine()
        page.click("#hint"); expect(page.locator("#lines div")).to_have_count(3, timeout=20000)
        page.screenshot(path=OUT / "main.png")
        page.click("#review"); expect(page.locator("#summary")).to_contain_text("Review:", timeout=40000)
        moves.nth(0).click(); expect(status).to_contain_text("Viewing move 1")
        moves.nth(3).click(); mine()
        page.click("#undo"); expect(moves).to_have_count(2); mine()
        page.reload(); expect(moves).to_have_count(2); mine()
        page.click("#flip"); expect(page.locator(".sq").first).to_have_attribute("data-square", "h1")

        start(human="black", level="1"); expect(status).to_have_text("Black to move", timeout=20000)
        expect(moves).to_have_count(1)
        page.click("#undo"); page.wait_for_timeout(800)

        start(human="both", fen="7k/P7/8/8/8/8/8/K7 w - - 0 1"); expect(status).to_have_text("White to move")
        sq("a7").click(); sq("a8").click(); page.click('[aria-label="Promote to q"]')
        expect(moves.first).to_contain_text("a8=Q+")

        start(level="3", fen="6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"); mine()
        sq("a1").click(); sq("a8").click(); expect(status).to_have_text("White wins by checkmate.")
        expect(page.locator("#games li")).to_have_count(1)
        page.locator("#games li button").first.click(); expect(moves).to_have_count(1)

        start(fen="garbage"); expect(page.locator("#form-error")).to_contain_text("FEN")
        start("mini", level="2"); mine()
        expect(page.locator(".sq")).to_have_count(32)
        sq("a2").click(); sq("a3").click(); expect(moves).to_have_count(2, timeout=20000)
        page.screenshot(path=OUT / "mini.png")

        page.click("summary"); page.fill("#pgn-in", "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0"); page.click("#import")
        expect(moves).to_have_count(7); expect(status).to_have_text("White wins by checkmate.")
        page.click("#review"); expect(page.locator("#summary")).to_contain_text("Average loss", timeout=60000)
        expect(page.locator("#graph circle")).to_have_count(7); expect(moves.nth(5)).to_contain_text("??")
        page.screenshot(path=OUT / "review.png")
        page.locator("#graph circle").nth(0).click(); expect(status).to_contain_text("Viewing move 1")
        page.fill("#pgn-in", "1. e5"); page.click("#import"); expect(page.locator("#form-error")).to_contain_text("cannot play")

        start(level="1"); mine()
        page.set_viewport_size({"width": 390, "height": 800})
        print("mobile overflow px:", page.evaluate("document.documentElement.scrollWidth - innerWidth"))
        expected = [e for e in errors if "400" not in e]
        print("JS errors:", expected)
        assert not expected, expected
        browser.close()
    print(f"E2E PASSED, screenshots in {OUT}")
finally:
    server.terminate()
