"""
BookMyShow Ticket Availability Checker
Checks every 2 minutes and sends a push notification via ntfy.sh.
"""

import ssl
import time
import urllib.request
import logging
import certifi
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# ---------------------------------------------------------------------------
# CONFIGURATION — fill this in before running
# ---------------------------------------------------------------------------
NTFY_TOPIC = "suhas-tickets-xyz"   # Change to any unique string (keep it private)

URL = "https://in.bookmyshow.com/sports/icc-men-s-t20-world-cup-2026-semi-final-2/ET00474271"
CHECK_INTERVAL_SECONDS = 120    # 2 minutes

# Text that signals tickets ARE available (case-insensitive)
AVAILABLE_SIGNALS = ["book now", "buy now", "book tickets"]

# Text that signals tickets are NOT yet available (case-insensitive)
UNAVAILABLE_SIGNALS = ["notify me", "coming soon", "sold out", "not available"]
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def send_notification(title: str, message: str) -> bool:
    """Send a push notification via ntfy.sh."""
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=message.encode(),
            headers={
                "Title": title,
                "Priority": "urgent",
                "Tags": "ticket,tada",
            },
            method="POST",
        )
        ctx = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
            if resp.status == 200:
                log.info("Push notification sent.")
                return True
            log.warning("ntfy response: %s", resp.status)
            return False
    except Exception as exc:
        log.error("Failed to send notification: %s", exc)
        return False


def check_tickets(page) -> tuple[str, str]:
    """
    Returns a tuple of (status, detail):
        ('available',   signal)  — booking button found
        ('unavailable', signal)  — sold-out / notify-me indicator found
        ('unknown',     '')      — page loaded but could not determine status
        ('error',       reason)  — page failed to load
    """
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=30_000)
        # Give JS time to render dynamic content
        page.wait_for_timeout(5_000)
    except PlaywrightTimeout:
        log.warning("Page load timed out.")
        return "error", "Page load timed out"
    except Exception as exc:
        log.error("Navigation error: %s", exc)
        return "error", str(exc)

    try:
        body_text = page.inner_text("body").lower()
    except Exception as exc:
        log.error("Could not read page body: %s", exc)
        return "error", str(exc)

    for signal in AVAILABLE_SIGNALS:
        if signal in body_text:
            log.info("Available signal found: '%s'", signal)
            return "available", signal.title()

    for signal in UNAVAILABLE_SIGNALS:
        if signal in body_text:
            log.info("Unavailable signal found: '%s'", signal)
            return "unavailable", signal.title()

    log.warning("Could not determine ticket status from page text.")
    return "unknown", ""


def run():
    notification_sent = False

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        )
        page = context.new_page()

        log.info("Starting ticket monitor. Checking every %d seconds.", CHECK_INTERVAL_SECONDS)
        log.info("URL: %s", URL)

        check_count = 0
        try:
            while True:
                check_count += 1
                status, detail = check_tickets(page)
                log.info("Status: %s (%s) [check #%d]", status, detail, check_count)

                if status == "available":
                    send_notification(
                        title="Tickets OPEN! Book Now",
                        message=f"ICC T20 WC Semi Final 2 tickets are OPEN!\n{URL}",
                    )
                elif status == "unknown":
                    send_notification(
                        title="Ticket Status Unknown",
                        message=f"{detail or 'Could not read page.'} Will check again in 2 minutes.",
                    )
                elif status == "unavailable" and check_count % 5 == 0:
                    # Send unavailable status every 5 checks (every 10 minutes)
                    send_notification(
                        title=f"Status: {detail}",
                        message=f"Tickets not available yet. Will check again in 2 minutes.",
                    )
                else:
                    log.info("Skipping notification (next status update at check #%d)", (check_count // 5 + 1) * 5)

                log.info("Next check in %d seconds...\n", CHECK_INTERVAL_SECONDS)
                time.sleep(CHECK_INTERVAL_SECONDS)

        except KeyboardInterrupt:
            log.info("Stopped by user.")
        finally:
            browser.close()


if __name__ == "__main__":
    run()
