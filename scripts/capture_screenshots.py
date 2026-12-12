"""Capture the real Demo UI with disposable fictional data.

Run with a Python environment containing netcontrol and playwright. Install a
Playwright Chromium browser first, or set CHROMIUM_PATH to a local executable.
No participant answers or credentials are included in the screenshots.
"""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def serve():
    from netcontrol import auth, config, flightplan
    from netcontrol.station import build_station
    from netcontrol.server.app import create_app
    with TemporaryDirectory() as directory:
        cfg = config.from_dict({
            'mode':'demo', 'exercise':'atc', 'data_dir':directory,
            'station':{'service':'murs', 'channel':'MURS3', 'certified_radio':True, 'operator':'Demo instructor'},
            'server':{'event_name':'Cedar Training Sector'},
            'admin':{'admin_password_hash':auth.hash_password(os.environ['NC_CAPTURE_PASSWORD'])},
            'speech':{'tts_backend':'tone'}, 'audio':{'output_backend':'null'},
            'atc':{'enabled':True, 'demo_ground_exercise':True},
        })
        station = build_station(cfg, realtime=False)
        plan = station.plans.submit(flightplan.parse({
            'team':'Demo Crew', 'callsign':'SIM172', 'aircraft_type':'C172',
            'rules':'VFR', 'departure':'ZCDA', 'destination':'ZPNB',
            'cruise_altitude_ft':7500, 'souls_on_board':2,
        }))
        station.plans.set_status(plan.plan_id, flightplan.ACCEPTED)
        station.start()
        app = create_app(cfg, station.controller, station.scoreboard, station.store,
                         plans=station.plans, atc=station.atc, simulator=station.simulator,
                         station=station)
        try:
            app.run(host='127.0.0.1', port=int(os.environ['NC_CAPTURE_PORT']))
        finally:
            station.close()


