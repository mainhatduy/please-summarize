"""Shared helpers for preparing downloaded videos for Discord uploads."""

import asyncio
import json
import logging
import os

DISCORD_TARGET_MB = 9.5
_AUDIO_BITRATE = 128_000
_X264_ARGS = ("-c:v", "libx264", "-preset", "ultrafast")
_AAC_ARGS = ("-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart")


def file_size_mb(path: str) -> float:
    return os.path.getsize(path) / (1024 * 1024)


async def _ffprobe(file_path: str, *args: str) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        *args,
        file_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    return json.loads(stdout)


async def _is_h265(file_path: str, *, log: logging.Logger, source: str) -> bool | None:
    """Return whether the first video stream uses H.265/HEVC, or ``None`` if unknown."""
    try:
        info = await _ffprobe(file_path, "-show_streams", "-select_streams", "v:0")
        codec = info.get("streams", [{}])[0].get("codec_name", "")
    except Exception as error:
        log.warning("[%s] ffprobe check failed: %s", source, error)
        return None
    log.debug("[%s] Video codec: %s", source, codec)
    return codec in ("hevc", "h265")


async def _get_duration(file_path: str, *, log: logging.Logger, source: str) -> float:
    """Read the video duration in seconds with ffprobe (0 when unknown)."""
    try:
        info = await _ffprobe(file_path, "-show_format")
        return float(info.get("format", {}).get("duration", 0))
    except Exception as error:
        log.warning("[%s] ffprobe duration failed: %s", source, error)
        return 0


async def _transcode(
    src: str, suffix: str, ffmpeg_args: list[str], *, log: logging.Logger, source: str
) -> str:
    """Run ffmpeg into a sibling file and replace ``src`` with it.

    Returns the path of the usable video: ``src`` on success or when ffmpeg fails
    (the original is kept), or the new file if it could not be renamed over ``src``.
    """
    stem, _ = os.path.splitext(src)
    dst = f"{stem}_{suffix}.mp4"
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-y",
            "-i",
            src,
            *ffmpeg_args,
            dst,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as error:
        log.warning("[%s] ffmpeg unavailable, keeping original video: %s", source, error)
        return src
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        log.error(
            "[%s] ffmpeg %s failed: %s", source, suffix, stderr.decode(errors="replace")[-500:]
        )
        return src

    try:
        os.replace(dst, src)
    except OSError:
        return dst
    log.info("[%s] ffmpeg %s xong: %.1f MB", source, suffix, file_size_mb(src))
    return src


async def _convert_codec(src: str, *, log: logging.Logger, source: str) -> str:
    """Convert H.265 to H.264 while preserving the original resolution."""
    log.info("[%s] Convert codec H.265 → H.264: %s", source, os.path.basename(src))
    args = [*_X264_ARGS, "-crf", "23", *_AAC_ARGS]
    return await _transcode(src, "h264", args, log=log, source=source)


async def _compress_to_fit(src: str, *, log: logging.Logger, source: str) -> str:
    """Scale to 720p and target a bitrate below Discord's upload limit."""
    duration = await _get_duration(src, log=log, source=source)
    if duration <= 0:
        log.warning("[%s] Không lấy được duration, bỏ qua compress", source)
        return src

    target_bits = DISCORD_TARGET_MB * 1024 * 1024 * 8
    bitrate = max(int(target_bits / duration - _AUDIO_BITRATE), 100_000)
    log.info(
        "[%s] Compress %.1fMB → ≤%.1fMB (720p, %skbps, %.0fs)",
        source,
        file_size_mb(src),
        DISCORD_TARGET_MB,
        bitrate // 1000,
        duration,
    )
    args = [
        "-vf",
        "scale=-2:720",
        *_X264_ARGS,
        "-b:v",
        str(bitrate),
        "-maxrate",
        str(bitrate),
        "-bufsize",
        str(bitrate * 2),
        *_AAC_ARGS,
    ]
    return await _transcode(src, "compressed", args, log=log, source=source)


async def ensure_discord_ready(file_path: str, *, log: logging.Logger, source: str) -> str:
    """Ensure a video is H.264 and targets a size below 10 MB.

    - H.264 (or unknown codec) ≤ limit → send as is
    - H.265 ≤ limit → convert codec, keep resolution
    - > limit → scale to 720p with a target bitrate
    """
    is_h265 = await _is_h265(file_path, log=log, source=source)
    if file_size_mb(file_path) <= DISCORD_TARGET_MB:
        if not is_h265:
            return file_path
        file_path = await _convert_codec(file_path, log=log, source=source)
        new_size = file_size_mb(file_path)
        if new_size <= DISCORD_TARGET_MB:
            return file_path
        log.info("[%s] Convert xong %.1fMB > limit → compress tiếp", source, new_size)
    return await _compress_to_fit(file_path, log=log, source=source)


def remove_downloads(download_dir: str, *paths: str | None, log: logging.Logger) -> None:
    """Delete downloaded files and their request folder when it becomes empty."""
    for path in paths:
        if not path:
            continue
        try:
            if os.path.exists(path):
                os.remove(path)
                log.debug("Cleaned up: %s", path)
        except OSError as error:
            log.warning("Failed to cleanup %s: %s", path, error)
            continue
        parent = os.path.dirname(path)
        if parent != download_dir and os.path.commonpath((download_dir, parent)) == download_dir:
            try:
                os.rmdir(parent)
            except OSError:
                pass
