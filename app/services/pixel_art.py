"""Hardware-constrained ONNX pixel-art generation service.

Wraps the vendored ``mini-pixel-art`` ``m-p1`` ONNX model with strict
single-threaded CPU settings, sequential execution lock, bounded waiting
queue, and idle session unloading for 1-CPU / 2-GB-RAM servers.
"""

from __future__ import annotations

import asyncio
import gc
import io
import json
import logging
import os
import re
import secrets
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

# Enforce single-threaded BLAS/OpenMP execution before importing numpy/onnxruntime.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np
from PIL import Image

from app.core.config import Config

if TYPE_CHECKING:
    import onnxruntime as ort

log = logging.getLogger("bot.pixel_art")

PAD = 0
UNK = 1
NULL = 2
TEXT_LEN = 12
SPRITE_SIZE = 16
DEFAULT_UPSCALE = 16  # 16 * 16 = 256x256 PNG

_WORD_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
VIEW_WORDS = frozenset({"front-view", "three-quarter-view", "side-view", "top-down"})
_STOP_WORDS = frozenset(
    {"with", "a", "an", "the", "in", "of", "on", "and", "colors", "it", "its", "at", "to"}
)


class PixelArtBusyError(RuntimeError):
    """Raised when the pixel-art generation queue is at capacity."""


def extract_words(caption: str) -> list[str]:
    """Extract lowercase vocabulary-compatible tokens from a text prompt.

    Args:
        caption: Raw English text caption.

    Returns:
        Ordered list of normalized word tokens.
    """
    return _WORD_RE.findall(caption.lower())


def encode_caption(caption: str, vocab: dict[str, int]) -> list[int]:
    """Encode a caption into a fixed-length token ID sequence.

    Args:
        caption: Input English prompt.
        vocab: Mapping from lowercase token to integer vocabulary ID.

    Returns:
        Token ID list padded with ``PAD`` to ``TEXT_LEN`` elements.
    """
    ids = [vocab.get(word, UNK) for word in extract_words(caption)][:TEXT_LEN]
    return ids + [PAD] * (TEXT_LEN - len(ids))


