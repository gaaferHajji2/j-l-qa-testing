from playwright.sync_api import Page, expect

def test_click_button_with_dynamic_id(page: Page):
    page.goto("http://www.uitestingplayground.com/")
    load_delay = page.get_by_role('link', name='Load Delay')
    load_delay.click()
    button_after_delay = page.get_by_role('button', name='Button Appearing After Delay')
    expect(button_after_delay).to_be_visible()
    expect(button_after_delay).to_be_enabled()
    assert page.url == 'http://www.uitestingplayground.com/loaddelay'
