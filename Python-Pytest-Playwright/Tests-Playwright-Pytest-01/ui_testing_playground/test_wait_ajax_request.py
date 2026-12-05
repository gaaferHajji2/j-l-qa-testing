from playwright.sync_api import Page, expect


def test_ajax_request(page: Page):
    page.goto('http://www.uitestingplayground.com/ajax')
    button = page.get_by_role('button', name='Button Triggering AJAX Request')
    button.click()
    data = page.locator('p.bg-success')
    data.wait_for(timeout=20000)

    expect(button).to_be_visible()
    expect(data).to_be_visible()