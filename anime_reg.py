import json, re, time, sys, os, urllib.request, random, string

OUT = 'anime_result.txt'
def log(*a):
    s = ' '.join(str(x) for x in a)
    print(s, flush=True)
    with open(OUT, 'a', encoding='utf-8') as f:
        f.write(s + '\n')

def post_json(url, data, headers=None):
    h = {'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/131.0 Safari/537.36'}
    if headers: h.update(headers)
    req = urllib.request.Request(url, data=json.dumps(data).encode(), headers=h)
    return json.load(urllib.request.urlopen(req, timeout=30))

def get_json(url, headers=None):
    h = {'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/131.0 Safari/537.36'}
    if headers: h.update(headers)
    req = urllib.request.Request(url, headers=h)
    return json.load(urllib.request.urlopen(req, timeout=30))

def mktemp():
    for base in ['https://api.mail.tm', 'https://api.mail.gw']:
        try:
            d = get_json(base + '/domains')
            items = d if isinstance(d, list) else d.get('hydra:member', [])
            log(base, 'domains:', len(items))
            if not items:
                continue
            dom = items[0]['domain']
            rnd = ''.join(random.choice(string.ascii_lowercase + string.digits) for _ in range(10))
            addr = f'{rnd}@{dom}'
            pw = 'An9' + rnd + '!x'
            post_json(base + '/accounts', {'address': addr, 'password': pw})
            tok = post_json(base + '/token', {'address': addr, 'password': pw})['token']
            return addr, pw, tok, base
        except Exception as e:
            log(base, 'err:', str(e)[:150])
    try:
        d = get_json('https://www.1secmail.com/api/v1/?action=getDomainList')
        log('1secmail domains:', d[:3] if isinstance(d, list) else d)
        if d:
            dom = d[0]
            login = 'sh' + ''.join(random.choice(string.ascii_lowercase + string.digits) for _ in range(8))
            return f'{login}@{dom}', '', '', '1secmail:' + login
    except Exception as e:
        log('1secmail err', str(e)[:150])
    return None, None, None, None

from playwright.sync_api import sync_playwright

def main():
    email, mpw, mtok, mbase = mktemp()
    log('mailbox', email, mbase)
    if not email:
        rnd = ''.join(random.choice(string.ascii_lowercase + string.digits) for _ in range(10))
        email = f'shahin{rnd}@gmail.com'
        log('fallback email', email)
    user = 'shahin9247' + ''.join(random.choice(string.digits) for _ in range(3))
    name = 'Shahin Ahmed'
    pw = 'Kq7vN2xR9pLm4Tzs'
    acct = {'user': user, 'password': pw, 'name': name, 'email': email, 'mail_pw': mpw, 'mail_token': mtok}
    json.dump(acct, open('anime_account.json', 'w'), ensure_ascii=False, indent=1)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled', '--no-sandbox', '--disable-dev-shm-usage'])
        ctx = browser.new_context(locale='ru-RU', timezone_id='Europe/Moscow', viewport={'width': 1366, 'height': 900},
                                  user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
        ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
        page = ctx.new_page()
        page.goto('https://anime-spaces.ru/index/3', wait_until='domcontentloaded', timeout=60000)
        page.wait_for_timeout(2500)
        log('reg page:', page.title())
        page.fill('#siF13', user)
        page.fill('#siF14', pw)
        page.fill('#siF15', pw)
        page.fill('#siF16', name)
        page.fill('#siF17', email)
        page.check('#policy')
        page.wait_for_timeout(2000)
        page.screenshot(path='anime_reg_form.png')
        log('filling done, clicking submit')
        try:
            with page.expect_navigation(timeout=45000):
                page.click('#siF20')
        except Exception as e:
            log('nav wait err', str(e)[:120])
        page.wait_for_timeout(4000)
        log('after submit url:', page.url, '| title:', page.title())
        txt = re.sub(r'\s+', ' ', page.inner_text('body'))
        log('body:', txt[:1200])
        page.screenshot(path='anime_after_submit.png')
        ctx.storage_state(path='anime_state.json')
        try:
            ctx.storage_state(path='anime_state.json')
        except Exception: pass
        # try to find profile
        links = page.evaluate("""() => Array.from(document.querySelectorAll('a')).map(a => [a.href, (a.innerText||'').trim().slice(0,50)]).filter(x => /index\\/8|user|profile|shahin/i.test(x[0]+x[1]))""")
        log('profile links:', json.dumps(links[:20], ensure_ascii=False))
        target = None
        for href, t in links:
            if 'shahin' in (href + t).lower() and '/index/' in href:
                target = href; break
        if not target:
            for href, t in links:
                if '/index/8' in href or '/users/' in href:
                    target = href; break
        if not target:
            target = 'https://anime-spaces.ru/index/8'
        log('profile target:', target)
        page.goto(target, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_timeout(3500)
        log('profile url:', page.url, '| title:', page.title())
        ptxt = re.sub(r'\s+', ' ', page.inner_text('body'))
        log('profile body:', ptxt[:1400])
        page.screenshot(path='anime_profile.png', full_page=True)
        try:
            ctx.storage_state(path='anime_state.json')
        except Exception: pass
        browser.close()
    # check mails
    try:
        time.sleep(5)
        if mbase and mbase.startswith('1secmail:'):
            lg = mbase.split(':', 1)[1]
            msgs = get_json(f'https://www.1secmail.com/api/v1/?action=getMessages&login={lg}&domain={email.split("@")[1]}')
            log('1sec mails:', msgs[:3])
            if msgs:
                mm = get_json(f'https://www.1secmail.com/api/v1/?action=readMessage&login={lg}&domain={email.split("@")[1]}&id={msgs[0]["id"]}')
                log('1sec mail text:', (mm.get('textBody') or mm.get('body') or '')[:800])
        elif mbase:
            msgs = get_json(mbase + '/messages', {'Authorization': 'Bearer ' + mtok})
            lst = msgs if isinstance(msgs, list) else msgs.get('hydra:member', [])
            log('mails:', [(m.get('subject'), m.get('from')) for m in lst])
            if lst:
                mid = lst[0]['id']
                m = get_json(f'{mbase}/messages/{mid}', {'Authorization': 'Bearer ' + mtok})
                log('mail text:', (m.get('text') or '')[:800])
    except Exception as e:
        log('mail check err', str(e)[:120])

if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        log('EXCEPTION:', traceback.format_exc())
        sys.exit(1)
