# omniscribe-studio/services/ingestion-scraper/src/ingestion_scraper/site_adapters.py
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag


@dataclass(frozen=True)
class SiteSelectorConfig:
    domain_key: str
    title_selectors: tuple[str, ...]
    content_selectors: tuple[str, ...]
    toc_link_selectors: tuple[str, ...]
    noise_selectors: tuple[str, ...]
    encoding_hint: str = "utf-8"
    requires_flaresolverr: bool = False


SITE_ADAPTER_REGISTRY: dict[str, SiteSelectorConfig] = {
    "twkan": SiteSelectorConfig(
        domain_key="twkan",
        title_selectors=("div.txtnav h1", "h1.txtnav", "h1"),
        content_selectors=("div#txtcontent", "div.txtnav"),
        toc_link_selectors=("div#catalog ul li a", "div.catalog a", "ul.listmain a", "a[href*='/txt/']"),
        noise_selectors=("script", "style", "div.txtinfo", "div.bottom-ad", "div.txtad", "a"),
        encoding_hint="utf-8",
        requires_flaresolverr=True,
    ),
    "69shuba": SiteSelectorConfig(
        domain_key="69shuba",
        title_selectors=("div.txtnav h1", "h1.hide720", "h1"),
        content_selectors=("div.txtnav", "div#txtnav"),
        toc_link_selectors=("div#catalog ul li a", "div.catalog a", "a[href*='/txt/']"),
        noise_selectors=("script", "style", "div.txtinfo", "div.yueduad", "span.txtcenter"),
        encoding_hint="gbk",
        requires_flaresolverr=True,
    ),
    "wtr": SiteSelectorConfig(
        domain_key="wtr",
        title_selectors=("h1.chapter-title", "h3.chapter-title", "h1"),
        content_selectors=("div.chapter-body", "div#chapter-content", "article.chapter-content"),
        toc_link_selectors=("a.chapter-item", "div.chapter-list a", "a[href*='/chapter-']"),
        noise_selectors=("script", "style", "div.ads-holder", "button", "nav"),
        encoding_hint="utf-8",
        requires_flaresolverr=False,
    ),
    "opennovel": SiteSelectorConfig(
        domain_key="opennovel",
        title_selectors=("h1.chapter-title", "header h1", "h1"),
        content_selectors=("div.chapter-content", "div#chapter-container", "article"),
        toc_link_selectors=("ul.chapter-list a", "div.chapters a", "a[href*='chapter']"),
        noise_selectors=("script", "style", "ins", ".ad-slot", "footer"),
        encoding_hint="utf-8",
        requires_flaresolverr=False,
    ),
    "gutenberg": SiteSelectorConfig(
        domain_key="gutenberg",
        title_selectors=("h1", "h2", "title"),
        content_selectors=("body", "div.chapter"),
        toc_link_selectors=("a[href*='.htm']",),
        noise_selectors=("script", "style", "pre", "#pg-header", "#pg-footer"),
        encoding_hint="utf-8",
        requires_flaresolverr=False,
    ),
}

WATERMARK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"69书吧|www\.69shuba\.\w+|twkan\.com|台湾小说网|台灣小說網", re.I),
    re.compile(r"本章未完[，,]请点击下一页继续阅读.*|本章未完[，,]請點擊下一頁繼續閱讀.*", re.I),
    re.compile(r"最新章节.*|記住本站域名.*|记住本站域名.*", re.I),
    re.compile(r"\*\*\*+\s*START OF THE PROJECT GUTENBERG EBOOK.*?\*\*\*+", re.I),
    re.compile(r"\*\*\*+\s*END OF THE PROJECT GUTENBERG EBOOK.*?\*\*\*+", re.I),
)

ANTI_BOT_MARKERS: tuple[str, ...] = (
    "just a moment...",
    "cf-browser-verification",
    "cf-turnstile",
    "challenges.cloudflare.com",
    "attention required! | cloudflare",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
    "verify you are human",
    "ddos-guard",
    "g-recaptcha",
    "hcaptcha.com",
)

CHAPTER_LINK_HINT_RE = re.compile(
    r"(?:第\s*[0-9零一二三四五六七八九十百千]+\s*[章回节卷]|chapter\s*\d+|ch\.?\s*\d+)",
    re.IGNORECASE,
)

CHAPTER_URL_HINT_RE = re.compile(
    r"(?:/txt/\d+/\d+|/chapter[-_/]?\d+|/\d{4,}\.html?$|/book/\d+/\d+)",
    re.IGNORECASE,
)

NOISE_CONTAINER_SELECTORS = (
    "script", "style", "noscript", "svg", "nav", "footer", "aside", "form",
    "ins", ".ads", ".ad-slot", ".bottom-ad", ".txtinfo", ".yueduad", ".comment", "#comments",
)


