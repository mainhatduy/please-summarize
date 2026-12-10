"""TikTok download service – dùng TikWM API (chính) + yt-dlp (fallback)."""

import asyncio
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from typing import Literal

import httpx
import yt_dlp

from app.features.media.video import ensure_discord_ready, file_size_mb, remove_downloads

log = logging.getLogger("bot.tiktok")

TIKWM_BASE_URL = "https://www.tikwm.com"


@dataclass
class TikTokResult:
    content_type: Literal["video", "slideshow"]
    # Video fields
    file_path: str | None = None
    file_size_mb: float = 0.0
    direct_url: str | None = None
    # Slideshow fields
    image_paths: list[str] = field(default_factory=list)

    @property
    def paths(self) -> list[str]:
        """Every local file belonging to this result."""
        return ([self.file_path] if self.file_path else []) + self.image_paths


def _absolute_tikwm_url(url: str) -> str:
    return f"{TIKWM_BASE_URL}{url}" if url.startswith("/") else url


def _image_extension(content_type: str) -> str:
    if "png" in content_type:
        return ".png"
    if "webp" in content_type:
        return ".webp"
    return ".jpg"


class TikTokService:
    """Xử lý download video/ảnh từ link TikTok qua TikWM API."""

    # Regex bắt các dạng URL TikTok phổ biến (bao gồm domain ngắn tt.site)
    TIKTOK_URL_PATTERN = re.compile(
        r"https?://(?:(?:(?:www|vm|vt|m)\.)?tiktok\.com|(?:www\.)?tt\.site)/\S+",
        re.IGNORECASE,
    )

    TIKWM_API_URL = f"{TIKWM_BASE_URL}/api/"

    _BROWSER_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(self) -> None:
        self._download_dir = tempfile.mkdtemp(prefix="tiktok_dl_")
        log.info("[tiktok] Download dir: %s", self._download_dir)

    def _http(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers=self._BROWSER_HEADERS, follow_redirects=True, timeout=timeout
        )

    def _new_request_dir(self) -> str:
        """Each download gets its own folder so concurrent requests never collide."""
        return tempfile.mkdtemp(prefix="req_", dir=self._download_dir)

    # ── Public API ────────────────────────────────────────────────────────────

    def detect_tiktok_url(self, text: str) -> str | None:
        """Trả về URL TikTok đầu tiên tìm thấy trong text, hoặc None."""
        match = self.TIKTOK_URL_PATTERN.search(text)
        if match is None:
            return None
        return match.group(0).rstrip(".,;:!?)]}>\"'") or None

    async def download(self, url: str) -> TikTokResult:
        """Download video hoặc ảnh slideshow từ TikTok URL qua TikWM API."""
        if "tt.site" in url.lower():
            url = await self._resolve_url(url)

        log.info("[tiktok] Fetching TikWM API for: %s", url)
        try:
            data = await self._fetch_tikwm(url)
        except Exception as error:
            log.error("[tiktok] TikWM API failed: %s", error, exc_info=True)
            data = None
        if not data:
            log.info("[tiktok] TikWM không có dữ liệu, chuyển sang yt-dlp...")
            return await self._download_with_ytdlp(url)

        images = data.get("images")
        if isinstance(images, list) and images:
            return await self._download_slideshow(images)
        return await self._download_video(data)

    def cleanup(self, *paths: str) -> None:
        """Xóa các file tạm đã cho (và thư mục request khi đã trống)."""
        remove_downloads(self._download_dir, *paths, log=log)

    # ── Internals ─────────────────────────────────────────────────────────────

    async def _resolve_url(self, url: str) -> str:
        """Resolve redirect cho các shortlink (như tt.site)."""
        try:
            async with self._http(timeout=10.0) as client:
                resp = await client.head(url)
                if resp.status_code < 400:
                    resolved = str(resp.url)
                else:
                    async with client.stream("GET", url) as stream_resp:
                        ok = stream_resp.status_code < 400
                        resolved = str(stream_resp.url) if ok else url
        except Exception as error:
            log.warning("[tiktok] Failed to resolve URL %s: %s", url, error)
            return url
        if resolved != url:
            log.info("[tiktok] Resolved URL: %s -> %s", url, resolved)
        return resolved

    async def _fetch_tikwm(self, url: str) -> dict | None:
        """Gọi TikWM API, trả về data dict hoặc None nếu API báo lỗi."""
        params: dict[str, str | int] = {"url": url, "count": 12, "cursor": 0, "web": 1, "hd": 1}
        async with self._http(timeout=20.0) as client:
            resp = await client.get(self.TIKWM_API_URL, params=params)
            resp.raise_for_status()
            result = resp.json()

        if result.get("code") != 0:
            log.warning("[tiktok] TikWM API error: %s", result.get("msg", "Unknown"))
            return None
        return result.get("data")

    async def _download_video(self, data: dict) -> TikTokResult:
        """Tải video không watermark (``hdplay`` hoặc ``play``) trả về bởi TikWM."""
        video_url = data.get("hdplay") or data.get("play")
        if not video_url:
            raise ValueError("TikWM API did not return a video URL")
        video_url = _absolute_tikwm_url(video_url)

        request_dir = self._new_request_dir()
        file_path = os.path.join(request_dir, f"{data.get('id', 'unknown')}.mp4")
        log.info("[tiktok] Downloading video: %s...", video_url[:80])
        try:
            async with self._http(timeout=60.0) as client:
                resp = await client.get(video_url)
                resp.raise_for_status()
            with open(file_path, "wb") as file:
                file.write(resp.content)
            file_path = await ensure_discord_ready(file_path, log=log, source="tiktok")
        except Exception:
            shutil.rmtree(request_dir, ignore_errors=True)
            raise

        size = file_size_mb(file_path)
        log.info("[tiktok] Video downloaded: %s (%.1f MB)", file_path, size)
        return TikTokResult(
            content_type="video", file_path=file_path, file_size_mb=size, direct_url=video_url
        )

    async def _download_slideshow(self, image_urls: list[str]) -> TikTokResult:
        """Tải từng ảnh slideshow; bỏ qua ảnh lỗi, chỉ báo lỗi khi không tải được ảnh nào."""
        log.info("[tiktok] Downloading %d slideshow images...", len(image_urls))
        request_dir = self._new_request_dir()
        paths: list[str] = []
        async with self._http(timeout=30.0) as client:
            for index, image_url in enumerate(image_urls):
                try:
                    resp = await client.get(_absolute_tikwm_url(image_url))
                    resp.raise_for_status()
                    ext = _image_extension(resp.headers.get("content-type", ""))
                    file_path = os.path.join(request_dir, f"slide_{index:03d}{ext}")
                    with open(file_path, "wb") as file:
                        file.write(resp.content)
                    paths.append(file_path)
                except Exception as error:
                    log.warning("[tiktok] Failed to download image %d: %s", index + 1, error)

        if not paths:
            shutil.rmtree(request_dir, ignore_errors=True)
            raise ValueError("Failed to download any slideshow images")
        log.info("[tiktok] Downloaded %d/%d images", len(paths), len(image_urls))
        return TikTokResult(content_type="slideshow", image_paths=paths)

    async def _download_with_ytdlp(self, url: str) -> TikTokResult:
        """Fallback: tải video bằng yt-dlp khi TikWM API thất bại."""
        log.info("[tiktok] yt-dlp fallback download: %s", url)
        request_dir = self._new_request_dir()

        def _extract_and_download() -> tuple[dict, str]:
            options = {
                "format": "best",
                "outtmpl": os.path.join(request_dir, "%(id)s.%(ext)s"),
                "quiet": True,
                "no_warnings": True,
                "nocheckcertificate": True,
                "source_address": "0.0.0.0",
                "extractor_args": {
                    "tiktok": {"api_hostname": ["api22-normal-c-useast2a.tiktokv.com"]}
                },
            }
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
                if "entries" in info:
                    info = info["entries"][0]
                return info, ydl.prepare_filename(info)

        try:
            info, file_path = await asyncio.to_thread(_extract_and_download)
            if not os.path.isfile(file_path):
                raise FileNotFoundError("yt-dlp did not create the TikTok video file")
            file_path = await ensure_discord_ready(file_path, log=log, source="tiktok")
        except Exception:
            shutil.rmtree(request_dir, ignore_errors=True)
            raise

        size = file_size_mb(file_path)
        log.info("[tiktok] yt-dlp video downloaded: %s (%.1f MB)", file_path, size)
        return TikTokResult(
            content_type="video",
            file_path=file_path,
            file_size_mb=size,
            direct_url=info.get("webpage_url") or info.get("url") or url,
        )
