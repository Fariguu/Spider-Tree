#!/usr/bin/env python3
"""
Spider Tree - Web Directory Tree Generator
==========================================
Scans a target web domain, aggregates reachable web pages and directory paths,
and reconstructs the hierarchical directory structure in tree format.

Focuses exclusively on web pages reachable by users (ignoring media/assets).
Zero mandatory external dependencies (Python Standard Library only).
"""

import argparse
import concurrent.futures
import datetime
import gzip
import html
from html.parser import HTMLParser
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# Constants & Extension Filtering
# ---------------------------------------------------------------------------

DEFAULT_USER_AGENT = "SpiderTree/1.0 (+https://github.com/Fariguu/Spider-Tree)"
DEFAULT_TIMEOUT = 10
DEFAULT_MAX_DEPTH = 30
DEFAULT_MAX_PAGES = 5000
DEFAULT_THREADS = 6
DEFAULT_DELAY = 0.05

# Files and extensions to strictly ignore (media, scripts, stylesheets, archives)
IGNORED_EXTENSIONS = {
    # Images & Icons
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp", ".tiff", ".avif", ".eps",
    # Stylesheets & Scripts
    ".css", ".js", ".mjs", ".ts", ".map", ".jsx", ".tsx",
    # Fonts
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    # Media (Audio / Video)
    ".mp4", ".webm", ".ogg", ".mp3", ".wav", ".flac", ".aac", ".m4a", ".avi", ".mov", ".mkv",
    # Binary Documents & Archives
    ".pdf", ".zip", ".tar", ".gz", ".rar", ".7z", ".bz2", ".xz",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    # Data & Config files
    ".xml", ".json", ".csv", ".yaml", ".yml", ".sql"
}

PAGE_EXTENSIONS = {
    ".html", ".htm", ".xhtml", ".php", ".asp", ".aspx", ".jsp", ".jspx", ".cgi", ".pl"
}

# ANSI Colors
COLOR_RESET = "\033[0m"
COLOR_BOLD = "\033[1m"
COLOR_CYAN = "\033[96m"
COLOR_GREEN = "\033[92m"
COLOR_YELLOW = "\033[93m"
COLOR_RED = "\033[91m"
COLOR_BLUE = "\033[94m"


def supports_color() -> bool:
    """Check if the current terminal supports ANSI color output."""
    if os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    if sys.platform == "win32":
        return os.environ.get("ANSICON") is not None or "WT_SESSION" in os.environ or os.environ.get("TERM_PROGRAM") is not None
    return True


# ---------------------------------------------------------------------------
# URL Utilities & Classification
# ---------------------------------------------------------------------------

def is_ignored_resource(url: str) -> bool:
    """Checks if a URL points to a static media/asset file that should be ignored."""
    try:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path.lower()
        _, ext = os.path.splitext(path.rstrip("/"))
        return ext in IGNORED_EXTENSIONS
    except Exception:
        return False


def _clean_netloc(scheme: str, netloc: str) -> str:
    lowered = netloc.lower()
    if scheme == "http" and lowered.endswith(":80"):
        return lowered[:-3]
    if scheme == "https" and lowered.endswith(":443"):
        return lowered[:-4]
    return lowered


def _resolve_path_segments(path: str) -> str:
    if not path:
        return "/"

    leading_slash = path.startswith("/")
    trailing_slash = path.endswith("/") and len(path) > 1
    segments = [seg for seg in path.split("/") if seg and seg != "."]

    resolved: List[str] = []
    for seg in segments:
        if seg == "..":
            if resolved:
                resolved.pop()
        else:
            resolved.append(seg)

    res_path = "/".join(resolved)
    if leading_slash:
        res_path = "/" + res_path
    if trailing_slash and resolved:
        res_path = res_path + "/"
    return res_path or "/"


