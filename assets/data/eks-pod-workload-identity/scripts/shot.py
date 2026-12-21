import sys, asyncio
from playwright.async_api import async_playwright
async def main(svg, png, w):
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--disable-remote-fonts","--font-render-hinting=none"])
        pg = await b.new_page(viewport={"width": int(w), "height": 400}, device_scale_factor=1.5)
        svgtxt = open(svg).read()
        await pg.set_content(f"<html><body style='margin:0'>{svgtxt}</body></html>")
        await pg.locator("svg").first.screenshot(path=png, timeout=60000, animations="disabled", caret="initial")
        await b.close()
asyncio.run(main(*sys.argv[1:4]))
