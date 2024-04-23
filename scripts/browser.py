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
    for width in (320, 390, 768, 820, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth") == width
    print("Verified every route, Unicode keys, five recorded states and six viewport widths.")


def cover(page):
    page.set_viewport_size({"width": 1280, "height": 640})
    page.add_style_tag(path=ROOT / "docs/cover.css")
    page.screenshot(path=ROOT / "site/social.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cover", action="store_true", help="Render site/social.png instead")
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
        else:
            check_explorer(page)
        browser.close()
    if errors:
        raise RuntimeError(errors)


if __name__ == "__main__":
    main()