def normalize_url(url: str, include_query: bool = False) -> str:
    """Normalizes a URL, stripping fragments and standardizing slashes."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return url

    scheme = parsed.scheme.lower()
    netloc = _clean_netloc(scheme, parsed.netloc)
    path = _resolve_path_segments(parsed.path)
    query = parsed.query if include_query else ""
    return urllib.parse.urlunparse((scheme, netloc, path, "", query, ""))


def is_same_domain(base_netloc: str, target_netloc: str, include_subdomains: bool = False) -> bool:
    """Checks if target_netloc is within scope."""
    base = base_netloc.lower().split(":")[0]
    target = target_netloc.lower().split(":")[0]

    if base == target:
        return True

    if include_subdomains:
        if target.endswith("." + base):
            return True
        b_clean = base.removeprefix("www.")
        t_clean = target.removeprefix("www.")
        return b_clean == t_clean or target.endswith("." + b_clean)

    b_clean = base.removeprefix("www.")
    t_clean = target.removeprefix("www.")
    return b_clean == t_clean


# ---------------------------------------------------------------------------
# HTML Link Parser
# ---------------------------------------------------------------------------

class WebPageLinkExtractor(HTMLParser):
    """Extracts internal page hyperlinks (<a href> and <area href>)."""

    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links: Set[str] = set()

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        if tag.lower() in ("a", "area"):
            attr_dict = {k.lower(): (v.strip() if v else "") for k, v in attrs}
            href = attr_dict.get("href")
            if href and not self._is_ignored_scheme(href):
                abs_url = urllib.parse.urljoin(self.base_url, href)
                if not is_ignored_resource(abs_url):
                    self.links.add(abs_url)

    @staticmethod
    def _is_ignored_scheme(url: str) -> bool:
        trimmed = url.strip().lower()
        return trimmed.startswith(("#", "mailto:", "tel:", "javascript:", "data:", "sms:", "whatsapp:"))


# ---------------------------------------------------------------------------
# Trie Tree Structure
# ---------------------------------------------------------------------------

class TreeNode:
    """Represents a directory or web page node in the tree."""

    def __init__(self, name: str, path: str, is_directory: bool = True):
        self.name: str = name
        self.path: str = path
        self.full_url: Optional[str] = None
        self.is_directory: bool = is_directory
        self.node_type: str = "directory" if is_directory else "page"
        self.status_code: Optional[int] = None
        self.sources: Set[str] = set()
        self.children: Dict[str, "TreeNode"] = {}

    def add_child(self, name: str, is_directory: bool = True) -> "TreeNode":
        if name not in self.children:
            child_path = self.path.rstrip("/") + "/" + name if self.path != "/" else "/" + name
            self.children[name] = TreeNode(name, child_path, is_directory=is_directory)
        return self.children[name]

    def to_dict(self) -> Dict[str, Any]:
        sorted_children = sorted(
            self.children.values(),
            key=lambda c: (not c.is_directory, c.name.lower())
        )
        return {
            "name": self.name,
            "path": self.path,
            "full_url": self.full_url,
            "is_directory": self.is_directory,
            "node_type": self.node_type,
            "status_code": self.status_code,
            "sources": sorted(self.sources),
            "children": [c.to_dict() for c in sorted_children]
        }


class TrieTree:
    """Hierarchical tree of discovered web pages and directories."""

    def __init__(self, root_name: str, root_url: str):
        self.root = TreeNode(root_name, "/", is_directory=True)
        self.root.full_url = root_url
        self.root.node_type = "root"
        self.root_url = root_url
        self.total_inserted = 0

    def insert(
        self,
        url: str,
        is_directory: Optional[bool] = None,
        status_code: Optional[int] = None,
        source: str = "crawler"
    ) -> TreeNode:
        if is_ignored_resource(url):
            return self.root

        parsed = urllib.parse.urlparse(url)
        path = parsed.path or "/"
        segments = [urllib.parse.unquote(seg) for seg in path.split("/") if seg]
        is_trailing_slash = path.endswith("/") and len(path) > 1

        current = self.root
        current.sources.add(source)

        if not segments:
            if status_code is not None:
                current.status_code = status_code
            current.full_url = url
            return current

        # Create intermediate directories
        for segment in segments[:-1]:
            current = current.add_child(segment, is_directory=True)
            current.sources.add("inferred")

        last_seg = segments[-1]
        if is_directory is None:
            _, ext = os.path.splitext(last_seg.lower())
            is_directory = is_trailing_slash or (not ext)

        child = current.add_child(last_seg, is_directory=is_directory)
        child.full_url = url
        child.node_type = "directory" if is_directory else "page"
        if status_code is not None:
            child.status_code = status_code
        child.sources.add(source)

        self.total_inserted += 1
        return child

    def get_stats(self) -> Dict[str, Any]:
        stats = {
            "total_nodes": 0,
            "total_pages": 0,
            "directories": 0,
            "max_depth": 0,
            "status_codes": {}
        }

        def _walk(node: TreeNode, depth: int):
            stats["total_nodes"] += 1
            stats["max_depth"] = max(stats["max_depth"], depth)

            if node.full_url and node.node_type != "root":
                stats["total_pages"] += 1

            if node.is_directory:
                stats["directories"] += 1

            if node.status_code:
                code_str = str(node.status_code)
                stats["status_codes"][code_str] = stats["status_codes"].get(code_str, 0) + 1

            for child in node.children.values():
                _walk(child, depth + 1)

        _walk(self.root, 0)
        return stats


def _create_secure_ssl_context() -> ssl.SSLContext:
    """Creates an SSLContext configured with PROTOCOL_TLS_CLIENT and TLS 1.2+ minimum."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


