import pytest
from playwright.sync_api import Page, expect, TimeoutError

def test_click_button_with_dynamic_id(page: Page):
    page.goto("http://www.uitestingplayground.com/hiddenlayers")
    button = page.locator("button.btn.btn-success")
    button.click()
    with pytest.raises(expected_exception=TimeoutError):
        button.click(timeout=2000)