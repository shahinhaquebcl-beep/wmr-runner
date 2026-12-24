import json, re, time
from playwright.sync_api import sync_playwright

OUT = 'ig_result.txt'
def log(*a):
    s = ' '.join(str(x) for x in a)
    print(s, flush=True)
    with open(OUT, 'a', encoding='utf-8') as f:
        f.write(s + '\n')

RAW = json.load(open('ig_cookies.json'))
SM = {'no_restriction': 'None', 'lax': 'Lax', 'strict': 'Strict', None: 'Lax'}
cookies = []
for c in RAW:
    d = {'name': c['name'], 'value': c['value'], 'domain': c['domain'], 'path': c.get('path', '/'),
         'secure': bool(c.get('secure')), 'httpOnly': bool(c.get('httpOnly')), 'sameSite': SM.get(c.get('sameSite'), 'Lax')}
    if not c.get('session') and c.get('expirationDate'):
        d['expires'] = float(c['expirationDate'])
    cookies.append(d)

TARGET = 'https://www.instagram.com/dimez2025/'
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled', '--no-sandbox', '--disable-dev-shm-usage'])
    ctx = browser.new_context(locale='ru-RU', timezone_id='Europe/Moscow', viewport={'width': 1366, 'height': 900},
                              user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
    ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
    ctx.add_cookies(cookies)
    page = ctx.new_page()
    page.goto(TARGET, wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(6000)
    log('url:', page.url, '| title:', page.title())
    txt = re.sub(r'\s+', ' ', page.inner_text('body'))
    log('body head:', txt[:1200])
    page.screenshot(path='ig_before.png')
    btns = page.evaluate("""() => Array.from(document.querySelectorAll('button, div[role=button], a')).map(e => [(e.innerText||'').trim().slice(0,40), (e.getAttribute('aria-label')||'').slice(0,40), !!e.offsetParent]).filter(x => x[0] || x[1])""")
    log('buttons:', json.dumps(btns[:60], ensure_ascii=False))
    # click follow
    clicked = page.evaluate("""() => {
        const els = Array.from(document.querySelectorAll('button, div[role=button]'));
        const target = els.find(e => e.offsetParent && /^(Follow|Подписаться|Отслеживать)$/i.test((e.innerText||'').trim()));
        if (target) { target.click(); return (target.innerText||'').trim(); }
        return null;
    }""")
    log('clicked:', clicked)
    page.wait_for_timeout(5000)
    txt2 = re.sub(r'\s+', ' ', page.inner_text('body'))
    exp = page.evaluate("""() => { const b = document.querySelector('button'); return null; }""")
    btns2 = page.evaluate("""() => Array.from(document.querySelectorAll('button, div[role=button]')).filter(e=>e.offsetParent).map(e => (e.innerText||'').trim().slice(0,40))""")
    log('buttons after:', json.dumps(btns2[:40], ensure_ascii=False))
    for kw in ['Following', 'Подписки', 'Отменить', 'Requested', 'Запрошено', 'Follow', 'Подписаться']:
        log('kw', kw, kw in txt2)
    page.screenshot(path='ig_after.png')
    browser.close()
