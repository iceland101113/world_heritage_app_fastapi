"""<script>/<link> tags for the Vite entrypoints (replaces vite_rails' tag helpers).

Production: read `<public_dir>/vite/.vite/manifest.json` written by `yarn build`.
Development: point at the Vite dev server (`VITE_DEV_SERVER_URL`), which
compiles on the fly and provides hot reload through `@vite/client`.
"""

import json
from functools import cached_property
from html import escape
from pathlib import Path
from typing import Any

from markupsafe import Markup

BASE = "/vite/"
ENTRYPOINTS_DIR = "app/frontend/entrypoints"


class ManifestNotFound(RuntimeError):
    pass


class ViteAssets:
    def __init__(self, public_dir: Path, dev_server_url: str | None = None) -> None:
        self.manifest_path = public_dir / "vite" / ".vite" / "manifest.json"
        self.dev_server_url = dev_server_url.rstrip("/") if dev_server_url else None

    @property
    def dev(self) -> bool:
        return self.dev_server_url is not None

    @cached_property
    def manifest(self) -> dict[str, Any]:
        try:
            return json.loads(self.manifest_path.read_text())
        except FileNotFoundError:
            raise ManifestNotFound(
                f"{self.manifest_path} not found: run `yarn build`, or set VITE_DEV_SERVER_URL and run `yarn dev`"
            ) from None

    def client_tag(self) -> Markup:
        """HMR client; only rendered in development."""
        if not self.dev:
            return Markup("")
        return _script(f"{self.dev_server_url}{BASE}@vite/client")

    def entry_tags(self, name: str) -> Markup:
        """CSS links, module preloads and the module script for one entrypoint."""
        src = f"{ENTRYPOINTS_DIR}/{name}.js"
        if self.dev:
            # CSS imported by the entry is injected by the dev server.
            return _script(f"{self.dev_server_url}{BASE}{src}")

        chunk = self.manifest.get(src)
        if chunk is None:
            raise ManifestNotFound(f"{src} is not in {self.manifest_path}; rebuild with `yarn build`")
        css: list[str] = []
        preloads: list[str] = []
        self._collect(chunk, css, preloads, seen=set())

        tags = [_stylesheet(BASE + f) for f in css]
        tags.append(_script(BASE + chunk["file"]))
        tags += [Markup('<link rel="modulepreload" href="{}">').format(BASE + f) for f in preloads]
        return Markup("\n".join(tags))

    def _collect(self, chunk: dict[str, Any], css: list[str], preloads: list[str], seen: set[str]) -> None:
        for f in chunk.get("css", []):
            if f not in css:
                css.append(f)
        for key in chunk.get("imports", []):
            if key in seen:
                continue
            seen.add(key)
            imported = self.manifest[key]
            preloads.append(imported["file"])
            self._collect(imported, css, preloads, seen)


def _script(src: str) -> Markup:
    return Markup(f'<script type="module" crossorigin src="{escape(src)}"></script>')


def _stylesheet(href: str) -> Markup:
    return Markup(f'<link rel="stylesheet" href="{escape(href)}">')
