"""EPUB ingestion: normal EPUBs and PDF-derived EPUBs."""

from __future__ import annotations

import os
import posixpath
import warnings
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import ebooklib
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from ebooklib import epub

from ..model import Book, Chapter
from .html import (
    ROLE_SKIP,
    chapters_from_soup,
    document_role,
    is_spurious_front_title,
    is_toc_worthy,
)
from .repair import Repairer
from .text import norm_space

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


def _soup(raw: str) -> BeautifulSoup:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return BeautifulSoup(raw, "lxml")


def _meta(book: epub.EpubBook, namespace: str, name: str) -> str:
    values = book.get_metadata(namespace, name)
    if not values:
        return ""
    value = values[0][0]
    return norm_space(str(value)) if value else ""


def _opf_path(archive: zipfile.ZipFile) -> str | None:
    container = "META-INF/container.xml"
    if container in archive.namelist():
        try:
            root = ET.fromstring(archive.read(container))
            for node in root.iter():
                if node.tag.rsplit("}", 1)[-1] == "rootfile":
                    path = node.get("full-path")
                    if path:
                        return path
        except ET.ParseError:
            pass
    return next((name for name in archive.namelist() if name.lower().endswith(".opf")), None)


def _sanitize_epub(path: Path, workdir: Path) -> Path | None:
    """Copy an EPUB without manifest entries whose files are missing.

    Some retail EPUBs list optional JavaScript/CSS that is absent from the
    archive.  EbookLib reads every manifest entry eagerly and raises KeyError;
    removing the dangling entries lets the readable documents through.
    """
    try:
        with zipfile.ZipFile(path) as source:
            names = set(source.namelist())
            opf_name = _opf_path(source)
            if not opf_name:
                return None
            root = ET.fromstring(source.read(opf_name))
            parents = {child: parent for parent in root.iter() for child in parent}
            opf_dir = posixpath.dirname(opf_name)
            missing_ids: set[str] = set()
            changed = False
            for item in list(root.iter()):
                if item.tag.rsplit("}", 1)[-1] != "item":
                    continue
                href = item.get("href") or ""
                if not href or href.startswith(("http://", "https://", "data:")):
                    continue
                target = posixpath.normpath(posixpath.join(opf_dir, href))
                if target in names:
                    continue
                item_id = item.get("id")
                if item_id:
                    missing_ids.add(item_id)
                parent = parents.get(item)
                if parent is not None:
                    parent.remove(item)
                changed = True
            if not changed:
                return None
            for itemref in list(root.iter()):
                if itemref.tag.rsplit("}", 1)[-1] != "itemref":
                    continue
                if itemref.get("idref") in missing_ids:
                    parent = parents.get(itemref)
                    if parent is not None:
                        parent.remove(itemref)
            namespace = root.tag[1:].split("}", 1)[0] if root.tag.startswith("{") else ""
            if namespace:
                ET.register_namespace("", namespace)
            opf_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    except (OSError, ET.ParseError, zipfile.BadZipFile):
        return None

    workdir.mkdir(parents=True, exist_ok=True)
    target = workdir / f"{path.stem}.sanitized.epub"
    try:
        with (
            zipfile.ZipFile(path) as source,
            zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as output,
        ):
            for info in source.infolist():
                if info.filename == opf_name:
                    output.writestr(info, opf_bytes)
                else:
                    output.writestr(info, source.read(info.filename))
    except (OSError, zipfile.BadZipFile):
        return None
    return target


def _metadata(book: epub.EpubBook) -> dict[str, str]:
    """Flatten EPUB metadata into readable key/value strings."""
    result: dict[str, str] = {}
    for namespace, entries in book.metadata.items():
        for name, values in entries.items():
            for value, attrs in values:
                text = norm_space(str(value)) if value else ""
                if not text:
                    continue
                key = f"{namespace}:{name}"
                if name == "meta" and attrs.get("property"):
                    key = f"meta:{attrs['property']}"
                result.setdefault(key, text)
    return result


