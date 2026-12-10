import asyncio
import io
import time

from PIL import Image

from app.features.luck.pixel_art import TEXT_LEN, PixelArtBusyError, PixelArtService


def test_build_session_options_enforces_low_resource_limits() -> None:
    opts = PixelArtService._build_session_options()

    assert opts.intra_op_num_threads == 1
    assert opts.inter_op_num_threads == 1
    assert opts.enable_cpu_mem_arena is False
    assert opts.enable_mem_pattern is False


def test_sanitize_caption_filters_oov_and_caps_length() -> None:
    service = PixelArtService(idle_unload_seconds=0)
    raw = (
        "front-view xqzunknown golden dragon with glowing crown and "
        "tiny sparkles sword shield key star extra words"
    )

    sanitized, content_count, unknown = service.sanitize_caption(raw)
    tokens = sanitized.split()

    assert "xqzunknown" in unknown
    assert "xqzunknown" not in tokens
    assert len(tokens) == TEXT_LEN
    assert tokens[0] == "front-view"
    assert content_count >= 5


def test_generate_png_bytes_renders_256px_sprite_and_unloads_when_idle() -> None:
    service = PixelArtService(idle_unload_seconds=0.15, scale=16)

    assert service.is_loaded is False
    png_bytes = asyncio.run(service.generate_png_bytes("front-view red potion bottle", seed=42))

    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.format == "PNG"
        assert img.mode == "RGBA"
        assert img.size == (256, 256)

    assert service.is_loaded is True
    time.sleep(0.35)
    assert service.is_loaded is False


def test_generate_png_bytes_serializes_execution_and_caps_queue(monkeypatch) -> None:
    service = PixelArtService(max_queue=2, idle_unload_seconds=0)
    active_count = 0
    max_active = 0

    def slow_render(caption: str, seed: int | None = None) -> bytes:
        nonlocal active_count, max_active
        active_count += 1
        max_active = max(max_active, active_count)
        time.sleep(0.08)
        active_count -= 1
        return f"rendered:{caption}".encode()

    monkeypatch.setattr(service, "_render_sync", slow_render)

    async def run_burst():
        return await asyncio.gather(
            service.generate_png_bytes("one"),
            service.generate_png_bytes("two"),
            service.generate_png_bytes("three"),
            service.generate_png_bytes("four"),
            return_exceptions=True,
        )

    results = asyncio.run(run_burst())
    successes = [r for r in results if isinstance(r, bytes)]
    busy_errors = [r for r in results if isinstance(r, PixelArtBusyError)]

    assert max_active == 1
    assert len(successes) == 2
    assert len(busy_errors) == 2
    assert service.pending_jobs == 0
