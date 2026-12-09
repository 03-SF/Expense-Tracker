"""Shared Selenium fixtures for the Tally test suite."""
import os
import time
import urllib.request
import uuid

import pytest
from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException, WebDriverException
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait


BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000").rstrip("/")
TEST_PREFIX = "selenium-"


def wait_for_app(timeout=90):
    """Block until the application reports a healthy database connection."""
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/health", timeout=5) as response:
                if response.status == 200:
                    return
        except Exception as error:  # noqa: BLE001 - any failure just means "not ready yet"
            last_error = error
        time.sleep(2)
    raise RuntimeError(f"Application at {BASE_URL} was not ready: {last_error}")


@pytest.fixture(scope="session")
def driver():
    wait_for_app()

    options = webdriver.ChromeOptions()
    options.binary_location = os.environ.get("CHROME_BIN", "/usr/bin/chromium")
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1366,1000")

    service = Service(executable_path=os.environ.get("CHROMEDRIVER", "/usr/bin/chromedriver"))
    browser = webdriver.Chrome(service=service, options=options)
    browser.implicitly_wait(2)
    yield browser
    browser.quit()


@pytest.fixture()
def wait(driver):
    return WebDriverWait(driver, 10)


@pytest.fixture()
def app(driver, wait):
    """Small page object so each test reads like a user story."""
    return TallyPage(driver, wait)


@pytest.fixture(autouse=True)
def clean_test_data(driver, wait):
    """Remove every expense the tests created, even when a test fails half way."""
    yield
    page = TallyPage(driver, wait)
    page.delete_all_with_prefix(TEST_PREFIX)


def is_gone(element):
    """Wait condition: True once the element no longer belongs to the page.

    Chrome reports a navigated-away element either as a stale reference or as
    "Node with given id does not belong to the document", so accept both.
    """
    def _check(driver):
        try:
            element.is_enabled()
            return False
        except WebDriverException:
            return True
    return _check


def unique_title(label):
    return f"{TEST_PREFIX}{label}-{uuid.uuid4().hex[:8]}"


class TallyPage:
    def __init__(self, driver, wait):
        self.driver = driver
        self.wait = wait

    def open(self, query=""):
        self.driver.get(f"{BASE_URL}/{query}")
        self.wait.until(EC.presence_of_element_located((By.ID, "month-total")))

    def add_expense(self, title, amount, category_label, note=""):
        d = self.driver
        d.find_element(By.ID, "title").clear()
        d.find_element(By.ID, "title").send_keys(title)
        d.find_element(By.ID, "amount").clear()
        d.find_element(By.ID, "amount").send_keys(str(amount))
        self.pick_category(category_label)
        d.find_element(By.ID, "note").clear()
        d.find_element(By.ID, "note").send_keys(note)
        button = d.find_element(By.ID, "add-btn")
        button.click()
        # Wait for the old page to go away before reading the new one.
        self.wait.until(is_gone(button))
        self.wait.until(EC.presence_of_element_located((By.ID, "month-total")))

    def pick_category(self, label):
        Select(self.driver.find_element(By.ID, "category")).select_by_visible_text(label)

    def amount_of(self, element_id):
        """Read the plain decimal stored in a data-amount attribute."""
        value = self.driver.find_element(By.ID, element_id).get_attribute("data-amount")
        return float(value)

    def titles_on_page(self):
        for _ in range(5):
            try:
                return [
                    e.text
                    for e in self.driver.find_elements(By.CSS_SELECTOR, ".expense-title")
                ]
            except StaleElementReferenceException:
                time.sleep(0.5)
        return []

    def row_for(self, title):
        for row in self.driver.find_elements(By.CSS_SELECTOR, "tr.expense-row"):
            if row.find_element(By.CSS_SELECTOR, ".expense-title").text == title:
                return row
        return None

    def delete(self, title):
        row = self.row_for(title)
        assert row is not None, f"No row found for {title}"
        row.find_element(By.CSS_SELECTOR, "button.delete-btn").click()
        # The old row must disappear before we read the refreshed page.
        self.wait.until(is_gone(row))
        self.wait.until(EC.presence_of_element_located((By.ID, "month-total")))

    def flash_text(self, kind):
        elements = self.driver.find_elements(By.CSS_SELECTOR, f".flash-{kind}")
        return " ".join(e.text for e in elements)

    def delete_all_with_prefix(self, prefix):
        for _ in range(50):
            self.open("?month=all")
            rows = [
                r for r in self.driver.find_elements(By.CSS_SELECTOR, "tr.expense-row")
                if r.find_element(By.CSS_SELECTOR, ".expense-title").text.startswith(prefix)
            ]
            if not rows:
                return
            target = rows[0]
            target.find_element(By.CSS_SELECTOR, "button.delete-btn").click()
            self.wait.until(is_gone(target))
            self.wait.until(EC.presence_of_element_located((By.ID, "month-total")))