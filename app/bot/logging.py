"""Logging configuration for the Discord bot."""

import json
import logging
import queue
import threading
import urllib.request

from app.core.config import Config

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_QUIET_LIBRARIES = (
    "discord",
    "discord.http",
    "discord.gateway",
    "discord.client",
    "httpx",
    "httpcore",
)


class DiscordWebhookHandler(logging.Handler):
    """Forward log records to a Discord webhook from a background thread."""

    def __init__(self, webhook_url: str) -> None:
        super().__init__(level=logging.INFO)
        self.webhook_url = webhook_url
        self._queue: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._worker, daemon=True, name="log-webhook").start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._queue.put(self.format(record))
        except Exception:
            self.handleError(record)

    def _worker(self) -> None:
        while True:
            message = self._queue.get()
            try:
                request = urllib.request.Request(
                    self.webhook_url,
                    data=json.dumps({"content": message[:1900]}).encode(),
                    headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
                    method="POST",
                )
                urllib.request.urlopen(request, timeout=5).close()
            except Exception:
                pass  # Never let log delivery failures affect the bot.
            finally:
                self._queue.task_done()


def configure_logging() -> logging.Logger:
    logging.basicConfig(level=logging.DEBUG, format=_LOG_FORMAT, datefmt=_DATE_FORMAT)

    logger = logging.getLogger("bot")
    if Config.DISCORD_WEBHOOK_URL and not any(
        isinstance(handler, DiscordWebhookHandler) for handler in logger.handlers
    ):
        handler = DiscordWebhookHandler(Config.DISCORD_WEBHOOK_URL)
        handler.setFormatter(logging.Formatter(_LOG_FORMAT, _DATE_FORMAT))
        logger.addHandler(handler)

    for library in _QUIET_LIBRARIES:
        library_logger = logging.getLogger(library)
        library_logger.setLevel(logging.INFO)
        library_logger.propagate = False

    return logger


log = configure_logging()