def decode_html_bytes(raw_bytes: bytes, content_type: str = "", encoding_hint: str = "utf-8") -> str:
    """Decodes raw HTTP bytes reliably across UTF-8, GB18030/GBK, and Big5 novel pages."""
    candidates: list[str] = []
    m = re.search(r"charset=([a-zA-Z0-9._-]+)", content_type or "", re.I)
    if m:
        candidates.append(m.group(1))
    # Peek at HTML meta charset declaration
    head_ascii = raw_bytes[:2048].decode("latin-1", errors="ignore")
    meta_m = re.search(r'charset=["\']?\s*([a-zA-Z0-9._-]+)', head_ascii, re.I)
    if meta_m:
        candidates.append(meta_m.group(1))
    candidates.extend([encoding_hint, "utf-8", "gb18030", "gbk", "big5"])

    seen: set[str] = set()
    for enc in candidates:
        norm = enc.lower().strip()
        if not norm or norm in seen:
            continue
        seen.add(norm)
        try:
            decoded = raw_bytes.decode(norm)
            # Reject obviously broken replacement-heavy decodes unless it's the last option
            if decoded.count("\ufffd") <= max(2, len(decoded) // 200):
                return decoded
        except (LookupError, UnicodeDecodeError):
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def detect_anti_bot_gate(status_code: int, html: str, headers: dict[str, str] | None = None) -> str | None:
    """Detects Cloudflare/CAPTCHA/anti-bot walls honestly so the crawler fails cleanly."""
    lowered = (html or "").lower()
    hdrs = {k.lower(): v.lower() for k, v in (headers or {}).items()}
    if hdrs.get("cf-mitigated") == "challenge":
        return "Cloudflare mitigated challenge (cf-mitigated header)."
    if status_code in {403, 429, 503}:
        for marker in ANTI_BOT_MARKERS:
            if marker in lowered:
                return f"HTTP {status_code} anti-bot challenge detected ({marker})."
        if status_code == 403:
            return "HTTP 403 Forbidden (site blocked automated access)."
        if status_code == 429:
            return "HTTP 429 Rate Limited."
    for marker in ANTI_BOT_MARKERS:
        if marker in lowered and len(html) < 40_000:
            return f"Anti-bot/CAPTCHA gate detected ({marker})."
    return None


class DomainSpecificExtractor:
    """
    Hybrid extractor combining optional site-specific CSS hints with universal
    structure heuristics so dynamic crawling works on previously unseen sites.
    """

    @classmethod
    def resolve_adapter(cls, url: str) -> SiteSelectorConfig | None:
        hostname = urlparse(url).netloc.lower()
        for key, config in SITE_ADAPTER_REGISTRY.items():
            if key in hostname:
                return config
        return None

    @classmethod
    def extract_profile_metadata(
        cls, url: str, html: str, custom_selectors: dict[str, str] | None = None
    ) -> dict[str, object]:
        soup = BeautifulSoup(html, "html.parser")
        title = ""
        title_sels = []
        if custom_selectors and custom_selectors.get("title"):
            title_sels.append(custom_selectors["title"])
        title_sels.extend(["h1", "meta[property='og:title']", ".booknav2 h1", ".book-title", "title"])
        for sel in title_sels:
            node = soup.select_one(sel)
            if not node:
                continue
            val = node.get("content") if node.name == "meta" else node.get_text(" ", strip=True)
            if val and str(val).strip():
                title = str(val).strip()
                break

        synopsis = ""
        for sel in ("meta[property='og:description']", "meta[name='description']", ".navtxt", ".synopsis", ".intro", "#intro"):
            node = soup.select_one(sel)
            if node:
                val = node.get("content") if node.name == "meta" else node.get_text(" ", strip=True)
                if val and len(str(val).strip()) > 15:
                    synopsis = str(val).strip()[:1200]
                    break

        toc_url = cls.find_toc_link(url, soup)
        return {
            "title": title or urlparse(url).path.strip("/") or url,
            "synopsis": synopsis,
            "toc_url": toc_url,
            "domain": urlparse(url).netloc.lower(),
        }

    @classmethod
    def find_toc_link(cls, base_url: str, soup: BeautifulSoup) -> str | None:
        """Finds a dedicated table-of-contents / full chapter list link on a profile page."""
        toc_keywords = ("目录", "目錄", "章节", "章節", "完整目录", "table of contents", "all chapters", "catalog")
        for a in soup.find_all("a", href=True):
            label = a.get_text(" ", strip=True).lower()
            href = str(a["href"]).strip()
            if not href or href.startswith(("#", "javascript:")):
                continue
            full = urljoin(base_url, href)
            is_toc_candidate = any(kw in label for kw in toc_keywords) or (
                bool(re.search(r"/book/\d+/?$", full)) and full != base_url
            )
            if is_toc_candidate and urlparse(full).netloc == urlparse(base_url).netloc:
                return full
        return None

    @classmethod
    def discover_chapter_links(
        cls,
        page_url: str,
        html: str,
        custom_link_selector: str | None = None,
        max_links: int = 5000,
    ) -> list[dict[str, str]]:
        soup = BeautifulSoup(html, "html.parser")
        adapter = cls.resolve_adapter(page_url)
        selectors: list[str] = []
        if custom_link_selector:
            selectors.append(custom_link_selector)
        if adapter:
            selectors.extend(adapter.toc_link_selectors)

        base_host = urlparse(page_url).netloc.lower()
        seen_urls: set[str] = set()
        candidates: list[dict[str, str]] = []

        def _collect(nodes: list[Tag], strict_check: bool) -> None:
            for a in nodes:
                href = a.get("href")
                if not href:
                    continue
                href_s = str(href).strip()
                if not href_s or href_s.startswith(("#", "javascript:", "mailto:")):
                    continue
                full_url = urljoin(page_url, href_s).split("#")[0]
                if urlparse(full_url).netloc.lower() != base_host:
                    continue
                if full_url in seen_urls or full_url == page_url:
                    continue
                title = a.get_text(" ", strip=True)
                if not title or len(title) > 160:
                    continue
                if strict_check and not (CHAPTER_LINK_HINT_RE.search(title) or CHAPTER_URL_HINT_RE.search(full_url)):
                    continue
                seen_urls.add(full_url)
                candidates.append({"url": full_url, "title": title})
                if len(candidates) >= max_links:
                    return

        for sel in selectors:
            nodes = soup.select(sel)
            if nodes:
                _collect(nodes, strict_check=False)
                if len(candidates) >= 3:
                    return candidates

        # Universal heuristic discovery for unknown sites
        _collect(list(soup.find_all("a", href=True)), strict_check=True)
        return candidates

    @classmethod
    def extract_title_and_paragraphs(
        cls,
        url: str,
        html: str,
        custom_selectors: dict[str, str] | None = None,
    ) -> tuple[str, list[str]]:
        adapter = cls.resolve_adapter(url)
        soup = BeautifulSoup(html, "html.parser")

        # 1. Extract Chapter Title FIRST
        title = url
        title_selectors: list[str] = []
        if custom_selectors and custom_selectors.get("title"):
            title_selectors.append(custom_selectors["title"])
        title_selectors.extend(adapter.title_selectors if adapter else ("h1", "h2", "title"))
        for sel in title_selectors:
            node = soup.select_one(sel)
            if node and node.get_text(strip=True):
                title = node.get_text(" ", strip=True)
                break

        # 2. Remove noise elements
        noise_list = list(adapter.noise_selectors if adapter else NOISE_CONTAINER_SELECTORS)
        for selector in noise_list:
            for junk in soup.select(selector):
                junk.decompose()

        # 3. Extract Chapter Container (custom -> adapter -> densest text block heuristic)
        container: Tag | BeautifulSoup | None = None
        content_selectors: list[str] = []
        if custom_selectors and custom_selectors.get("content"):
            content_selectors.append(custom_selectors["content"])
        if adapter:
            content_selectors.extend(adapter.content_selectors)
        content_selectors.extend(["article", "main", "div#content", "div.content", "div.chapter-content"])

        for sel in content_selectors:
            found = soup.select_one(sel)
            if found and len(found.get_text(strip=True)) > 40:
                container = found
                break

        if container is None:
            container = cls._find_densest_text_container(soup) or soup

        # 4. Handle both <p>-based and <br>-based raw novel pages
        p_tags = container.find_all("p")
        if len(p_tags) >= 3:
            raw_lines = [p.get_text(" ", strip=True) for p in p_tags]
        else:
            for br in container.find_all("br"):
                br.replace_with("\n")
            raw_lines = container.get_text().splitlines()

        cleaned_paragraphs: list[str] = []
        for line in raw_lines:
            text = line.strip()
            for wm in WATERMARK_PATTERNS:
                text = wm.sub("", text).strip()
            if len(text) > 1 and text != title:
                cleaned_paragraphs.append(text)

        return title, cleaned_paragraphs

    @staticmethod
    def _find_densest_text_container(soup: BeautifulSoup) -> Tag | None:
        best: Tag | None = None
        best_score = 0
        for tag in soup.find_all(["div", "section", "article", "main"]):
            direct_len = len(tag.get_text(strip=True))
            if direct_len < 120:
                continue
            link_len = sum(len(a.get_text(strip=True)) for a in tag.find_all("a"))
            if link_len > direct_len * 0.45:
                continue
            score = direct_len - link_len
            # Favor deeper content blocks over <body> wrappers
            depth_penalty = len(tag.find_all("div")) * 20
            adjusted = score - depth_penalty
            if adjusted > best_score:
                best_score = adjusted
                best = tag
        return best
