"""Messages to your phone when the bot needs you (Discord webhook or Telegram bot)."""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request

log = logging.getLogger(__name__)


class Alerter:
    def __init__(self, discord_webhook: str = "", telegram_token: str = "", telegram_chat_id: str = "",
                 min_interval: float = 300.0, opener=None, clock=time.time):
        self.discord_webhook = discord_webhook or ""
        self.telegram_token = telegram_token or ""
        self.telegram_chat_id = str(telegram_chat_id or "")
        self.min_interval = min_interval
        self.opener = opener or (lambda req: urllib.request.urlopen(req, timeout=10))
        self.clock = clock
        self._last: dict[str, float] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.discord_webhook or (self.telegram_token and self.telegram_chat_id))

    def send(self, text: str, key: str | None = None) -> bool:
        """Send text to every configured channel. Repeats of the same key are
        held back for min_interval seconds. Returns True if anything was sent."""
        if not self.enabled:
            return False
        key = key or text
        now = self.clock()
        if now - self._last.get(key, -1e18) < self.min_interval:
            return False
        self._last[key] = now
        sent = False
        if self.discord_webhook:
            body = json.dumps({"content": text[:1900]}).encode("utf-8")
            sent |= self._post(self.discord_webhook, body, "application/json")
        if self.telegram_token and self.telegram_chat_id:
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            body = urllib.parse.urlencode({"chat_id": self.telegram_chat_id, "text": text[:4000]}).encode()
            sent |= self._post(url, body, "application/x-www-form-urlencoded")
        return sent

    def _post(self, url: str, body: bytes, content_type: str) -> bool:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type,
                                                              "User-Agent": "hayday-bot"})
        try:
            self.opener(req)
            return True
        except Exception as e:  # never let an alert crash the bot
            log.warning("could not send alert: %s", e)
            return False
