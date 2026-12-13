# SPDX-License-Identifier: AGPL-3.0-only
"""Runs under WSL's upstream Python environment. No changes to the upstream checkout."""

import asyncio
import fcntl
import json
import logging
import signal
import sys
import time
import uuid
from pathlib import Path


def load(fast):
    from dexter_model.policy import GuiVLAPolicy
    from dexter_server import server
    from dexter_server.runner import MODEL_REPO, require_model_dir, ModelDirError
    from huggingface_hub.errors import LocalEntryNotFoundError
    from huggingface_hub import snapshot_download

    try:
        path = require_model_dir(Path(snapshot_download(MODEL_REPO, local_files_only=True)))
    except (ModelDirError, LocalEntryNotFoundError, OSError):
        path = server.download_model_dir()
    if fast:
        # The context suppresses global initializers. Limit it to single-threaded startup.
        original = vars(GuiVLAPolicy)["from_pretrained"]
        normal = GuiVLAPolicy.from_pretrained
        try:
            from transformers.initialization import no_init_weights

            def strict(*args, **kwargs):
                with no_init_weights():
                    return normal(*args, **dict(kwargs, strict=True))

            GuiVLAPolicy.from_pretrained = staticmethod(strict)
            return server.load_runner(path, "cuda:0")
        except (ImportError, RuntimeError, TypeError, AttributeError):
            logging.getLogger(__name__).exception(
                "Strict fast load failed, using upstream initialization"
            )
        finally:
            GuiVLAPolicy.from_pretrained = original
    return server.load_runner(path, "cuda:0")


async def run(root, port, idle, fast):
    start = time.monotonic()
    logging.getLogger("websockets").setLevel(logging.CRITICAL)
    token = uuid.uuid4().hex
    state = root / "state.json"
    stop = root / ("stop-" + token)
    touch = root / "touch"
    status = dict(token=token, phase="loading", port=port)

    def publish(**updates):
        status.update(updates, timestamp=time.time())
        tmp = state.with_suffix(".tmp")
        tmp.write_text(json.dumps(status))
        for _ in range(5):
            try:
                tmp.replace(state)
                return
            except PermissionError:
                time.sleep(0.01)

    publish()
    try:
        runner = load(fast)
        import torch
        from dexter_server.server import SessionServer, read_key

        server = SessionServer(runner, read_key())
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, server.stop)
        last = time.monotonic()
        touched = None

        async def watch():
            nonlocal last, touched
            while True:
                busy = bool(server.clients)
                try:
                    current = touch.stat().st_mtime_ns
                except FileNotFoundError:
                    current = None
                if busy or current != touched:
                    last = time.monotonic()
                    touched = current
                left = idle - (time.monotonic() - last) if idle > 0 else None
                if not busy and (stop.exists() or (left is not None and left <= 0)):
                    server.stop()
                    return
                publish(
                    phase="busy" if busy else "ready",
                    idle_left=left,
                    vram_mib=round(torch.cuda.memory_reserved() / 2**20),
                )
                await asyncio.sleep(0.5 if busy else 1)

        watcher = None

        def ready():
            nonlocal watcher
            status["load_s"] = round(time.monotonic() - start, 2)
            watcher = asyncio.create_task(watch())
            watcher.add_done_callback(lambda task: server.stop() if not task.cancelled() else None)

        try:
            await server.run("127.0.0.1", port, ready)
        finally:
            if watcher:
                if watcher.done():
                    watcher.result()
                else:
                    watcher.cancel()
    finally:
        publish(phase="stopped", idle_left=None, vram_mib=0)
        stop.unlink(missing_ok=True)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        asyncio.run(run(root, int(sys.argv[2]), float(sys.argv[3]), sys.argv[4] == "1"))
