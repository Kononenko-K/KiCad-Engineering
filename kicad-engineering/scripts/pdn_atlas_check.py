"""Exercise an atlas in Chromium and save real browser previews (Playwright)."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--atlas',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True,help='External screenshot/report directory')
    parser.add_argument('--browser',type=Path,help='Optional installed Chromium executable')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    errors=[];checked=[]
    with sync_playwright() as p:
        options=dict(headless=True)
        if args.browser:options['executable_path']=str(args.browser.resolve())
        browser=p.chromium.launch(**options)
        page=browser.new_page(viewport=dict(width=1480,height=1100),device_scale_factor=1)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(args.atlas.resolve().as_uri())
        page.wait_for_function('Array.from(images.values()).every(im=>im.complete && im.naturalWidth>0)')
        count=page.locator('#scenario option').count()
        assert count>0
        for i in range(count):
            page.select_option('#scenario',str(i));page.check('#all')
            expected=page.evaluate('selected().layers.length')
            assert page.locator('.layercanvas').count()==expected
            for mode in ['drop','density']:
                page.click('#'+mode)
                assert page.locator('#'+mode).get_attribute('class')=='active'
            if page.locator('[data-v]').count():
                row=page.locator('[data-v]').first;row.click()
                assert page.evaluate('highlight')==row.get_attribute('data-v')
            page.uncheck('#vias');page.check('#vias');page.uncheck('#all');page.click('#drop')
            page.screenshot(path=str(args.output/('case_'+str(i)+'_overview.png')))
            page.click('#density');page.locator('#cards').screenshot(path=str(args.output/('case_'+str(i)+'_layers.png')))
            checked.append(dict(index=i,layers=expected,current_a=page.evaluate('selected().totalCurrent')))
        # Equal scales and extents are essential for before/after interpretation.
        assert page.evaluate('''() => DATA.every(s=>DATA.filter(t=>t.group===s.group).every(t=>
            JSON.stringify(s.limits)===JSON.stringify(t.limits) && JSON.stringify(s.bounds)===JSON.stringify(t.bounds)))''')
        page.set_viewport_size(dict(width=800,height=1100));page.screenshot(path=str(args.output/'narrow.png'))
        browser.close()
    (args.output/'browser_check.json').write_text(json.dumps(dict(errors=errors,cases=checked),indent=2)+'\n')
    if errors:raise RuntimeError(errors)
    print('Browser passed:',count,'cases; both maps, layers, via controls and shared scales')


if __name__=='__main__':main()
