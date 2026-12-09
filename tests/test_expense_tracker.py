"""Functional Selenium tests for the deployed Tally application."""
from selenium.webdriver.common.by import By

from conftest import unique_title


def test_home_page_loads_with_form_and_categories(app, driver):
    app.open()

    assert "Tally" in driver.title
    for field_id in ("title", "amount", "spent_on", "category", "note", "add-btn"):
        assert driver.find_element(By.ID, field_id).is_displayed(), field_id

    # All seven seeded categories must show up in the breakdown.
    for slug in ("food", "transport", "bills", "shopping", "health", "leisure", "other"):
        assert driver.find_element(By.ID, f"total-{slug}").is_displayed(), slug


def test_new_expense_appears_in_the_list(app):
    title = unique_title("groceries")
    app.open()
    app.add_expense(title, "1250.50", "Food", note="added by selenium")

    assert f"Added {title}." in app.flash_text("success")
    row = app.row_for(title)
    assert row is not None, "The new expense was not listed"
    assert "1,250.50" in row.find_element(By.CSS_SELECTOR, ".expense-amount").text
    assert row.find_element(By.CSS_SELECTOR, ".expense-category").text.strip() == "Food"


def test_category_total_and_month_total_increase(app):
    app.open()
    food_before = app.amount_of("total-food")
    month_before = app.amount_of("month-total")

    app.add_expense(unique_title("lunch"), "120.50", "Food")
    app.add_expense(unique_title("dinner"), "79.50", "Food")

    food_after = app.amount_of("total-food")
    month_after = app.amount_of("month-total")
    assert round(food_after - food_before, 2) == 200.00
    assert round(month_after - month_before, 2) == 200.00


def test_category_filter_shows_only_that_category(app, driver):
    food_title = unique_title("food-item")
    transport_title = unique_title("transport-item")
    app.open()
    app.add_expense(food_title, "300", "Food")
    app.add_expense(transport_title, "450", "Transport")

    driver.find_element(By.ID, "total-transport").click()
    app.wait.until(lambda d: "category=transport" in d.current_url)

    titles = app.titles_on_page()
    assert transport_title in titles
    assert food_title not in titles
    assert driver.find_element(By.ID, "clear-filter").is_displayed()


def test_deleting_an_expense_removes_it(app):
    title = unique_title("to-delete")
    app.open()
    app.add_expense(title, "99", "Other")
    assert title in app.titles_on_page()

    app.delete(title)

    assert title not in app.titles_on_page()
    assert f"Deleted {title}." in app.flash_text("success")


def test_invalid_input_is_rejected_with_clear_messages(app, driver):
    app.open()
    count_before = len(app.titles_on_page())

    # Submit the empty form, then a zero amount with a title.
    driver.find_element(By.ID, "add-btn").click()
    app.wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, ".flash-error"))
    errors = app.flash_text("error")
    assert "Enter a title for the expense." in errors
    assert "Enter the amount as a number" in errors

    app.add_expense(unique_title("zero"), "0", "Food")
    assert "The amount must be greater than zero." in app.flash_text("error")
    assert len(app.titles_on_page()) == count_before
