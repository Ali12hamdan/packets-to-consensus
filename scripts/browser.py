"""Check the published interface in Chrome, optionally exporting the cover image."""

import argparse

from playwright.sync_api import sync_playwright

from chord.ring import Ring
from scripts.site import OUT, ROOT, build_data


def check_explorer(page):
    data = build_data()
    ring = Ring()
    for example in data["examples"]:
        assert page.locator("#key").input_value() == example["key"]
        assert page.locator("#slot").inner_text().lower() == f"slot {example['slot']}"
        page.locator("#sample").click()

    page.locator("#key").fill("")
    assert page.locator("#path").inner_text() == "Enter a key"
    assert page.locator("#links path, #members .owns").count() == 0
    page.locator("#key").fill("Kazan")
    assert page.locator("#path").inner_text() == "2 → 16 → 24"

    page.locator("#finger-details summary").click()
    for i, node in enumerate(ring.ordered):
        page.locator("#members button").nth(i).click()
        # Consecutive single-byte keys exercise the entire identifier space.
        for key in [chr(64 + j) for j in range(ring.size)] + ["東京", "☁️"]:
            slot = ring.get_target_id(key)
            path = data["routes"][node][slot]
            page.locator("#key").fill(key)
            assert page.locator("#owner").inner_text() == str(path[-1])
            expected = " → ".join(map(str, path)) if len(path) > 1 else f"{node} · local"
            assert page.locator("#path").inner_text() == expected
            chosen = page.locator("#fingers .chosen td:last-child")
            if len(path) == 1:
                assert chosen.count() == 0
            else:
                assert chosen.inner_text() == f"{path[1]} ← next"
    page.locator("#finger-details summary").click()

    for i, step in enumerate(data["trace"]):
        page.locator("#steps button").nth(i).click()
        values = [str(n) if n is not None else "Off" for n in step["values"]]
        assert page.locator(".cluster strong").all_text_contents() == values
        assert page.locator("#total").text_content() == f"Proposed {step['proposed']}"

    page.locator('.menu a[href="#chord"]').click()
    page.locator("#wrap").click()
    assert page.locator("#path").inner_text() == "31 → 2"
    print("Verified every route, finger selection, Unicode keys and five quorum states.")


SYSTEMS = ("udp", "tcp", "weather", "games", "chord", "raft")


def select_case(page, case):
    page.locator(f'.menu a[href="#{case}"]').click()
    page.locator(f'[data-case="{case}"]').wait_for()
    assert page.locator("[data-case]:visible").count() == 1
    link = page.locator("#case-study").get_attribute("href")
    path, anchor = link.split("/blob/main/")[1].split("#")
    assert f"## {anchor.replace('-', ' ')}" in (ROOT / path).read_text().lower()


def check_cases(page):
    data = build_data()

    def choose(group, index):
        page.locator(f"#{group} button").nth(index).click()

    select_case(page, "udp")
    for i, case in enumerate(("normal", "lost", "empty")):
        choose("udp-mode", i)
        assert page.locator(".missed").count() == int(i > 0)
        assert page.locator(".packet").count() == len(data["udp"][case]["events"])
        if i:
            assert page.locator(".packet strong").last.text_content() == "+0 B"

    select_case(page, "tcp")
    for i in range(6):
        choose("trial", i)
        times = []
        for phase in ("download", "sort"):
            for mode in data["tcp"]["modes"]:
                t = mode["trials"][i - 1][phase] if i else mode[phase]["median"]
                times.append(f"{t:.3f} s")
        assert page.locator("#timing strong").all_text_contents() == times

    select_case(page, "weather")
    assert page.locator("#sensors strong").all_text_contents() == ["18°C", "60%"]
    page.locator("#tick").click()
    assert page.locator("#sensors strong").all_text_contents() == ["28°C", "50%"]
    assert page.locator("#samples .expired").count() == 1
    page.locator("#clock").press("End")
    assert "No recent" in page.locator("#sensors").inner_text()
    assert page.locator("#alerts .warning span").inner_text() == "400.1 ppm"

    select_case(page, "games")
    for i, board in enumerate(data["games"]["boards"]):
        choose("boards", i)
        assert "FAILED_PRECONDITION" in page.locator("#decision").inner_text()
        choose("attempts", board["requests"].index("OK"))
        assert "OK" in page.locator("#decision").inner_text()
    choose("game-mode", 1)
    for i in range(5):
        choose("moves", i)
        assert (
            sum(bool(mark) for mark in page.locator("#grid span").all_text_contents()) == i + 1
        )
    assert page.locator("#grid .win").all_text_contents() == ["X"] * 3

    for i, event in enumerate(data["chord"]["events"]):
        select_case(page, "chord")
        choose("operations", i)
        assert event["result"] in page.locator("#reply").inner_text()
        page.locator("#follow").click()
        assert page.locator("#path").inner_text() == " → ".join(map(str, event["route"]))

    select_case(page, "raft")
    for i, step in enumerate(data["election"]):
        choose("rounds", i)
        assert page.locator("#peers td:nth-child(2)").all_text_contents() == step["roles"]
        assert page.locator("#peers td:nth-child(3)").all_text_contents() == [
            str(t) for t in step["terms"]
        ]

    for width in (320, 390, 768, 820, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        for case in SYSTEMS:
            select_case(page, case)
            assert page.evaluate("document.documentElement.scrollWidth") == width, (width, case)
    print("Verified six experiments with keyboard, click and responsive layout checks.")


def screenshots(page):
    folder = ROOT / "docs/screenshots"
    folder.mkdir(exist_ok=True)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.add_style_tag(
        content="""
        #systems { width: 1200px; padding: 38px 44px; }
        #systems > .eyebrow, #systems > h2 { display: none; }
    """
    )
    for case in SYSTEMS:
        select_case(page, case)
        page.locator("#systems").screenshot(path=folder / f"{case}.png")


def cover(page):
    page.set_viewport_size({"width": 1280, "height": 640})
    page.add_style_tag(path=ROOT / "docs/cover.css")
    page.screenshot(path=ROOT / "site/social.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--screenshots", action="store_true", help="Refresh all six screenshots")
    mode.add_argument("--cover", action="store_true", help="Render site/social.png instead")
    options = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", errors.append)
        page.goto((OUT / "index.html").as_uri())
        if options.cover:
            cover(page)
        elif options.screenshots:
            screenshots(page)
        else:
            check_explorer(page)
            check_cases(page)
        browser.close()
    if errors:
        raise RuntimeError(errors)


if __name__ == "__main__":
    main()
