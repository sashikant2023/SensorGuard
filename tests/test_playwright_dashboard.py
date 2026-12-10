"""Headless Playwright browser test verifying live dashboard alerts, chart, and acknowledge."""

from __future__ import annotations

import pytest
from playwright.sync_api import sync_playwright

from sensorguard.models import Alert
from sensorguard.services import ingest_dataset


@pytest.mark.django_db(transaction=True)
def test_playwright_live_dashboard_alerts_and_acknowledge(live_server) -> None:
    run = ingest_dataset(
        run_id="pw_live_run",
        generate=True,
        seed=42,
        duration_s=650,
        inject_anomalies=True,
        run_checks=True,
        check_mode="C",
    )
    initial_open = Alert.objects.filter(run=run, acknowledged=False).count()
    assert initial_open > 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        console_errors: list[str] = []
        page.on(
            "pageerror",
            lambda err: console_errors.append(str(err)),
        )

        page.goto(f"{live_server.url}/?run_id={run.run_id}", wait_until="networkidle")

        # Verify Poppins font is loaded and applied globally
        font_info = page.evaluate(
            """async () => {
                await document.fonts.ready;
                return {
                    bodyFont: getComputedStyle(document.body).fontFamily,
                    headingFont: getComputedStyle(document.querySelector('h1')).fontFamily,
                    chartFont: window.Chart ? window.Chart.defaults.font.family : '',
                    poppinsLoaded: document.fonts.check('16px Poppins'),
                };
            }"""
        )
        assert "Poppins" in font_info["bodyFont"]
        assert "Poppins" in font_info["headingFont"]
        assert "Poppins" in font_info["chartFont"]
        assert font_info["poppinsLoaded"] is True

        # Verify 4 sensor cards rendered and level shows ALERT
        for sensor in ("level", "inflow", "outflow", "pump_state"):
            assert page.locator(f"[data-sensor-card='{sensor}']").is_visible()

        assert page.locator("[data-sensor-status='level']").inner_text().strip() == "ALERT"

        # Verify Chart.js canvas has non-zero bounding box
        canvas_box = page.locator("#levelChart").bounding_box()
        assert canvas_box is not None
        assert canvas_box["width"] > 100
        assert canvas_box["height"] > 100

        # Verify active alert is rendered and click Acknowledge
        first_alert = page.locator("#active-alerts-list [data-alert-id]").first
        assert first_alert.is_visible()
        first_alert_id = int(first_alert.get_attribute("data-alert-id"))

        first_alert.locator("button.ack-btn").click()
        page.wait_for_function(
            f"(expected) => Number(document.getElementById('open-alerts-count').textContent) < expected",
            arg=initial_open,
            timeout=5000,
        )

        assert Alert.objects.get(pk=first_alert_id).acknowledged is True

        # Navigate across Alerts, Experiments, Rules tabs
        page.get_by_role("link", name="Alerts").click()
        page.wait_for_load_state("networkidle")
        assert "Alert History" in page.locator("h1").inner_text()

        page.get_by_role("link", name="Experiments").click()
        page.wait_for_load_state("networkidle")
        assert "Evaluation & Experiments" in page.locator("h1").inner_text()

        page.get_by_role("link", name="Rules").click()
        page.wait_for_load_state("networkidle")
        assert "Detection Rules Configuration" in page.locator("h1").inner_text()

        assert console_errors == []
        browser.close()
