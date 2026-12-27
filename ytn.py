import base64
import json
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


def osn_text(page):
    try:
        return page.evaluate("() => { const e=document.getElementById('osn_money'); return e ? e.innerText.trim() : ''; }")
    except Exception:
        return ''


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


def watch_one(context, page, task):
    tid = task['id']
    clicked = False
    try:
        open_list(page)
        page.wait_for_timeout(800)
        loc = page.locator('#adstatus' + tid)
        if loc.count() == 0 or not loc.first.is_visible():
            return False, 'not found'
        with context.expect_page(timeout=25000) as pi:
            loc.first.click()
            clicked = True
        popup = pi.value
    except Exception as e:
        return False, 'click/popup: ' + str(e)[:120]

    ok = False
    reason = ''
    try:
        popup.set_default_timeout(8000)
        popup.wait_for_load_state('domcontentloaded', timeout=20000)
        try:
            popup.wait_for_timeout(1500)
        except Exception:
            pass

        # wait for YT.Player ready
        ready = False
        for _ in range(30):
            try:
                r = popup.evaluate("() => (typeof v_y !== 'undefined' && v_y && typeof v_y.getPlayerState === 'function' && typeof pr !== 'undefined' && pr == 1)")
            except Exception:
                r = False
            if r:
                ready = True
                break
            popup.wait_for_timeout(800)
        if not ready:
            info = ''
            try:
                info = popup.evaluate("() => JSON.stringify({u: location.href, t: document.title, yt: typeof YT, vy: typeof v_y, pr: typeof pr, tm: typeof timer, txt: (document.body.innerText || '').slice(0, 300)})")
            except Exception as e:
                info = str(e)[:120]
            return False, 'player not ready ' + str(info)[:700]

        try:
            popup.evaluate("() => { try { v_y.mute(); v_y.playVideo(); } catch(e){} }")
        except Exception:
            pass

        limit = time.time() + int(task.get('time') or 10) + 60
        last_state = None
        while time.time() < limit:
            try:
                s = popup.evaluate("() => ({t: (typeof timer !== 'undefined' ? timer : null), st: (typeof v_y !== 'undefined' && v_y && v_y.getPlayerState ? v_y.getPlayerState() : null), ct: (typeof v_y !== 'undefined' && v_y && v_y.getCurrentTime ? v_y.getCurrentTime() : null)})")
            except Exception:
                break
            if not isinstance(s, dict):
                break
            st = s.get('st')
            if st != last_state:
                log('  player state', st, 'ct', s.get('ct'), 'timer', s.get('t'))
                last_state = st
            if st in (100, 101, 150):
                return False, 'yt error state %s' % st
            if st != 1:
                try:
                    popup.evaluate("() => { try { v_y.mute(); v_y.playVideo(); } catch(e){} }")
                except Exception:
                    pass
            t = s.get('t')
            if t is not None and t <= 0:
                break
            popup.wait_for_timeout(1400)
        else:
            return False, 'timer timeout'

        # ensure playing then trigger check
        try:
            popup.evaluate("() => { try { v_y.mute(); if (v_y.getPlayerState() != 1) v_y.playVideo(); } catch(e){} }")
            popup.wait_for_timeout(1200)
            popup.evaluate("() => { try { check(); } catch(e){} }")
        except Exception as e:
            return False, 'check err: ' + str(e)[:100]

        for _ in range(24):
            popup.wait_for_timeout(300)
            try:
                url = popup.url
                txt = popup.evaluate("() => { const e=document.getElementById('tt'); return e ? e.innerText : ''; }")
            except Exception:
                url, txt = '', ''
            if 'youtube.com' in url:
                ok = True
                break
            if txt and 'Ошибка' in txt:
                reason = 'server error'
                break
        if not ok and not reason:
            reason = 'no redirect'
        return ok, reason
    except Exception as e:
        return False, str(e)[:120]
    finally:
        try:
            popup.close()
        except Exception:
            pass


def main():
    cookies = load_cookies()
    if not cookies:
        log('AUTH_FAIL no COOKIES_B64')
        return 2
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            '--disable-dev-shm-usage', '--no-sandbox', '--disable-popup-blocking',
            '--autoplay-policy=no-user-gesture-required', '--mute-audio',
            '--disable-blink-features=AutomationControlled'])
        context = browser.new_context(locale='ru-RU', user_agent=(
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'))
        context.add_cookies(cookies)
        context.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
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
                log('no more tasks; total seen=', len(tasks))
                break
            task = todo[0]
            log('task', task['id'], 'price', task['price'], 'time', task['time'], '|', task['title'])
            ok, reason = watch_one(context, page, task)
            done.add(task['id'])
            if ok:
                credited += 1
                fails = 0
                log('  OK credited #%d' % credited)
            else:
                fails += 1
                log('  FAIL:', reason)
            for extra in list(context.pages):
                if extra is not page:
                    try:
                        extra.close()
                    except Exception:
                        pass
            page.wait_for_timeout(1000)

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
