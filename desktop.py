"""
macOS Desktop Entrypoint for Polymarket Sports Odds Finder.

Starts the local Flask server on a deterministic preferred port (so browser
localStorage settings persist across launches) and hosts the UI inside a native
macOS WKWebView window via pywebview.
"""

from __future__ import annotations

import socket
import threading
import time
import webbrowser
from typing import Optional

import webview
from werkzeug.serving import make_server

from app import app

APP_TITLE = "Polymarket Sports Odds Finder"
PREFERRED_PORTS = list(range(5055, 5066))

EXTERNAL_LINK_JS = """
(function() {
  if (window.__desktopExternalLinksBound) return;
  window.__desktopExternalLinksBound = true;
  document.addEventListener("click", function(e) {
    const link = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!link) return;
    const href = link.getAttribute("href") || "";
    const isExternal = /^https?:\\/\\//i.test(href) && !href.startsWith(window.location.origin);
    if (isExternal || link.target === "_blank") {
      e.preventDefault();
      if (window.pywebview && window.pywebview.api && window.pywebview.api.open_external) {
        window.pywebview.api.open_external(link.href);
      }
    }
  }, true);
})();
"""


class DesktopApi:
    """JS-to-Python bridge exposed to the webview."""

    def open_external(self, url: str) -> None:
        """Open external links (e.g. Polymarket event pages) in the default browser."""
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            webbrowser.open(url)


def _pick_port() -> int:
    """Return the first available preferred port, or an ephemeral port if all are busy."""
    for port in PREFERRED_PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.2)
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(port: int, timeout: float = 5.0) -> None:
    """Block until the local Flask server accepts TCP connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.1)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)


def main() -> None:
    port = _pick_port()
    server = make_server("127.0.0.1", port, app, threaded=True)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    _wait_for_server(port)

    window: Optional[webview.Window] = webview.create_window(
        APP_TITLE,
        url=f"http://127.0.0.1:{port}",
        js_api=DesktopApi(),
        width=1380,
        height=900,
        min_size=(960, 640),
        background_color="#ff5a00",
        text_select=True,
    )

    def on_loaded() -> None:
        if window is not None:
            window.evaluate_js(EXTERNAL_LINK_JS)

    def on_closed() -> None:
        server.shutdown()

    window.loaded += on_loaded
    window.closed += on_closed

    webview.start()


if __name__ == "__main__":
    main()