def capture():
    from playwright.sync_api import sync_playwright, expect
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    secret = secrets.token_urlsafe(24)
    env = dict(os.environ, NC_CAPTURE_PASSWORD=secret, NC_CAPTURE_PORT=str(port))
    base = f'http://127.0.0.1:{port}'
    out = ROOT/'docs/screenshots'; out.mkdir(exist_ok=True)
    process = subprocess.Popen([sys.executable, __file__, '--serve'], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base,timeout=.2); break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('Demo server did not start')
        with sync_playwright() as pw:
            options = {'executable_path':os.environ['CHROMIUM_PATH']} if os.environ.get('CHROMIUM_PATH') else {}
            browser = pw.chromium.launch(**options, args=['--no-sandbox'])
            page = browser.new_page(viewport={'width':1440,'height':1100}, device_scale_factor=1)
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda msg: errors.append(msg.text) if msg.type=='error' else None)
            page.goto(base+'/sign-in')
            expect(page.get_by_role('heading', name='Competitor sign-in')).to_be_visible()
            expect(page.get_by_role('img', name='Flight Sim Cyber Team')).to_be_visible()
            page.keyboard.press('Tab')
            skip = page.get_by_role('link', name='Skip to workspace')
            expect(skip).to_be_focused()
            assert skip.evaluate("(node) => getComputedStyle(node).outlineStyle !== 'none'")
            page.keyboard.press('Enter')
            expect(page.locator('#workspace')).to_be_focused()
            expect(page.locator('#role')).to_have_value('admin')
            expect(page.get_by_text('No password is set for:', exact=False)).to_have_count(0)
            page.fill('#password','incorrect-demo-password')
            page.get_by_role('button',name='Sign in',exact=True).click()
            expect(page.get_by_role('alert')).to_be_visible()
            errors[:] = [error for error in errors if "401" not in error]
            expect(page.locator('#role')).to_have_value('admin')
            page.fill('#password',secret)
            page.get_by_role('button',name='Sign in',exact=True).click()

            page.wait_for_url(base+'/admin', timeout=5000)
            page.locator('[data-scenario-action="start"]').click()
            expect(page.locator('#scenario-state')).to_contain_text('running')
            expect(page.locator('#plans')).to_contain_text('SIM172')
            # Channel handler must load under the original strict CSP.
            page.locator('#set-channel').click()
            expect(page.locator('#channel-result')).to_contain_text('Now on')
            expect(page.get_by_role('region', name='Flight progress, scrollable table')).to_be_visible()
            action = page.get_by_role('button', name='Mark active FP0001')
            action.focus()
            with page.expect_response(lambda response: response.url.endswith('/api/atc/state')):
                pass
            expect(action).to_be_focused()
            plan_status = '**/api/flightplans/FP0001/status'
            page.route(plan_status, lambda route: route.fulfill(status=409, json={'error': 'Test rejection'}))
            action.click()
            expect(page.locator('#plan-result')).to_contain_text('Test rejection')
            page.unroute(plan_status)
            errors[:] = [error for error in errors if '409' not in error]
            action.click()
            expect(page.locator('#plan-result')).to_contain_text('now active')
            page.get_by_role('button', name='Run the radio check').click()
            expect(page.locator('#radio-status')).to_contain_text('Radio check')
            expect(page.locator('#radiotest li').first).to_be_visible()
            contrast = page.locator('.workstation-nav a').first.evaluate("""(node) => {
                const luminance = (color) => color.match(/[0-9]+/g).slice(0,3).map(Number)
                  .map((v) => v/255).map((v) => v <= .04045 ? v/12.92 : ((v+.055)/1.055)**2.4)
                  .reduce((sum,v,i) => sum + v*[.2126,.7152,.0722][i], 0);
                const fg = luminance(getComputedStyle(node).color);
                const bg = luminance(getComputedStyle(node.parentElement).backgroundColor);
                return (Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
            }""")
            assert contrast >= 4.5, f"Navigation contrast {contrast:.2f}"
            page.screenshot(path=str(out/'01-exercise-control.png'),full_page=True)
            page.goto(base+'/console')
            expect(page.locator('#lamp-caption')).not_to_have_text('standing by')
            page.screenshot(path=str(out/'02-communications.png'),full_page=True)
            page.goto(base+'/?team=Demo%20Crew')
            page.get_by_role('button', name='Check in', exact=True).click()
            expect(page.locator('body')).not_to_contain_text('Cross site request refused')
            expect(page.locator('main')).to_be_visible()
            page.goto(base+'/?team=Demo%20Crew')
            page.screenshot(path=str(out/'03-crew-messages.png'),full_page=True)
            for route in ['/', '/admin','/console','/flightplan','/scoreboard','/sign-in']:
                page.set_viewport_size({'width':390,'height':844})
                page.goto(base+route)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), route+' overflows'
            page.goto(base+'/?team=Demo%20Crew')
            page.screenshot(path=str(out/'04-crew-mobile.png'),full_page=True)
            assert not errors, errors

            page.goto(base+'/admin')
            page.get_by_role('link', name='Competitor accounts').click()
            page.get_by_label('Team name').fill('Demo Crew')
            page.get_by_label('Administrator password', exact=True).fill(secret)
            page.get_by_role('button', name='Create account').click()
            access_code = page.locator('#issued-crew-code').inner_text()
            crew = browser.new_page(viewport={'width':320, 'height':844})
            crew.goto(base+'/sign-in')
            expect(crew.get_by_role('heading', name='Competitor sign-in')).to_be_visible()
            expect(crew.get_by_role('link', name='Open practice without an account')).to_have_count(0)
            crew.get_by_label('Team name').fill('Demo Crew')
            crew.get_by_label('Access code').fill('incorrect-demo-access-code')
            crew.get_by_role('button', name='Sign in as competitor').click()
            expect(crew.get_by_role('alert')).to_have_text('Incorrect team name or access code.')
            expect(crew.get_by_role('heading', name='Staff sign-in')).to_be_visible()
            expect(crew.get_by_label('Team name')).to_have_value('Demo Crew')
            expect(crew.get_by_label('Access code')).to_have_value('')
            crew.goto(base+'/sign-in')
            crew.get_by_label('Team name').fill('Demo Crew')
            crew.get_by_label('Access code').fill(access_code)
            crew.get_by_role('button', name='Sign in as competitor').click()
            crew.wait_for_url(base+'/')
            crew.get_by_role('link', name='Flight plans').click()
            expect(crew.get_by_label('Team', exact=True)).to_have_value('Demo Crew')
            assert not crew.get_by_label('Team', exact=True).is_editable()
            assert crew.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert crew.request.get(base+'/api/admin/state').status == 403
            replace = page.locator('li').filter(has=page.get_by_role('button', name='Replace access code for Demo Crew'))
            replace.get_by_label('Administrator password').fill(secret)
            replace.get_by_role('button', name='Replace access code for Demo Crew').click()
            assert crew.request.get(base+'/api/board').status == 401
            page.get_by_role('link', name='Back to Administration').click()
            page.locator('[data-scenario-action="stop"]').click()
            expect(page.locator('#scenario-state')).to_contain_text('stopped')
            page.locator('[data-scenario-action="reset"]').click()
            expect(page.locator('#scenario-feedback')).to_contain_text('Enter the Administrator password')
            page.get_by_label('Administrator password to reset').fill(secret)
            page.locator('[data-scenario-action="reset"]').click()
            expect(page.locator('#scenario-state')).to_contain_text('ready')
            page.get_by_role('link', name='Activity log').click()
            page.get_by_label('Category').select_option('sign-in')
            page.get_by_role('button', name='Filter').click()
            attempt_rows = page.get_by_role('row').filter(has_text='Demo Crew')
            expect(attempt_rows.filter(has_text='HTTP 302')).to_have_count(1)
            expect(attempt_rows.filter(has_text='HTTP 401')).to_have_count(1)
            assert not page.get_by_text(access_code, exact=False).count()
            browser.close()
        print('Captured four Demo screenshots; desktop, mobile, channel handler and browser error checks passed.')
    finally:
        process.terminate(); process.wait(timeout=10)


if __name__=='__main__':
    serve() if '--serve' in sys.argv else capture()