class PixelArtService:
    """Generate 16x16 pixel-art sprites upscaled to PNG using ONNX Runtime.

    Concurrency is serialized via both an ``asyncio.Lock`` and a single-worker
    ``ThreadPoolExecutor`` so at most one inference runs at any moment. Idle
    sessions are unloaded automatically to reclaim memory on small servers.
    """

    def __init__(
        self,
        model_dir: str | Path | None = None,
        model_variant: str | None = None,
        max_queue: int | None = None,
        idle_unload_seconds: float | None = None,
        inference_timeout_seconds: float | None = None,
        scale: int = DEFAULT_UPSCALE,
    ) -> None:
        """Initialize service configuration without eagerly loading ONNX weights.

        Args:
            model_dir: Directory containing ``vocab.json``, ``palette.bin``, and
                the model variant subdirectory. Defaults to ``Config.PIXEL_MODEL_DIR``.
            model_variant: Subdirectory name of the ONNX variant (e.g. ``m-p1``).
            max_queue: Maximum concurrent callers allowed (1 running + waiting).
            idle_unload_seconds: Seconds of inactivity before unloading the ONNX
                session from memory. Set to ``0`` to disable idle unloading.
            inference_timeout_seconds: Maximum seconds a caller waits for queue +
                inference before timing out.
            scale: Nearest-neighbor integer scale factor applied to the 16x16 sprite.
        """
        self.model_dir = Path(model_dir or Config.PIXEL_MODEL_DIR)
        self.model_variant = model_variant or Config.PIXEL_MODEL_VARIANT
        self.max_queue = max_queue if max_queue is not None else Config.PIXEL_MAX_QUEUE
        self.idle_unload_seconds = (
            idle_unload_seconds
            if idle_unload_seconds is not None
            else Config.PIXEL_IDLE_UNLOAD_SECONDS
        )
        self.inference_timeout_seconds = (
            inference_timeout_seconds
            if inference_timeout_seconds is not None
            else Config.PIXEL_INFERENCE_TIMEOUT_SECONDS
        )
        self.scale = scale

        self._vocab: dict[str, int] | None = None
        self._sampler: dict[str, float | int] | None = None
        self._palette: np.ndarray | None = None
        self._pal_norm: np.ndarray | None = None
        self._session: ort.InferenceSession | None = None

        self._state_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pixel-art")
        self._async_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )
        self._waiting_jobs = 0
        self._active_jobs = 0
        self._generation_id = 0
        self._idle_timer: threading.Timer | None = None

    @property
    def vocab(self) -> dict[str, int]:
        """Return the lazily loaded word-to-ID vocabulary mapping."""
        if self._vocab is None:
            vocab_path = self.model_dir / "vocab.json"
            self._vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
        return self._vocab

    @property
    def sampler_config(self) -> dict[str, float | int]:
        """Return default sampler hyperparameters for the configured model variant."""
        if self._sampler is None:
            config_path = self.model_dir / self.model_variant / "config.json"
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            self._sampler = raw["sampler"]
        return self._sampler

    @property
    def is_loaded(self) -> bool:
        """Return True when the ONNX InferenceSession is currently resident in memory."""
        with self._state_lock:
            return self._session is not None

    @property
    def pending_jobs(self) -> int:
        """Return the number of jobs currently running or waiting in queue."""
        return self._waiting_jobs

    def is_queue_full(self) -> bool:
        """Return True when incoming jobs would exceed ``max_queue``."""
        return self._waiting_jobs >= self.max_queue

    def sanitize_caption(self, caption: str) -> tuple[str, int, list[str]]:
        """Filter a caption down to known vocabulary tokens up to ``TEXT_LEN``.

        Args:
            caption: Candidate English pixel-art prompt.

        Returns:
            Tuple of ``(sanitized_caption, content_word_count, unknown_words)``
            where ``content_word_count`` excludes view prefixes and stop words.
        """
        vocab = self.vocab
        known: list[str] = []
        unknown: list[str] = []
        for word in extract_words(caption):
            if word in vocab:
                if len(known) < TEXT_LEN:
                    known.append(word)
            else:
                unknown.append(word)

        content_count = sum(
            1 for word in known if word not in VIEW_WORDS and word not in _STOP_WORDS
        )
        return " ".join(known), content_count, unknown

    def _get_async_lock(self) -> asyncio.Lock:
        """Return an ``asyncio.Lock`` bound to the active event loop."""
        loop = asyncio.get_running_loop()
        lock = self._async_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._async_locks[loop] = lock
        return lock

    def _cancel_idle_timer_locked(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _schedule_idle_unload_locked(self, token: int) -> None:
        self._cancel_idle_timer_locked()
        if self.idle_unload_seconds <= 0:
            return
        timer = threading.Timer(
            self.idle_unload_seconds,
            self._unload_if_idle,
            args=(token,),
        )
        timer.daemon = True
        timer.start()
        self._idle_timer = timer

    def _unload_if_idle(self, expected_token: int) -> None:
        should_collect = False
        with self._state_lock:
            if (
                self._session is not None
                and self._active_jobs == 0
                and self._generation_id == expected_token
            ):
                self._session = None
                self._palette = None
                self._pal_norm = None
                self._idle_timer = None
                should_collect = True
        if should_collect:
            gc.collect()
            log.info("[pixel_art] Unloaded idle ONNX session to free memory.")

    def unload(self) -> None:
        """Explicitly release the ONNX session and palette buffers from memory."""
        with self._state_lock:
            self._cancel_idle_timer_locked()
            had_session = self._session is not None
            self._session = None
            self._palette = None
            self._pal_norm = None
            self._generation_id += 1
        if had_session:
            gc.collect()

    @staticmethod
    def _build_session_options() -> ort.SessionOptions:
        """Build low-memory, single-threaded ONNX Runtime session options."""
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        return opts

    def _ensure_session(self) -> tuple[ort.InferenceSession, np.ndarray, np.ndarray]:
        """Lazily initialize the ONNX session and palette arrays under lock."""
        with self._state_lock:
            self._cancel_idle_timer_locked()
            if self._session is None:
                import onnxruntime as ort

                model_path = self.model_dir / self.model_variant / "model.onnx"
                palette_path = self.model_dir / "palette.bin"
                if not model_path.exists():
                    raise FileNotFoundError(f"ONNX model not found at {model_path}")
                if not palette_path.exists():
                    raise FileNotFoundError(f"Palette file not found at {palette_path}")

                palette = np.frombuffer(palette_path.read_bytes(), np.uint8).reshape(-1, 3).copy()
                pal_norm = palette[1:].astype(np.float32) / 127.5 - 1.0
                sess = ort.InferenceSession(
                    str(model_path),
                    sess_options=self._build_session_options(),
                    providers=["CPUExecutionProvider"],
                )
                self._palette = palette
                self._pal_norm = pal_norm
                self._session = sess
                log.info("[pixel_art] Loaded ONNX model %s (1-thread, mem_arena=off).", model_path)

            assert self._palette is not None and self._pal_norm is not None
            return self._session, self._palette, self._pal_norm

    def _predict(
        self,
        session: ort.InferenceSession,
        z: np.ndarray,
        t: float,
        ids: np.ndarray,
    ) -> np.ndarray:
        return session.run(
            None,
            {
                "z": z.astype(np.float32),
                "t": np.full(len(z), t, np.float32),
                "cap_ids": ids.astype(np.int64),
            },
        )[0]

    def _sample(
        self,
        session: ort.InferenceSession,
        ids: np.ndarray,
        noise: np.ndarray,
    ) -> np.ndarray:
        sampler = self.sampler_config
        steps = int(sampler.get("steps", 16))
        cfg = float(sampler.get("cfg", 1.5))
        cfg_alpha = float(sampler.get("cfg_alpha", 1.5))
        t_stop = float(sampler.get("t_stop", 0.05))

        null = np.full_like(ids, PAD)
        null[:, 0] = NULL
        scale = np.array([cfg, cfg, cfg, cfg_alpha], np.float32).reshape(1, 4, 1, 1)
        ts = list(np.linspace(1.0, t_stop, steps)) + [0.0] if steps > 1 else [1.0, 0.0]

        z = noise.astype(np.float32).copy()
        for t, t_next in zip(ts[:-1], ts[1:], strict=True):
            xc, xu = np.split(
                self._predict(
                    session, np.concatenate([z, z]), float(t), np.concatenate([ids, null])
                ),
                2,
            )
            x0 = xu + scale * (xc - xu)
            ratio = np.float32(t_next / t)
            z = ratio * z + (1.0 - ratio) * x0
        return z

    @staticmethod
    def _snap_to_rgba(x: np.ndarray, palette: np.ndarray, pal_norm: np.ndarray) -> np.ndarray:
        px = x.transpose(0, 2, 3, 1).reshape(-1, 4)
        rgb_pred = px[:, :3]
        distances = (
            (rgb_pred * rgb_pred).sum(-1, keepdims=True)
            - 2.0 * rgb_pred @ pal_norm.T
            + (pal_norm * pal_norm).sum(-1)
        )
        tokens = distances.argmin(-1) + 1
        tokens[px[:, 3] < 0] = 0
        tokens = tokens.reshape(-1, SPRITE_SIZE * SPRITE_SIZE)

        rgb = palette[tokens]
        alpha = ((tokens != 0) * 255).astype(np.uint8)[..., None]
        return np.concatenate([rgb, alpha], -1).reshape(SPRITE_SIZE, SPRITE_SIZE, 4)

    def _render_sync(self, caption: str, seed: int | None = None) -> bytes:
        """Run synchronous single-image ONNX inference and return PNG bytes."""
        with self._state_lock:
            self._active_jobs += 1
            self._generation_id += 1
            self._cancel_idle_timer_locked()

        try:
            session, palette, pal_norm = self._ensure_session()
            sanitized, _, unknown = self.sanitize_caption(caption)
            if unknown:
                log.debug("[pixel_art] Ignored OOV tokens in '%s': %s", caption, unknown)
            ids = np.array([encode_caption(sanitized, self.vocab)], np.int64)
            rng_seed = secrets.randbits(32) if seed is None else seed
            noise = np.random.default_rng(rng_seed).standard_normal(
                (1, 4, SPRITE_SIZE, SPRITE_SIZE),
                dtype=np.float32,
            )
            latent = self._sample(session, ids, noise)
            rgba = self._snap_to_rgba(latent, palette, pal_norm)

            img = Image.fromarray(rgba, "RGBA")
            if self.scale > 1:
                target_dim = SPRITE_SIZE * self.scale
                img = img.resize((target_dim, target_dim), Image.Resampling.NEAREST)

            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
        finally:
            with self._state_lock:
                self._active_jobs -= 1
                self._generation_id += 1
                token = self._generation_id
                self._schedule_idle_unload_locked(token)

    async def generate_png_bytes(self, caption: str, seed: int | None = None) -> bytes:
        """Generate a pixel-art PNG sprite asynchronously without parallel inference.

        Args:
            caption: English prompt describing the sprite to render.
            seed: Optional deterministic RNG seed for reproducible images.

        Returns:
            Encoded PNG image bytes.

        Raises:
            PixelArtBusyError: If ``max_queue`` requests are already queued or running.
            TimeoutError: If queue wait plus inference exceeds ``inference_timeout_seconds``.
        """
        if self._waiting_jobs >= self.max_queue:
            raise PixelArtBusyError("Pixel-art generator queue is full.")

        self._waiting_jobs += 1
        try:
            async with self._get_async_lock():
                loop = asyncio.get_running_loop()
                return await asyncio.wait_for(
                    loop.run_in_executor(self._executor, self._render_sync, caption, seed),
                    timeout=self.inference_timeout_seconds,
                )
        finally:
            self._waiting_jobs -= 1