def _spine_docs(book: epub.EpubBook):
    items = {item.get_id(): item for item in book.get_items()}
    docs = []
    for entry in book.spine:
        idref = entry[0] if isinstance(entry, (tuple, list)) else entry
        item = items.get(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        name = os.path.basename(item.get_name()) or item.get_id()
        if name.lower().startswith(("nav", "toc", "cover", "titlepage")):
            continue
        docs.append((name, item))
    return docs


def pdf_derived_report(docs: list[tuple[str, BeautifulSoup]]) -> dict[str, int | bool]:
    pre = codeish = bullets = multi_h1 = h2 = 0
    for _, soup in docs:
        pre += len(soup.find_all("pre"))
        multi_h1 += sum(1 for _ in soup.find_all("h1")) > 1
        h2 += len(soup.find_all("h2"))
        for p in soup.find_all("p"):
            classes = p.get("class", [])
            text = p.get_text(" ", strip=True)
            # PDF extractors use a literal black circle; a normal publisher
            # bullet (U+2022) is not evidence of a damaged source.
            if text.startswith("\u25cf"):
                bullets += 1
            if any(
                c.startswith(("class_s9", "class_sAB", "class_sM1", "class_sAR")) for c in classes
            ):
                codeish += 1
    # A single document with multiple h1 elements, or a handful of bullets, is
    # normal publishing markup.  PDF-derived EPUBs have a much stronger
    # signature: no real <pre> code, plus many PDF-style code paragraphs,
    # hundreds of literal bullet paragraphs, or multiple multi-h1 documents.
    code_signature = pre == 0 and codeish >= 5
    bullet_signature = pre == 0 and bullets >= 50
    # Flat PDF-derived documents can have several h1 headings and no h2, but
    # a normal book with a real h2 hierarchy is not treated as damaged.
    heading_signature = pre == 0 and h2 == 0 and multi_h1 >= 2
    return {
        "documents": len(docs),
        "pre": pre,
        "codeish_paragraphs": codeish,
        "bullet_paragraphs": bullets,
        "docs_with_multiple_h1": multi_h1,
        "pdf_derived": bool(code_signature or bullet_signature or heading_signature),
    }


def _stage_images(book: epub.EpubBook, assets_dir: Path) -> dict[str, str]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    used: set[str] = set()
    image_types = {ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER}
    for item in book.get_items():
        if item.get_type() not in image_types:
            continue
        base = os.path.basename(item.get_name())
        name = base
        n = 1
        while name in used:
            stem, suffix = os.path.splitext(base)
            name = f"{stem}_{n}{suffix}"
            n += 1
        used.add(name)
        (assets_dir / name).write_bytes(item.get_content())
        rel = f"assets/{name}"
        mapping[item.get_name()] = rel
        mapping[base] = rel
        mapping[item.get_id()] = rel
    return mapping


def _rewrite_images(soup: BeautifulSoup, mapping: dict[str, str]) -> None:
    for img in soup.find_all("img"):
        src = (img.get("src") or "").split("#", 1)[0].split("?", 1)[0]
        key = os.path.basename(src) or src
        if key in mapping:
            img["src"] = mapping[key]
        elif src in mapping:
            img["src"] = mapping[src]
        else:
            img.decompose()
    for image in soup.find_all("image"):
        href = image.get("xlink:href") or image.get("href") or ""
        key = os.path.basename(href) or href
        if key in mapping:
            image["xlink:href"] = mapping[key]
            image["href"] = mapping[key]


def _cover(book: epub.EpubBook, assets_dir: Path) -> Path | None:
    cover_id = ""
    meta = book.get_metadata("OPF", "cover")
    if meta:
        cover_id = str(meta[0][0])
    candidates = []
    if cover_id:
        item = book.get_item_with_id(cover_id)
        if item is not None:
            candidates.append(item)
    candidates.extend(
        item
        for item in book.get_items()
        if item.get_type() in {ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER}
        and "cover" in item.get_name().lower()
    )
    for item in candidates:
        if item.get_type() not in {ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER}:
            continue
        suffix = Path(item.get_name()).suffix or ".jpg"
        target = assets_dir / f"cover{suffix}"
        target.write_bytes(item.get_content())
        return target

    # A cover page often references the cover image instead of using OPF cover
    # metadata.  Find that reference, then fall back to the first image.
    for doc in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        name = doc.get_name().lower()
        if "cover" not in name:
            continue
        soup = _soup(doc.get_content().decode("utf-8", "replace"))
        ref = ""
        img = soup.find("img")
        if img:
            ref = img.get("src", "")
        if not ref:
            image = soup.find("image")
            if image:
                ref = image.get("xlink:href") or image.get("href") or ""
        if ref:
            base = os.path.basename(ref)
            for item in book.get_items():
                if item.get_type() not in {ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER}:
                    continue
                if os.path.basename(item.get_name()) == base:
                    suffix = Path(item.get_name()).suffix or ".jpg"
                    target = assets_dir / f"cover{suffix}"
                    target.write_bytes(item.get_content())
                    return target
    first = next(
        (
            item
            for item in book.get_items()
            if item.get_type() in {ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER}
        ),
        None,
    )
    if first is not None:
        suffix = Path(first.get_name()).suffix or ".jpg"
        target = assets_dir / f"cover{suffix}"
        target.write_bytes(first.get_content())
        return target
    return None


def read_epub(
    path: Path,
    workdir: Path,
    *,
    title: str = "",
    author: str = "",
    cover: Path | None = None,
    force_repair: bool | None = None,
) -> Book:
    """Read a normal or PDF-derived EPUB."""
    workdir.mkdir(parents=True, exist_ok=True)
    assets_dir = workdir / "assets"
    recovery_warning = ""
    try:
        epub_book = epub.read_epub(str(path))
    except KeyError as exc:
        sanitized = _sanitize_epub(path, workdir)
        if sanitized is None:
            raise
        epub_book = epub.read_epub(str(sanitized))
        recovery_warning = f"EPUB manifest referenced missing files; read a sanitized copy ({exc})."
    book_title = title or _meta(epub_book, "DC", "title") or path.stem
    subtitle = ""
    if not title and ": " in book_title and len(book_title) > 70:
        book_title, subtitle = book_title.split(": ", 1)
    book_author = author or _meta(epub_book, "DC", "creator")
    if not author and "," in book_author and " " not in book_author.split(",", 1)[1].strip():
        last, first = [part.strip() for part in book_author.split(",", 1)]
        book_author = f"{first} {last}"
    mapping = _stage_images(epub_book, assets_dir)

    docs = []
    for name, item in _spine_docs(epub_book):
        raw = item.get_content().decode("utf-8", "replace")
        soup = _soup(raw)
        _rewrite_images(soup, mapping)
        docs.append((name, soup))

    report = pdf_derived_report(docs)
    use_repair = report["pdf_derived"] if force_repair is None else force_repair
    metadata = _metadata(epub_book)
    stylesheets = [
        item.get_name()
        for item in epub_book.get_items()
        if item.get_type() == ebooklib.ITEM_STYLE or item.get_name().lower().endswith(".css")
    ]
    metadata["format:stylesheets"] = " ".join(stylesheets)
    book = Book(
        title=book_title,
        author=book_author,
        subtitle=subtitle,
        language=_meta(epub_book, "DC", "language") or "en",
        publisher=_meta(epub_book, "DC", "publisher"),
        metadata=metadata,
        source_format="epub",
        source_path=path,
        workdir=workdir,
    )
    if recovery_warning:
        book.add_warning(recovery_warning)
    if cover and cover.exists():
        book.cover_path = cover
    else:
        book.cover_path = _cover(epub_book, assets_dir)
    if use_repair:
        book.add_warning(
            "PDF-derived EPUB detected; reconstructing code blocks, bullets and chapters."
        )
        roles = {name: document_role(soup, name, infer_from_name=True) for name, soup in docs}
        repairer = Repairer()
        repaired = repairer.parse(docs)
        for chapter in repaired:
            role = roles.get(chapter.source, "")
            if role in ROLE_SKIP or is_spurious_front_title(chapter.title):
                continue
            chapter.include_in_toc = is_toc_worthy(chapter.title, chapter.label, role)
            book.chapters.append(chapter)
        book.warnings.extend(repairer.warnings)
        book.source_format = "pdf-epub"
    else:
        for index, (name, soup) in enumerate(docs, start=1):
            fallback = f"Section {index}"
            title_tag = soup.find("title")
            if title_tag and title_tag.get_text(strip=True):
                fallback = title_tag.get_text(" ", strip=True)
            generated_chapter = soup.find(attrs={"data-ebook2pdf-chapter": "true"})
            if generated_chapter is not None:
                heading = generated_chapter.find("h1", recursive=False)
                chapter_title = (
                    norm_space(heading.get_text(" ", strip=True)) if heading else fallback
                )
                if heading is not None:
                    heading.decompose()
                chapter_html = generated_chapter.decode_contents().strip()
                if chapter_title and chapter_html:
                    book.chapters.append(
                        Chapter(
                            title=chapter_title,
                            label=norm_space(
                                str(generated_chapter.get("data-ebook2pdf-label") or "")
                            ),
                            html=chapter_html,
                            source=name,
                            include_in_toc=True,
                        )
                    )
                continue
            chapters = chapters_from_soup(
                soup,
                fallback,
                name,
                role=document_role(soup, name, infer_from_name=True),
                allow_untitled=True,
                use_fallback_title=False,
            )
            book.chapters.extend(chapters)
        if not docs:
            book.add_warning("EPUB spine contained no readable documents.")

    # Pull a short copyright page out of the first docs if present.
    for _, soup in docs[:3]:
        text = soup.get_text("\n", strip=True)
        if "copyright" in text.lower() and len(text) < 3000:
            book.copyright_text = text
            break

    if not book.chapters:
        raise ValueError(f"no chapters extracted from {path}")
    if not book.cover_path:
        book.add_warning("No cover image found; the title page is used as the first page.")
    return book
