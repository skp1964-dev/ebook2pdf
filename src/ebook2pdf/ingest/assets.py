"""Copy and rewrite images so WeasyPrint can resolve every asset locally."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "asset"
    return stem


def stage_bytes(data: bytes, filename: str, assets_dir: Path, used: set[str]) -> str:
    """Write bytes under a unique name and return the relative asset path."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(filename).stem or "asset"
    suffix = Path(filename).suffix or ".bin"
    name = _safe_name(f"{stem}{suffix}")
    n = 1
    while name in used:
        name = _safe_name(f"{stem}_{n}{suffix}")
        n += 1
    used.add(name)
    (assets_dir / name).write_bytes(data)
    return f"assets/{name}"


def rewrite_images(
    soup: BeautifulSoup,
    base_dir: Path,
    assets_dir: Path,
    *,
    page_url: str | None = None,
    client: httpx.Client | None = None,
    used: set[str] | None = None,
) -> None:
    """Copy every local/remote image into ``assets_dir`` and rewrite ``src``."""
    used = used if used is not None else set()
    for img in soup.find_all("img"):
        src = (img.get("src") or "").strip()
        if not src or src.startswith(("data:", "mailto:", "#")):
            img.decompose()
            continue
        target: Path | None = None
        is_http_page = page_url is not None and urlparse(page_url).scheme in {"http", "https"}
        if src.startswith(("http://", "https://")) or is_http_page:
            if page_url and client is not None:
                url = urljoin(page_url, src)
                try:
                    response = client.get(url, follow_redirects=True, timeout=20)
                    response.raise_for_status()
                    img["src"] = stage_bytes(
                        response.content,
                        Path(unquote(urlparse(url).path)).name or "image",
                        assets_dir,
                        used,
                    )
                    img.attrs.pop("srcset", None)
                    img.attrs.pop("width", None)
                    img.attrs.pop("height", None)
                    continue
                except Exception:
                    img.decompose()
                    continue
            img.decompose()
            continue
        # Local path: strip query/fragment and resolve against the source dir.
        local = unquote(urlparse(src).path)
        candidate = (base_dir / local).resolve()
        if not candidate.exists():
            # Some EPUB links are root-relative.
            candidate = (base_dir / local.lstrip("/")).resolve()
        if candidate.exists() and candidate.is_file():
            target = candidate
        if target is None:
            img.decompose()
            continue
        img["src"] = stage_bytes(target.read_bytes(), target.name, assets_dir, used)
        img.attrs.pop("srcset", None)
        img.attrs.pop("width", None)
        img.attrs.pop("height", None)

    # SVG <image xlink:href="..."> is used by PDF-derived EPUB covers.
    for image in soup.find_all("image"):
        href = image.get("xlink:href") or image.get("href") or ""
        if not href or href.startswith("data:"):
            continue
        local = unquote(urlparse(href).path)
        candidate = (base_dir / local).resolve()
        if candidate.exists() and candidate.is_file():
            image["xlink:href"] = stage_bytes(
                candidate.read_bytes(), candidate.name, assets_dir, used
            )
            image["href"] = image["xlink:href"]
