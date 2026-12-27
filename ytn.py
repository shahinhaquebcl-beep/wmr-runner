import base64
import json
import math
import os
import sys
import time
from playwright.sync_api import sync_playwright

YTN_URL = 'https://wmrfast.com/serfing_ytn.php'
GOAL = int(os.environ.get('GOAL', '0'))
DEADLINE = float(os.environ.get('DEADLINE', '4800'))
MAX_FAIL = int(os.environ.get('MAX_FAIL', '5'))
START = time.time()


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def load_cookies():
    raw = os.environ.get('COOKIES_B64', '').strip()
    if not raw:
        return []
    out = []
    for c in json.loads(base64.b64decode(raw).decode('utf-8')):
        if 'sameSite' not in c or c['sameSite'] not in ('Strict', 'Lax', 'None'):
            c['sameSite'] = 'Lax'
        exp = c.get('expires')
        if exp is not None and exp > 1e12:
            c['expires'] = exp / 1000.0
        out.append(c)
    return out


def balance(page):
    try:
        v = page.evaluate("""() => {
            const el = document.getElementById('osn_money');
            if (el) return el.innerText.trim();
            const m = (document.body.innerText || '').match(/Основной счет\\s*([0-9]+[.,][0-9]+)/);
            return m ? m[1] : '';
        }""")
        v = (v or '').replace(',', '.').strip()
        return float(v) if v else None
    except Exception:
        return None


def list_tasks(page):
    try:
        return page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('a.serf_hash').forEach(a => {
                const oc = a.getAttribute('onclick') || '';
                const m = oc.match(/goyt\\((\\d+)\\s*,\\s*(\\d+)\\s*,\\s*'([^']+)'\\)/);
                if (!m) return;
                const tr = a.closest('tr');
                let price = 0;
                if (tr) {
                    const pr = tr.querySelector('.clickprice');
                    if (pr) price = parseFloat((pr.innerText || '').trim().replace(',', '.'));
                }
                out.push({id: m[1], time: m[2], hash: m[3], price: isNaN(price) ? 0 : price,
                          title: (a.innerText || '').trim().slice(0, 60)});
            });
            return out;
        }""") or []
    except Exception as e:
        log('parse err:', str(e)[:120])
        return []


def open_list(page):
    last = None
    for attempt in range(3):
        try:
            page.goto(YTN_URL, wait_until='commit', timeout=45000)
            try:
                page.wait_for_selector('#osn_money, a.serf_hash', timeout=25000)
            except Exception:
                pass
            page.wait_for_timeout(1500)
            return True
        except Exception as e:
            last = e
            log('goto retry %d: %s' % (attempt + 1, str(e)[:100]))
            try:
                page.wait_for_timeout(3000)
            except Exception:
                pass
    raise last


def post(page, url, payload):
    js = """([url, payload]) => new Promise(resolve => {
        if (typeof $ === 'undefined') return resolve('ERR:nojquery');
        $.post(url, payload, function (b) { resolve(String(b)); })
         .fail(function (x, st) { resolve('ERR:' + st + ':' + x.status); });
    })"""
    try:
        return page.evaluate(js, [url, payload])
    except Exception as e:
        return 'ERR:' + str(e)[:120]


def credit_one(page, task):
    r = post(page, 'ajax_vyt.php', {
        'load_video': 1, 'id': task['id'], 'time': task['time'],
        'hash': task['hash'], 'scrt': 0,
    })
    if not r or not r.startswith('ok'):
        return False, 'load ' + str(r)[:100], 'soft'
    b = r.split('|-|')
    if len(b) < 9:
        return False, 'bad load ' + str(r)[:100], 'hard'
    try:
        timer = float(b[1])
    except Exception:
        return False, 'bad timer ' + str(b[1])[:30], 'hard'
    wait_ms = int((timer + 2.0) * 1000)
    log('  loaded vid=%s t=%s wait=%ss' % (b[2], int(timer), int(timer + 2)))
    page.wait_for_timeout(wait_ms)
    ct = int(math.ceil((timer + 1.0) * 1.3))
    dur = max(120, ct + 30)
    r2 = post(page, 'https://wmrfast.com/ajax_vyt132.php', {
        'check_yt_new': 1, 'id': b[4], 'hash': b[5], 'hash2': b[6],
        'time': b[7], 'video': b[2], 'timer': int(round(timer)),
        'vss': 2, 'ct': ct, 'dur': dur,
    })
    if not r2 or 'Ошибка' in r2 or r2.startswith('ERR'):
        return False, 'check ' + str(r2)[:120], 'hard'
    return True, str(r2)[:160], 'ok'


def main():
    cookies = load_cookies()
    if not cookies:
        log('AUTH_FAIL no COOKIES_B64')
        return 2
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            '--disable-dev-shm-usage', '--no-sandbox', '--disable-popup-blocking',
            '--autoplay-policy=no-user-gesture-required', '--mute-audio'])
        context = browser.new_context(locale='ru-RU', user_agent=(
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'))
        context.add_cookies(cookies)
        page = context.new_page()
        try:
            open_list(page)
        except Exception as e:
            log('SITE_FAIL', str(e)[:140])
            browser.close()
            return 3
        b = balance(page)
        if b is None:
            log('AUTH_FAIL page=', page.url[:90], 'title=', page.title()[:60])
            browser.close()
            return 2
        log('W0 ytn start balance:', b)

        done = set()
        fails = 0
        credited = 0
        while True:
            if time.time() - START > DEADLINE:
                log('DEADLINE HIT')
                break
            if GOAL and credited >= GOAL:
                log('GOAL HIT', credited)
                break
            if fails >= MAX_FAIL:
                log('MAX_FAIL HIT')
                break
            try:
                open_list(page)
            except Exception as e:
                fails += 1
                log('list reload fail:', str(e)[:100])
                continue
            tasks = list_tasks(page)
            todo = [t for t in tasks if t['id'] not in done and t['price'] > 0]
            if not todo:
                log('no more tasks; total seen=', len(tasks), 'done=', len(done))
                break
            task = todo[0]
            log('task', task['id'], 'price', task['price'], '|', task['title'])
            ok, reason, kind = credit_one(page, task)
            done.add(task['id'])
            if ok:
                credited += 1
                fails = 0
                log('  OK credited #%d: %s' % (credited, reason))
            elif kind == 'soft':
                log('  SKIP:', reason)
            else:
                fails += 1
                log('  FAIL:', reason)

        try:
            open_list(page)
            log('W0 ytn end balance:', balance(page))
        except Exception:
            pass
        log('DONE credited=', credited, 'fails=', fails)
        browser.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
