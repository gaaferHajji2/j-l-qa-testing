from playwright.sync_api import Page, expect

def test_btn_click(page: Page):
    page.goto('http://www.uitestingplayground.com/click')

    btn = page.get_by_role('button', name='Button That Ignores DOM Click Event')
    btn.click()

    expect(btn).to_be_visible()
    expect(btn).to_be_enabled()
    expect(btn).to_have_class('btn btn-success')