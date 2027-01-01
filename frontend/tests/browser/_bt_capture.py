from pathlib import Path
import os
def test_capture(page,site,select_backtest_instrument):
    page.set_viewport_size({"width":1850,"height":920})
    page.goto(site+"/backtesting")
    select_backtest_instrument("BTCUSDT")
    page.get_by_role("button",name="Run Backtest").wait_for()
    root=Path(".screenshots/backtesting")
    def shot(file):
        page.screenshot(path=root/(os.environ['SCREEN']+file+".png"),full_page=True)
    page.get_by_text("Strategy Configuration",exact=False).first.focus()
    shot("config")
    page.get_by_text("Strategy Configuration",exact=False).first.click()
    page.get_by_label("Use venue constraints").check()
    page.get_by_text("Research studies",exact=True).click()
    page.get_by_role("button",name="Register selected history").wait_for()
    shot("expanded")
    page.set_viewport_size({"width":390,"height":915})
    shot("mobile")
