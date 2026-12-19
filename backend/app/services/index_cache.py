"""In-process cache for GET /api/v1/world_heritages.

One entry per locale holds the serialised JSON and its gzip version. Every
request first reads the table's data version (`count(*)`, `max(updated_at)`);
the entry is rebuilt only when that changes, so a CSV import is picked up
without restarting the server. The cache lives in this process's memory.
"""

import asyncio
import gzip
import hashlib
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.rails_compat import dumps
from app.services.heritages import DataVersion, data_version, list_for_map


@dataclass(frozen=True)
class CachedIndex:
    version: DataVersion
    etag: str
    body: bytes
    gzipped: bytes


def make_etag(version: DataVersion, locale: str) -> str:
    digest = hashlib.sha1(f"{locale}:{version.token}".encode()).hexdigest()[:20]
    return f'"{digest}"'


class IndexCache:
    def __init__(self) -> None:
        self._entries: dict[str, CachedIndex] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.enabled = get_settings().index_cache_enabled

    def clear(self) -> None:
        self._entries.clear()

    async def get(self, session: AsyncSession, locale: str) -> tuple[DataVersion, CachedIndex | None]:
        """Current data version and the entry for it (None if it must be built)."""
        version = await data_version(session)
        entry = self._entries.get(locale)
        if self.enabled and entry is not None and entry.version == version:
            return version, entry
        return version, None

    async def build(self, session: AsyncSession, locale: str, version: DataVersion) -> CachedIndex:
        lock = self._locks.setdefault(locale, asyncio.Lock())
        async with lock:
            entry = self._entries.get(locale)
            if self.enabled and entry is not None and entry.version == version:
                return entry  # another request built it while we waited
            body = dumps(await list_for_map(session, locale))
            entry = CachedIndex(
                version=version,
                etag=make_etag(version, locale),
                body=body,
                gzipped=gzip.compress(body, compresslevel=6),
            )
            if self.enabled:
                self._entries[locale] = entry
            return entry


index_cache = IndexCache()
