#!/usr/bin/env python3
"""Renders one posting's page for no_text.py, in its own process, with Playwright.

Usage: headless_page.py <url> <selector of the posting's element> [<blocked host> ...]

No request reaches a blocked host or an address that is not on the public internet, redirects included: Playwright
does not show a redirect to its route handler, so each one is asked for without following it and checked hop by hop.
Prints JSON {status, url, title, html, block, password}; nothing when the page did not load.
"""
import json
import os
import sys
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
from public_address import public  # noqa: E402

MAX_HOPS = 6


def allowed(url, blocked):
    host = (urlsplit(url).hostname or "").rstrip(".")
    return not any(host == b or host.endswith("." + b) for b in blocked) and public(url)


def gate(route, blocked, seen):
    """Answers one request of the page. A page's redirect becomes a navigation of its own, which comes back here and
    leaves the browser at the right address; `seen` tells the caller to wait for it, and keeps the page's status."""
    request = route.request
    url = request.url
    try:
        if not allowed(url, blocked):
            return route.abort()
        response = route.fetch(max_redirects=0)
        for _ in range(MAX_HOPS):
            location = response.headers.get("location")
            if not (300 <= response.status < 400 and location):
                break
            url = urljoin(url, location)
            if not allowed(url, blocked):
                return route.abort()
            # Back to itself (it set a cookie): asked again here, as there is no other address to wait for.
            if request.is_navigation_request() and url != request.url:
                seen["from"] = request.url
                script = "<script>location.replace(%s)</script>" % json.dumps(url).replace("</", "<\\/")
                return route.fulfill(status=200, content_type="text/html", body=script)
            response = route.fetch(url=url, max_redirects=0)
        else:
            return route.abort()
        if request.is_navigation_request() and request.frame.parent_frame is None:
            seen["status"] = response.status
        return route.fulfill(response=response)
    except Exception:  # a request that fails is the page's loss, never the run's
        return route.abort()


def main():
    from playwright.sync_api import sync_playwright
    url, selector, blocked = sys.argv[1], sys.argv[2], sys.argv[3:]
    seen = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(service_workers="block")
        context.route("**/*", lambda route: gate(route, blocked, seen))
        # WebSockets do not pass the route above: none is opened.
        if hasattr(context, "route_web_socket"):   # Playwright 1.48+
            context.route_web_socket("**/*", lambda socket: socket.close())
        page = context.new_page()
        response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        for _ in range(MAX_HOPS):
            before = seen.pop("from", None)
            if not before:
                break
            page.wait_for_url(lambda now: now != before, wait_until="domcontentloaded", timeout=30000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        element = page.query_selector(selector)
        print(json.dumps({"status": seen.get("status") or (response.status if response else 0), "url": page.url,
                          "title": page.title(), "html": page.content(),
                          "block": element.inner_html() if element else "",
                          "password": bool(page.query_selector("input[type=password]"))}))
        browser.close()


if __name__ == "__main__":
    main()
