import base64
import json
import os
import sys
import time
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

SERF_URL = 'https://wmrfast.com/serfingnew.php'
TARGET = float(os.environ.get('TARGET', '30.0'))
PAD = float(os.environ.get('PAD', '3.0'))
POLL = float(os.environ.get('POLL', '15'))
DEADLINE = float(os.environ.get('DEADLINE', '20400'))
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
            const m = (document.body.innerText || '').match(/Основной счет\\s*([0-9]+[.,][0-9]+)/);
            return m ? m[1].replace(',', '.') : '';
        }""")
        return float(v) if v else None
    except Exception:
        return None


def candidates(page):
    try:
        return page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('a.serf_hash').forEach(a => {
                const f = a.closest('form');
                if (!f) return;
                const pr = f.querySelector('.clickprice');
                if (!pr) return;
                const price = parseFloat(pr.innerText.trim().replace(',', '.'));
                const timer = parseInt(a.getAttribute('timer') || '0');
                if (isNaN(price) || !timer) return;
                out.push({id: a.id.replace('adstatus', ''), price, timer});
            });
            return out;
        }""") or []
    except Exception as e:
        log('parse err:', str(e)[:100])
        return []


def nav(page):
    page.goto(SERF_URL, wait_until='domcontentloaded', timeout=45000)
    try:
        page.wait_for_timeout(800)
    except Exception:
        pass


def main():
    cookies = load_cookies()
    if not cookies:
        log('AUTH_FAIL no COOKIES_B64')
        return 2
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            '--disable-dev-shm-usage', '--no-sandbox', '--disable-popup-blocking'])
        context = browser.new_context(locale='ru-RU', user_agent=(
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'))
        context.add_cookies(cookies)
        page = context.new_page()
        nav(page)
        b = balance(page)
        if b is None:
            log('AUTH_FAIL page=', page.url[:90], 'title=', page.title()[:60])
            browser.close()
            return 2
        for extra in list(context.pages):
            if extra is not page:
                try:
                    extra.close()
                except Exception:
                    pass
        page.bring_to_front()
        log('W0 start balance: %s | pad=%s poll=%s deadline=%s' % (b, PAD, POLL, DEADLINE))

        fail = set()
        done = 0
        while b is None or b < TARGET:
            if time.time() - START > DEADLINE:
                log('DEADLINE HIT')
                break
            cand = candidates(page)
            cand = [c for c in cand if c['id'] not in fail]
            if not cand:
                log('no more candidates; waiting %ss for refill' % int(POLL))
                page.wait_for_timeout(int(POLL * 1000))
                if time.time() - START > DEADLINE:
                    log('DEADLINE HIT')
                    break
                nav(page)
                nb = balance(page)
                if nb is not None:
                    b = nb
                fail.clear()
                continue
            for c in cand:
                c['eff'] = c['price'] / (c['timer'] + 5.0)
            cand.sort(key=lambda c: -c['eff'])
            c = cand[0]
            cid, timer = c['id'], c['timer']

            np = None
            try:
                with context.expect_page(timeout=9000) as pinfo:
                    try:
                        page.click('#adstatus' + cid, timeout=5000)
                    except Exception:
                        page.evaluate("""(id) => {
                            const a = document.getElementById('adstatus' + id);
                            if (a) a.click();
                        }""", cid)
                np = pinfo.value
            except PWTimeout:
                np = None
            except Exception as e:
                log('click err', cid, str(e)[:90])

            if np is not None:
                target_page = np
                is_popup = True
            elif page.url and 'serfingnew.php' not in page.url:
                target_page = page
                is_popup = False
                log('same-tab view', cid)
            else:
                log('no new tab', cid)
                fail.add(cid)
                nav(page)
                nb = balance(page)
                if nb is not None:
                    b = nb
                continue

            try:
                try:
                    target_page.wait_for_load_state('domcontentloaded', timeout=20000)
                except Exception:
                    pass
                target_page.wait_for_timeout(int((timer + PAD) * 1000))
            finally:
                if is_popup:
                    try:
                        target_page.close()
                    except Exception:
                        pass
            page.bring_to_front()
            nav(page)
            nb = balance(page)
            delta = (nb - b) if (nb is not None and b is not None) else None
            present = page.evaluate("""(id) => !!document.getElementById('adstatus' + id)""", cid)
            log('id=%s p=%s t=%s -> bal %s (d=%s) present=%s' % (cid, c['price'], timer, nb, delta, present))
            if nb is not None:
                b = nb
            if not (delta and delta > 0.0001):
                fail.add(cid)
            else:
                done += 1
            if b is not None and b >= TARGET:
                log('TARGET REACHED balance=%s' % b)
                break
        log('FINAL balance: %s | done=%s' % (b, done))
        browser.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