# ---------------------------------------------------------------------------
# Passive Discovery
# ---------------------------------------------------------------------------

class PassiveDiscovery:
    """Discovers web pages from robots.txt and sitemap.xml."""

    def __init__(self, base_url: str, user_agent: str = DEFAULT_USER_AGENT, timeout: int = DEFAULT_TIMEOUT):
        self.base_url = base_url
        self.parsed_base = urllib.parse.urlparse(base_url)
        self.origin = f"{self.parsed_base.scheme}://{self.parsed_base.netloc}"
        self.user_agent = user_agent
        self.timeout = timeout
        self.ssl_context = _create_secure_ssl_context()
        self.discovered_urls: Set[Tuple[str, str]] = set()

    def _fetch(self, url: str) -> Optional[Tuple[bytes, Dict[str, str]]]:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": self.user_agent, "Accept": "*/*", "Accept-Encoding": "gzip, deflate"}
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl_context) as resp:
                data = resp.read()
                headers = {k.lower(): v for k, v in resp.headers.items()}
                if headers.get("content-encoding") == "gzip" or data[:2] == b"\x1f\x8b":
                    try:
                        data = gzip.decompress(data)
                    except Exception:
                        pass
                return data, headers
        except Exception:
            return None

    def _extract_sitemaps_from_robots(self) -> List[str]:
        res = self._fetch(urllib.parse.urljoin(self.origin, "/robots.txt"))
        if not res:
            return []
        sitemaps: List[str] = []
        try:
            text = res[0].decode("utf-8", errors="ignore")
            for line in text.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    if k.strip().lower() == "sitemap" and v.strip():
                        sitemaps.append(v.strip())
        except Exception:
            pass
        return sitemaps

    def _handle_sitemap_index(self, root: ET.Element, sitemap_targets: List[str]) -> None:
        for elem in root.iter():
            elem_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if elem_tag == "loc" and elem.text:
                sitemap_targets.append(elem.text.strip())

    def _handle_sitemap_urlset(self, root: ET.Element) -> None:
        for elem in root.iter():
            elem_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if elem_tag == "loc" and elem.text:
                u = normalize_url(elem.text.strip())
                if not is_ignored_resource(u):
                    self.discovered_urls.add((u, "sitemap"))

    def _parse_sitemap_xml(self, xml_bytes: bytes, sitemap_targets: List[str]) -> None:
        try:
            root = ET.fromstring(xml_bytes)
        except Exception:
            return

        tag = root.tag.split("}")[-1] if "}" in root.tag else root.tag
        if tag == "sitemapindex":
            self._handle_sitemap_index(root, sitemap_targets)
        elif tag == "urlset":
            self._handle_sitemap_urlset(root)

    def run(self) -> Set[str]:
        sitemap_targets = [
            urllib.parse.urljoin(self.origin, "/sitemap.xml"),
            urllib.parse.urljoin(self.origin, "/sitemap_index.xml")
        ]
        sitemap_targets.extend(self._extract_sitemaps_from_robots())

        visited: Set[str] = set()
        while sitemap_targets:
            sm_url = sitemap_targets.pop(0)
            if sm_url in visited:
                continue
            visited.add(sm_url)

            res = self._fetch(sm_url)
            if res:
                self._parse_sitemap_xml(res[0], sitemap_targets)

        return {u for u, _ in self.discovered_urls}


# ---------------------------------------------------------------------------
# Web Page Crawler with Progress Feedback
# ---------------------------------------------------------------------------

class WebCrawler:
    """Recursive crawler focused strictly on web pages."""

    def __init__(
        self,
        start_url: str,
        max_depth: int = DEFAULT_MAX_DEPTH,
        max_pages: int = DEFAULT_MAX_PAGES,
        delay: float = DEFAULT_DELAY,
        num_threads: int = DEFAULT_THREADS,
        include_subdomains: bool = False,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: int = DEFAULT_TIMEOUT,
        progress_callback: Optional[Callable[[int, int, str, int], None]] = None,
        cancel_event: Optional[threading.Event] = None
    ):
        self.start_url = normalize_url(start_url)
        self.base_netloc = urllib.parse.urlparse(self.start_url).netloc
        self.max_depth = max_depth
        self.max_pages = max_pages
        self.delay = delay
        self.num_threads = max(1, num_threads)
        self.include_subdomains = include_subdomains
        self.user_agent = user_agent
        self.timeout = timeout
        self.progress_callback = progress_callback
        self.cancel_event = cancel_event or threading.Event()
        self.ssl_context = _create_secure_ssl_context()

        self.lock = threading.Lock()
        self.visited: Set[str] = set()
        self.results: Dict[str, int] = {}  # url -> status_code

    def is_in_scope(self, url: str) -> bool:
        if is_ignored_resource(url):
            return False
        try:
            p = urllib.parse.urlparse(url)
            if p.scheme not in ("http", "https"):
                return False
            return is_same_domain(self.base_netloc, p.netloc, self.include_subdomains)
        except Exception:
            return False

    def _fetch_page_links(self, url: str) -> Tuple[int, Set[str]]:
        if self.delay > 0:
            time.sleep(self.delay)

        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            }
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl_context) as resp:
                status = resp.status
                ct = resp.headers.get("content-type", "").lower()

                # Only parse HTML pages
                if "text/html" in ct or "application/xhtml+xml" in ct or not ct:
                    raw = resp.read(3 * 1024 * 1024)
                    enc = "utf-8"
                    if "charset=" in ct:
                        enc = ct.split("charset=")[-1].split(";")[0].strip()
                    try:
                        text = raw.decode(enc, errors="ignore")
                    except Exception:
                        text = raw.decode("utf-8", errors="ignore")

                    parser = WebPageLinkExtractor(url)
                    try:
                        parser.feed(text)
                    except Exception:
                        pass
                    return status, parser.links

                return status, set()
        except urllib.error.HTTPError as e:
            return e.code, set()
        except Exception:
            return 0, set()

    def _init_queue(self, initial_seeds: Optional[Set[str]]) -> List[Tuple[str, int]]:
        queue: List[Tuple[str, int]] = [(self.start_url, 0)]
        if not initial_seeds:
            return queue
        for s in initial_seeds:
            ns = normalize_url(s)
            if self.is_in_scope(ns) and ns != self.start_url:
                queue.append((ns, 1))
        return queue

    def _pop_batch(self, queue: List[Tuple[str, int]], processed_count: int) -> List[Tuple[str, int]]:
        batch: List[Tuple[str, int]] = []
        with self.lock:
            while queue:
                u, d = queue.pop(0)
                nu = normalize_url(u)
                if nu not in self.visited and self.is_in_scope(nu):
                    self.visited.add(nu)
                    batch.append((nu, d))
                    if self.max_pages > 0 and (processed_count + len(batch)) >= self.max_pages:
                        break
        return batch

    def _find_new_candidates(self, depth: int, links: Set[str]) -> List[Tuple[str, int]]:
        if depth >= self.max_depth:
            return []
        candidates: List[Tuple[str, int]] = []
        for l in links:
            nl = normalize_url(l)
            if self.is_in_scope(nl):
                with self.lock:
                    if nl not in self.visited:
                        candidates.append((nl, depth + 1))
        return candidates

    def _process_batch(
        self,
        batch: List[Tuple[str, int]],
        queue_len: int,
        processed_count: int
    ) -> Tuple[int, List[Tuple[str, int]]]:
        next_candidates: List[Tuple[str, int]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.num_threads) as executor:
            futures = {
                executor.submit(self._fetch_and_process, item[0]): item
                for item in batch
            }
            for fut in concurrent.futures.as_completed(futures):
                if self.cancel_event.is_set():
                    break
                url, depth = futures[fut]
                status_code, links = fut.result()
                with self.lock:
                    processed_count += 1
                    self.results[url] = status_code

                if self.progress_callback:
                    total_estimate = processed_count + queue_len + len(next_candidates)
                    self.progress_callback(processed_count, total_estimate, url, len(self.results))

                next_candidates.extend(self._find_new_candidates(depth, links))
        return processed_count, next_candidates

    def run(self, initial_seeds: Optional[Set[str]] = None) -> Dict[str, int]:
        queue = self._init_queue(initial_seeds)
        processed_count = 0

        while queue and not self.cancel_event.is_set():
            batch = self._pop_batch(queue, processed_count)
            if not batch:
                break

            processed_count, next_candidates = self._process_batch(
                batch, len(queue), processed_count
            )
            queue.extend(next_candidates)

            if self.max_pages > 0 and processed_count >= self.max_pages:
                break

        return self.results

    def _fetch_and_process(self, url: str) -> Tuple[int, Set[str]]:
        if self.cancel_event.is_set():
            return 0, set()
        return self._fetch_page_links(url)


# ---------------------------------------------------------------------------
# Exporters & Renderers
# ---------------------------------------------------------------------------

class ConsoleRenderer:
    def __init__(self, use_color: bool = True):
        self.use_color = use_color and supports_color()

    def _format_node_name(self, node: TreeNode) -> str:
        name = f"{node.name}/" if node.is_directory else node.name
        if not self.use_color:
            return name
        color = f"{COLOR_BOLD}{COLOR_BLUE}" if node.is_directory else COLOR_RESET
        return f"{color}{name}{COLOR_RESET}"

    def _format_status_badge(self, status_code: Optional[int]) -> str:
        if not status_code:
            return ""
        if not self.use_color:
            return f" [{status_code}]"
        if 200 <= status_code < 300:
            badge_color = COLOR_GREEN
        elif 300 <= status_code < 400:
            badge_color = COLOR_CYAN
        else:
            badge_color = COLOR_RED
        return f" {badge_color}[{status_code}]{COLOR_RESET}"

    def _render_subtree(self, node: TreeNode, prefix: str, lines: List[str]) -> None:
        children = sorted(
            node.children.values(),
            key=lambda c: (not c.is_directory, c.name.lower())
        )
        count = len(children)
        for idx, child in enumerate(children):
            is_last = (idx == count - 1)
            connector = "└── " if is_last else "├── "
            child_prefix = prefix + ("    " if is_last else "│   ")

            name = self._format_node_name(child)
            badge = self._format_status_badge(child.status_code)
            lines.append(f"{prefix}{connector}{name}{badge}")
            self._render_subtree(child, child_prefix, lines)

    def render(self, tree: TrieTree) -> str:
        lines: List[str] = []
        root = tree.root
        root_name = f"{root.name}/"
        if self.use_color:
            root_name = f"{COLOR_BOLD}{COLOR_CYAN}{root_name}{COLOR_RESET}"
        lines.append(root_name)
        self._render_subtree(root, "", lines)
        return "\n".join(lines)


class MarkdownRenderer:
    def render(self, tree: TrieTree, metadata: Optional[Dict[str, Any]] = None) -> str:
        stats = tree.get_stats()
        meta = metadata or {}
        tree_text = ConsoleRenderer(use_color=False).render(tree)

        lines = [
            "# Spider Tree - Web Directory Report",
            "",
            f"**Sito Web:** `{tree.root_url}`  ",
            f"**Data Generazione:** {meta.get('timestamp', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}  ",
            f"**Pagine Web Trovate:** {stats['total_pages']} | **Directory:** {stats['directories']} | **Profondità Max:** {stats['max_depth']}  ",
            "",
            "## Albero delle Pagine",
            "",
            "```text",
            tree_text,
            "```",
            "",
            "## Statistiche Scansione",
            "",
            "| Metrica | Valore |",
            "| :--- | :--- |",
            f"| Pagine Web Raggiungibili | {stats['total_pages']} |",
            f"| Cartelle / Sezioni | {stats['directories']} |",
            f"| Nodi Totali | {stats['total_nodes']} |",
            f"| Profondità Massima | {stats['max_depth']} |",
            ""
        ]
        return "\n".join(lines)


class JsonRenderer:
    def render(self, tree: TrieTree, metadata: Optional[Dict[str, Any]] = None) -> str:
        meta = metadata or {}
        data = {
            "meta": {
                "target_url": tree.root_url,
                "timestamp": meta.get("timestamp", datetime.datetime.now().isoformat()),
                "duration_seconds": meta.get("duration", 0)
            },
            "stats": tree.get_stats(),
            "tree": tree.root.to_dict()
        }
        return json.dumps(data, indent=2, ensure_ascii=False)


class HtmlRenderer:
    def render(self, tree: TrieTree, metadata: Optional[Dict[str, Any]] = None) -> str:
        meta = metadata or {}
        stats = tree.get_stats()
        tree_json = json.dumps(tree.root.to_dict(), ensure_ascii=False)
        target_url = html.escape(tree.root_url)
        timestamp = html.escape(str(meta.get("timestamp", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))))

        return f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Spider Tree: {target_url}</title>
  <style>
    :root {{
      --text: #1e392a;
      --background: #f7f7f7;
      --primary: #337147;
      --secondary: #3bc47b;
      --accent: #ababab;
      --card-bg: #ffffff;
      --border: #dbe3de;
      --dir: #337147;
      --page: #1e392a;
      --line: #c4d0c7;
      --muted: #5c7968;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: var(--background);
      color: var(--text);
      line-height: 1.5;
      padding: 24px;
    }}
    .container {{ max-width: 1200px; margin: 0 auto; }}
    header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 24px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--border);
    }}
    h1 {{ font-size: 1.6rem; color: var(--text); }}
    h1 span {{ color: var(--primary); }}
    .stats-row {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }}
    .stat-card {{
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
      text-align: center;
    }}
    .stat-num {{ font-size: 1.6rem; font-weight: bold; color: var(--primary); }}
    .stat-desc {{ font-size: 0.8rem; color: var(--muted); text-transform: uppercase; font-weight: 600; }}
    .controls {{
      display: flex;
      gap: 10px;
      margin-bottom: 16px;
      background: var(--card-bg);
      border: 1px solid var(--border);
      padding: 12px;
      border-radius: 10px;
    }}
    .search-input {{
      flex: 1;
      padding: 8px 12px;
      background: var(--background);
      border: 1px solid var(--border);
      border-radius: 6px;
      color: var(--text);
      font-size: 0.95rem;
    }}
    .search-input:focus {{ outline: none; border-color: var(--primary); }}
    .btn {{
      background: var(--primary);
      color: #ffffff;
      border: none;
      padding: 8px 14px;
      border-radius: 6px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s;
    }}
    .btn:hover {{ background: #275836; }}
    .tree-box {{
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px;
      overflow-x: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.9rem;
    }}
    .tree-box ul {{ list-style: none; padding-left: 20px; position: relative; }}
    .tree-box > ul {{ padding-left: 0; }}
    .tree-box ul::before {{
      content: ""; position: absolute; left: 7px; top: 0; bottom: 12px;
      width: 1px; background: var(--line);
    }}
    .tree-box > ul::before {{ display: none; }}
    .tree-node {{ margin: 4px 0; position: relative; }}
    .tree-node::before {{
      content: ""; position: absolute; left: -13px; top: 12px;
      width: 12px; height: 1px; background: var(--line);
    }}
    .tree-box > ul > .tree-node::before {{ display: none; }}
    .node-row {{ display: inline-flex; align-items: center; gap: 6px; padding: 2px 6px; border-radius: 4px; cursor: pointer; }}
    .node-row:hover {{ background: rgba(51, 113, 71, 0.08); }}
    .type-dir {{ color: var(--dir); font-weight: bold; }}
    .type-page {{ color: var(--page); }}
    .node-collapsed > ul {{ display: none; }}
    .badge {{ font-size: 0.7rem; padding: 2px 6px; border-radius: 4px; background: #eaf5ee; color: var(--primary); font-weight: bold; }}
    .link-out {{ color: var(--muted); text-decoration: none; margin-left: 6px; font-size: 0.8rem; }}
    .link-out:hover {{ color: var(--primary); }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1><span>Spider Tree</span> Report</h1>
        <div style="color: var(--muted); font-size: 0.85rem;">Target: {target_url} &bull; {timestamp}</div>
      </div>
    </header>

    <div class="stats-row">
      <div class="stat-card">
        <div class="stat-num">{stats['total_pages']}</div>
        <div class="stat-desc">Pagine Web</div>
      </div>
      <div class="stat-card">
        <div class="stat-num" style="color: var(--dir);">{stats['directories']}</div>
        <div class="stat-desc">Directory / Sezioni</div>
      </div>
      <div class="stat-card">
        <div class="stat-num">{stats['max_depth']}</div>
        <div class="stat-desc">Profondità Massima</div>
      </div>
    </div>

    <div class="controls">
      <input type="text" id="search" class="search-input" placeholder="Filtra pagine (es. /blog, chi-siamo, contatti)...">
      <button class="btn" id="expand-all">Espandi Tutto</button>
      <button class="btn" id="collapse-all">Comprimi Tutto</button>
    </div>

    <div class="tree-box">
      <div id="tree"></div>
    </div>
  </div>

  <script>
    const data = {tree_json};

    function renderNode(node) {{
      const isDir = node.is_directory || (node.children && node.children.length > 0);
      const li = document.createElement('li');
      li.className = 'tree-node';
      li.dataset.name = (node.name || '').toLowerCase();
      li.dataset.path = (node.path || '').toLowerCase();

      const row = document.createElement('div');
      row.className = 'node-row';

      const icon = document.createElement('span');
      icon.textContent = isDir ? '📁 ' : '📄 ';
      row.appendChild(icon);

      const name = document.createElement('span');
      name.className = isDir ? 'type-dir' : 'type-page';
      name.textContent = node.name + (isDir ? '/' : '');
      row.appendChild(name);

      if (node.status_code) {{
        const b = document.createElement('span');
        b.className = 'badge';
        b.textContent = node.status_code;
        row.appendChild(b);
      }}

      if (node.full_url) {{
        const a = document.createElement('a');
        a.className = 'link-out';
        a.href = node.full_url;
        a.target = '_blank';
        a.textContent = '↗';
        row.appendChild(a);
      }}

      li.appendChild(row);

      if (isDir && node.children && node.children.length > 0) {{
        const ul = document.createElement('ul');
        node.children.forEach(c => ul.appendChild(renderNode(c)));
        li.appendChild(ul);
        row.addEventListener('click', (e) => {{
          if (e.target.tagName === 'A') return;
          li.classList.toggle('node-collapsed');
        }});
      }}
      return li;
    }}

    const treeEl = document.getElementById('tree');
    const rootUl = document.createElement('ul');
    rootUl.appendChild(renderNode(data));
    treeEl.appendChild(rootUl);

    document.getElementById('expand-all').onclick = () => {{
      document.querySelectorAll('.tree-node').forEach(el => el.classList.remove('node-collapsed'));
    }};
    document.getElementById('collapse-all').onclick = () => {{
      document.querySelectorAll('.tree-node').forEach((el, i) => {{ if (i !== 0) el.classList.add('node-collapsed'); }});
    }};

    document.getElementById('search').oninput = (e) => {{
      const q = e.target.value.toLowerCase().trim();
      const nodes = document.querySelectorAll('.tree-node');
      if (!q) {{
        nodes.forEach(n => n.classList.remove('hidden'));
        return;
      }}
      nodes.forEach(n => {{
        const match = n.dataset.name.includes(q) || n.dataset.path.includes(q);
        if (match) {{
          n.classList.remove('hidden');
          let p = n.parentElement;
          while (p && p !== treeEl) {{
            if (p.classList && p.classList.contains('tree-node')) p.classList.remove('node-collapsed', 'hidden');
            p = p.parentElement;
          }}
        }} else {{
          const hasVisible = n.querySelector('.tree-node:not(.hidden)');
          if (hasVisible) n.classList.remove('hidden');
          else n.classList.add('hidden');
        }}
      }});
    }};
  </script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------

def run_spider_tree(
    target_url: str,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_pages: int = DEFAULT_MAX_PAGES,
    delay: float = DEFAULT_DELAY,
    num_threads: int = DEFAULT_THREADS,
    include_subdomains: bool = False,
    output_path: Optional[str] = None,
    progress_callback: Optional[Callable[[int, int, str, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    quiet: bool = False
) -> TrieTree:
    """Runs passive discovery, active crawler, builds trie and saves report."""
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url

    parsed = urllib.parse.urlparse(target_url)
    root_name = parsed.netloc
    trie = TrieTree(root_name, target_url)

    start_time = time.time()

    # 1. Passive Discovery
    passive = PassiveDiscovery(target_url)
    sitemap_seeds = passive.run()
    for u in sitemap_seeds:
        trie.insert(u, source="sitemap")

    # 2. Active Web Page Crawler
    crawler = WebCrawler(
        start_url=target_url,
        max_depth=max_depth,
        max_pages=max_pages,
        delay=delay,
        num_threads=num_threads,
        include_subdomains=include_subdomains,
        progress_callback=progress_callback,
        cancel_event=cancel_event
    )
    crawl_results = crawler.run(initial_seeds=sitemap_seeds)

    for url, status in crawl_results.items():
        trie.insert(url=url, status_code=status, source="crawler")

    duration = round(time.time() - start_time, 2)
    stats = trie.get_stats()

    meta = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration": duration
    }

    if not quiet:
        print(f"\n{COLOR_BOLD}{COLOR_CYAN}Spider Tree - Web Directory Tree{COLOR_RESET}")
        print(ConsoleRenderer().render(trie))
        print("=" * 60)
        print(f"Completato: {stats['total_pages']} pagine web trovate | {stats['directories']} directory | {duration}s")
        print("=" * 60)

    if output_path:
        ext = os.path.splitext(output_path)[-1].lower()
        if ext == ".json":
            content = JsonRenderer().render(trie, meta)
        elif ext in (".html", ".htm"):
            content = HtmlRenderer().render(trie, meta)
        else:
            content = MarkdownRenderer().render(trie, meta)

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
        if not quiet:
            print(f"[+] Report salvato in: {output_path}")

    return trie


def main():
    parser = argparse.ArgumentParser(
        prog="directory_tree.py",
        description="Spider Tree: Web Directory Tree Generator"
    )
    parser.add_argument("url", nargs="?", default=None, help="Target website URL")
    parser.add_argument("--gui", action="store_true", help="Launch GUI")
    parser.add_argument("-o", "--output", help="Output file path (.html, .json, .md, .txt)")
    args = parser.parse_args()

    if args.gui or not args.url:
        try:
            from gui import start_gui
            start_gui()
            return
        except ImportError as e:
            if args.gui:
                print(f"[!] Errore avvio GUI: {e}", file=sys.stderr)
                sys.exit(1)
            parser.print_help()
            return

    run_spider_tree(target_url=args.url, output_path=args.output)


if __name__ == "__main__":
    main()
