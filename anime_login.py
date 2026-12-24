import json, re, time, sys
from playwright.sync_api import sync_playwright

OUT = 'anime_login_result.txt'
def log(*a):
    s = ' '.join(str(x) for x in a)
    print(s, flush=True)
    with open(OUT, 'a', encoding='utf-8') as f:
        f.write(s + '\n')

acct = json.load(open('anime_account.json'))
log('acct', acct['user'], acct['email'])

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled', '--no-sandbox', '--disable-dev-shm-usage'])
    ctx = browser.new_context(locale='ru-RU', timezone_id='Europe/Moscow', viewport={'width': 1366, 'height': 900},
                              user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
    ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
    page = ctx.new_page()
    page.goto('https://anime-spaces.ru/index/1', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(3000)
    log('login page:', page.url, '|', page.title())
    inputs = page.evaluate("()=>Array.from(document.querySelectorAll('input,button')).filter(e=>e.offsetParent).map(e=>[e.tagName,e.type||'',e.name||'',e.id||'',(e.value||e.innerText||'').slice(0,25)])")
    log('inputs:', json.dumps(inputs, ensure_ascii=False))
    try:
        page.locator('input[name="user"]:visible').first.fill(acct['user'])
        page.locator('input[name="password"]:visible').first.fill(acct['password'])
    except Exception as e:
        log('fill err', str(e)[:200])
    page.screenshot(path='anime_login_form.png')
    # submit
    try:
        btn = page.locator('button[type="submit"]:visible, input[type="submit"]:visible').first
        btn.click(timeout=5000)
    except Exception as e:
        log('click err', str(e)[:150])
        try:
            page.locator('input[name="password"]:visible').first.press('Enter')
        except Exception as e2:
            log('enter err', str(e2)[:150])
    for _ in range(30):
        page.wait_for_timeout(1000)
        if 'index/1' not in page.url:
            break
    page.wait_for_timeout(2000)
    log('after login url:', page.url, '|', page.title())
    txt = re.sub(r'\s+', ' ', page.inner_text('body'))
    log('body:', txt[:900])
    links = page.evaluate("()=>Array.from(document.querySelectorAll('a')).map(a=>[a.href,(a.innerText||'').trim().slice(0,40)]).filter(x=>/index\\/8|shahin|profile|user/i.test(x[0]+x[1]))")
    log('links:', json.dumps(links[:25], ensure_ascii=False))
    page.screenshot(path='anime_login_after.png')
    ctx.storage_state(path='anime_state2.json')
    logged_in = ('Выход' in txt) or (acct['user'] in txt and 'Вход | Регистрация' not in txt)
    log('logged_in_guess:', logged_in)
    if logged_in:
        # click profile link or goto
        target = None
        for h, t in links:
            if 'shahin' in (h + t).lower() and '/index/8' in h:
                target = h; break
        if not target:
            for h, t in links:
                if '/index/8' in h:
                    target = h; break
        if not target:
            target = 'https://anime-spaces.ru/index/8'
        log('profile go:', target)
        page.goto(target, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_timeout(2500)
        log('profile url:', page.url, '|', page.title())
        ptxt = re.sub(r'\s+', ' ', page.inner_text('body'))
        log('profile body:', ptxt[:1000])
        page.screenshot(path='anime_profile_mine.png', full_page=True)
        ctx.storage_state(path='anime_state2.json')
    browser.close()
