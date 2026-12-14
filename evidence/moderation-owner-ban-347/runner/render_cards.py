import asyncio, html, json
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path('/workspace/adminbot/evidence/moderation-owner-ban-347')
report = json.loads((ROOT / 'checks.json').read_text())

def find_preview(case_id):
    for case in report.get('cases', []):
        p = case.get('preview')
        if p and p.get('case_id') == case_id:
            return p
    for case in report.get('cases', []):
        for key, p in case.items():
            if isinstance(p, dict) and p.get('case_id') == case_id:
                return p
    return None

cards = {
    'finite-ban': find_preview('owner_ban_1h'),
    'indefinite-ban': find_preview('owner_ban_indefinite'),
    'no-target-question': find_preview('negative_no_target'),
}
# no-target is stored under negative_no_target, not preview
for case in report.get('cases', []):
    if 'negative_no_target' in case:
        cards['no-target-question'] = case['negative_no_target']

def page_html(card):
    text = html.escape(str(card.get('card_text') or ''))
    buttons = card.get('card_buttons') or []
    rows = []
    for b in buttons:
        label = html.escape(str(b.get('text') or ''))
        rows.append(f'<div class="btn">{label}</div>')
    return f'''<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #0e1621; color: #e9edf2;
         font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }}
  .wrap {{ padding: 24px; display: flex; justify-content: center; }}
  .chat {{ width: min(100%, 720px); }}
  .meta {{ color: #7f91a4; font-size: 12px; margin-bottom: 14px; }}
  .msg {{ background: #182533; border-radius: 14px; padding: 12px 14px;
          box-shadow: 0 2px 8px rgba(0,0,0,.25); }}
  .author {{ color: #6ab3f3; font-size: 13px; font-weight: 600;
             margin-bottom: 6px; }}
  .text {{ white-space: pre-wrap; overflow-wrap: anywhere;
           font-size: 15px; line-height: 1.45; }}
  .keyboard {{ margin-top: 10px; display: grid; gap: 6px; }}
  .btn {{ background: #2b5278; border-radius: 9px; padding: 10px 12px;
          text-align: center; font-size: 14px; line-height: 1.25; }}
</style></head><body><div class="wrap"><div class="chat">
  <div class="meta">Виртуальная тестовая · карточка бота</div>
  <div class="msg"><div class="author">Adminbot</div>
    <div class="text">{text}</div>
    <div class="keyboard">{''.join(rows)}</div>
  </div>
</div></div></body></html>'''

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path='/usr/bin/chromium',
                                          args=['--no-sandbox'])
        for name, card in cards.items():
            if not card:
                print('missing', name)
                continue
            for width, height in ((360, 800), (1024, 900)):
                page = await browser.new_page(viewport={'width': width, 'height': height},
                                              device_scale_factor=2)
                await page.set_content(page_html(card))
                out = ROOT / 'screenshots' / f'{name}-{width}.png'
                await page.screenshot(path=str(out), full_page=True)
                print(out, out.stat().st_size)
                await page.close()
        await browser.close()

asyncio.run(main())
