#!/usr/bin/env python3
"""
Spider-Tree - Web Directory Tree Generator
==========================================
Scans a target web domain, aggregates reachable paths (pages, directories, and assets),
and reconstructs the hierarchical directory structure in tree format.

Supports:
- Passive discovery via robots.txt and sitemap.xml / sitemap index (.xml & .xml.gz)
- Active recursive multi-threaded web crawler with depth and rate limiting
- Trie-based hierarchical directory tree reconstruction
- Multiple export formats: Console (ASCII/Unicode), Markdown (.md), JSON (.json), and Interactive HTML (.html)
- Zero external dependencies (Python Standard Library only)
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
from typing import Any, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# Constants & MIME / Extension Maps
# ---------------------------------------------------------------------------

DEFAULT_USER_AGENT = "SpiderTree/1.0 (+https://github.com/Fariguu/Spider-Tree)"
DEFAULT_TIMEOUT = 10
DEFAULT_MAX_DEPTH = 3
DEFAULT_MAX_PAGES = 100
DEFAULT_THREADS = 5
DEFAULT_DELAY = 0.1

ASSET_EXTENSIONS = {
    # Stylesheets & Scripts
    ".css", ".js", ".mjs", ".ts", ".map",
    # Images
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp", ".tiff", ".avif",
    # Fonts
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    # Media
    ".mp4", ".webm", ".ogg", ".mp3", ".wav", ".flac", ".aac", ".m4a",
    # Documents & Data files
    ".pdf", ".zip", ".tar", ".gz", ".rar", ".7z", ".json", ".xml", ".csv", ".txt",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"
}

PAGE_EXTENSIONS = {
    ".html", ".htm", ".xhtml", ".php", ".asp", ".aspx", ".jsp", ".jspx", ".cgi", ".pl"
}

# ANSI Color codes
COLOR_RESET = "\033[0m"
COLOR_BOLD = "\033[1m"
COLOR_DIM = "\033[2m"
COLOR_BLUE = "\033[94m"
COLOR_CYAN = "\033[96m"
COLOR_GREEN = "\033[92m"
COLOR_YELLOW = "\033[93m"
COLOR_RED = "\033[91m"
COLOR_MAGENTA = "\033[95m"
COLOR_GRAY = "\033[90m"


def supports_color() -> bool:
    """Check if the current terminal supports ANSI color output."""
    if os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    # Windows VT100 support detection
    if sys.platform == "win32":
        return os.environ.get("ANSICON") is not None or "WT_SESSION" in os.environ or os.environ.get("TERM_PROGRAM") is not None
    return True


# ---------------------------------------------------------------------------
# URL Helper Functions
# ---------------------------------------------------------------------------

def normalize_url(url: str, include_query: bool = False) -> str:
    """
    Normalizes a URL by stripping fragments, standardizing scheme/host,
    and optionally stripping query parameters.
    """
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return url

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()

    # Strip standard ports
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]

    # Normalize path: collapse double slashes
    path = parsed.path
    if not path:
        path = "/"
    else:
        # Collapse multiple consecutive slashes while preserving leading slash
        leading_slash = path.startswith("/")
        trailing_slash = path.endswith("/") and len(path) > 1
        segments = [seg for seg in path.split("/") if seg and seg != "."]
        
        # Handle '..' navigation
        resolved_segments = []
        for seg in segments:
            if seg == "..":
                if resolved_segments:
                    resolved_segments.pop()
            else:
                resolved_segments.append(seg)
                
        path = ("/" if leading_slash else "") + "/".join(resolved_segments) + ("/" if trailing_slash and resolved_segments else "")
        if not path:
            path = "/"

    query = parsed.query if include_query else ""
    # Fragments are always stripped
    return urllib.parse.urlunparse((scheme, netloc, path, "", query, ""))


def is_same_domain(base_netloc: str, target_netloc: str, include_subdomains: bool = False) -> bool:
    """Checks if target_netloc is within the allowed scope of base_netloc."""
    base_netloc = base_netloc.lower().split(":")[0]
    target_netloc = target_netloc.lower().split(":")[0]

    if base_netloc == target_netloc:
        return True

    if include_subdomains:
        # Check if target is a subdomain of base
        if target_netloc.endswith("." + base_netloc):
            return True
        # Or base has 'www.' and target is apex or vice-versa
        base_clean = base_netloc.removeprefix("www.")
        target_clean = target_netloc.removeprefix("www.")
        return base_clean == target_clean or target_netloc.endswith("." + base_clean)

    # Standard www <-> apex equivalence
    base_clean = base_netloc.removeprefix("www.")
    target_clean = target_netloc.removeprefix("www.")
    return base_clean == target_clean


def classify_url_type(url: str, content_type: Optional[str] = None) -> str:
    """Classifies a URL into 'directory', 'page', or 'asset'."""
    if content_type:
        ct = content_type.lower()
        if "text/html" in ct or "application/xhtml+xml" in ct:
            return "page"
        if any(mime in ct for mime in ["image/", "font/", "text/css", "application/javascript", "application/pdf", "video/", "audio/"]):
            return "asset"

    parsed = urllib.parse.urlparse(url)
    path = parsed.path.rstrip("/")
    if not path:
        return "directory"

    last_segment = path.split("/")[-1]
    _, ext = os.path.splitext(last_segment.lower())

    if ext in ASSET_EXTENSIONS:
        return "asset"
    if ext in PAGE_EXTENSIONS:
        return "page"
    if parsed.path.endswith("/"):
        return "directory"
    if ext:
        return "asset"  # Unknown extension treated as resource
    return "page"


# ---------------------------------------------------------------------------
# HTML Parser for Link and Asset Discovery
# ---------------------------------------------------------------------------

class LinkAndAssetExtractor(HTMLParser):
    """HTML Parser that extracts links, stylesheets, scripts, images, and other media."""

    def __init__(self, base_url: str, include_assets: bool = False):
        super().__init__()
        self.base_url = base_url
        self.include_assets = include_assets
        self.links: Set[str] = set()
        self.assets: Set[str] = set()

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        attr_dict = {k.lower(): (v.strip() if v else "") for k, v in attrs}
        tag = tag.lower()

        # Links (<a href="...">, <area href="...">)
        if tag in ("a", "area") and "href" in attr_dict:
            href = attr_dict["href"]
            if href and not self._is_ignored_scheme(href):
                abs_url = urllib.parse.urljoin(self.base_url, href)
                self.links.add(abs_url)

        # Asset tags
        if self.include_assets:
            if tag == "link" and "href" in attr_dict:
                href = attr_dict["href"]
                if href and not self._is_ignored_scheme(href):
                    self.assets.add(urllib.parse.urljoin(self.base_url, href))

            elif tag == "script" and "src" in attr_dict:
                src = attr_dict["src"]
                if src and not self._is_ignored_scheme(src):
                    self.assets.add(urllib.parse.urljoin(self.base_url, src))

            elif tag == "img":
                if "src" in attr_dict and attr_dict["src"] and not self._is_ignored_scheme(attr_dict["src"]):
                    self.assets.add(urllib.parse.urljoin(self.base_url, attr_dict["src"]))
                if "data-src" in attr_dict and attr_dict["data-src"] and not self._is_ignored_scheme(attr_dict["data-src"]):
                    self.assets.add(urllib.parse.urljoin(self.base_url, attr_dict["data-src"]))
                if "srcset" in attr_dict and attr_dict["srcset"]:
                    for item in attr_dict["srcset"].split(","):
                        src_part = item.strip().split()[0] if item.strip() else ""
                        if src_part and not self._is_ignored_scheme(src_part):
                            self.assets.add(urllib.parse.urljoin(self.base_url, src_part))

            elif tag in ("source", "video", "audio", "track", "embed", "iframe") and "src" in attr_dict:
                src = attr_dict["src"]
                if src and not self._is_ignored_scheme(src):
                    self.assets.add(urllib.parse.urljoin(self.base_url, src))

            elif tag == "object" and "data" in attr_dict:
                data = attr_dict["data"]
                if data and not self._is_ignored_scheme(data):
                    self.assets.add(urllib.parse.urljoin(self.base_url, data))

    @staticmethod
    def _is_ignored_scheme(url: str) -> bool:
        trimmed = url.strip().lower()
        if trimmed.startswith(("#", "mailto:", "tel:", "javascript:", "data:", "sms:", "whatsapp:")):
            return True
        return False


# ---------------------------------------------------------------------------
# Trie Tree Data Structure
# ---------------------------------------------------------------------------

class TreeNode:
    """Represents a node in the hierarchical web directory tree."""

    def __init__(self, name: str, path: str, is_directory: bool = True):
        self.name: str = name
        self.path: str = path
        self.full_url: Optional[str] = None
        self.is_directory: bool = is_directory
        self.node_type: str = "directory" if is_directory else "page"  # directory, page, asset, redirect, error
        self.status_code: Optional[int] = None
        self.content_type: Optional[str] = None
        self.sources: Set[str] = set()  # "crawler", "sitemap", "robots.txt", "inferred"
        self.children: Dict[str, "TreeNode"] = {}

    def add_child(self, name: str, is_directory: bool = True) -> "TreeNode":
        if name not in self.children:
            child_path = self.path.rstrip("/") + "/" + name if self.path != "/" else "/" + name
            self.children[name] = TreeNode(name, child_path, is_directory=is_directory)
        return self.children[name]

    def to_dict(self) -> Dict[str, Any]:
        """Convert the node and its subtree to a dictionary for JSON export."""
        # Sort children: directories first, then alphabetical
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
            "content_type": self.content_type,
            "sources": sorted(list(self.sources)),
            "children": [c.to_dict() for c in sorted_children]
        }


class TrieTree:
    """Hierarchical Directory Tree built from discovered URLs."""

    def __init__(self, root_name: str, root_url: str):
        self.root = TreeNode(root_name, "/", is_directory=True)
        self.root.full_url = root_url
        self.root.node_type = "root"
        self.root_url = root_url
        self.total_inserted = 0

    def insert(
        self,
        url: str,
        node_type: Optional[str] = None,
        status_code: Optional[int] = None,
        content_type: Optional[str] = None,
        source: str = "crawler"
    ) -> TreeNode:
        """
        Inserts a URL into the Trie, splitting the path into directory segments.
        """
        parsed = urllib.parse.urlparse(url)
        path = parsed.path or "/"
        
        # Determine segments
        segments = [urllib.parse.unquote(seg) for seg in path.split("/") if seg]
        is_trailing_slash = path.endswith("/") and len(path) > 1

        current = self.root
        current.sources.add(source)

        if not segments:
            # Root URL
            if status_code is not None:
                current.status_code = status_code
            if content_type is not None:
                current.content_type = content_type
            current.full_url = url
            return current

        # Traverse and create intermediate directory nodes
        for i, segment in enumerate(segments[:-1]):
            current = current.add_child(segment, is_directory=True)
            current.sources.add("inferred")

        # Last segment
        last_segment = segments[-1]
        is_dir = is_trailing_slash or (node_type == "directory")
        
        if node_type is None:
            node_type = classify_url_type(url, content_type)
            if is_trailing_slash:
                node_type = "directory"

        child = current.add_child(last_segment, is_directory=(node_type == "directory"))
        child.full_url = url
        child.node_type = node_type
        if status_code is not None:
            child.status_code = status_code
        if content_type is not None:
            child.content_type = content_type
        child.sources.add(source)

        self.total_inserted += 1
        return child

    def get_stats(self) -> Dict[str, Any]:
        """Calculates statistics on the entire tree."""
        stats = {
            "total_nodes": 0,
            "total_urls": 0,
            "directories": 0,
            "pages": 0,
            "assets": 0,
            "errors": 0,
            "max_depth": 0,
            "status_codes": {}
        }

        def _walk(node: TreeNode, depth: int):
            stats["total_nodes"] += 1
            stats["max_depth"] = max(stats["max_depth"], depth)

            if node.full_url:
                stats["total_urls"] += 1

            if node.node_type == "directory":
                stats["directories"] += 1
            elif node.node_type == "page":
                stats["pages"] += 1
            elif node.node_type == "asset":
                stats["assets"] += 1
            elif node.node_type == "error":
                stats["errors"] += 1

            if node.status_code:
                code_str = str(node.status_code)
                stats["status_codes"][code_str] = stats["status_codes"].get(code_str, 0) + 1
                if node.status_code >= 400:
                    stats["errors"] += 1

            for child in node.children.values():
                _walk(child, depth + 1)

        _walk(self.root, 0)
        return stats


# ---------------------------------------------------------------------------
# Passive Discovery: robots.txt and sitemap.xml
# ---------------------------------------------------------------------------

class PassiveDiscovery:
    """Discovers paths and URLs passively via robots.txt and sitemaps."""

    def __init__(
        self,
        base_url: str,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: int = DEFAULT_TIMEOUT,
        ssl_context: Optional[ssl.SSLContext] = None
    ):
        self.base_url = base_url
        self.parsed_base = urllib.parse.urlparse(base_url)
        self.origin = f"{self.parsed_base.scheme}://{self.parsed_base.netloc}"
        self.user_agent = user_agent
        self.timeout = timeout
        self.ssl_context = ssl_context or ssl.create_default_context()
        self.sitemap_urls: Set[str] = set()
        self.robots_paths: Set[str] = set()
        self.discovered_urls: Set[Tuple[str, str]] = set()  # (url, source)

    def _fetch(self, url: str) -> Optional[Tuple[bytes, Dict[str, str]]]:
        """Helper to fetch a URL safely returning bytes and headers."""
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "*/*",
                "Accept-Encoding": "gzip, deflate"
            }
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl_context) as resp:
                data = resp.read()
                headers = {k.lower(): v for k, v in resp.headers.items()}
                # Decompress if gzipped
                if headers.get("content-encoding") == "gzip" or data[:2] == b"\x1f\x8b":
                    try:
                        data = gzip.decompress(data)
                    except Exception:
                        pass
                return data, headers
        except Exception:
            return None

    def discover_robots(self) -> List[str]:
        """Fetches and parses robots.txt to find sitemaps and referenced paths."""
        robots_url = urllib.parse.urljoin(self.origin, "/robots.txt")
        result = self._fetch(robots_url)
        if not result:
            return []

        data, _ = result
        try:
            text = data.decode("utf-8", errors="ignore")
        except Exception:
            return []

        sitemaps_found = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue

            if ":" in line:
                key, val = line.split(":", 1)
                key = key.strip().lower()
                val = val.strip()

                if key == "sitemap" and val:
                    sitemaps_found.append(val)
                    self.sitemap_urls.add(val)
                elif key in ("disallow", "allow") and val:
                    clean_val = val.split("#")[0].strip()
                    if clean_val and clean_val != "/":
                        full_path_url = urllib.parse.urljoin(self.origin, clean_val)
                        # Remove wildcard patterns for clean tree insertion
                        clean_url = full_path_url.replace("*", "").replace("$", "")
                        self.robots_paths.add(clean_url)
                        self.discovered_urls.add((clean_url, "robots.txt"))

        return sitemaps_found

    def discover_sitemaps(self, extra_sitemaps: Optional[List[str]] = None) -> Set[str]:
        """
        Recursively parses sitemap.xml, sitemap_index.xml and any discovered sitemap URLs.
        """
        targets = set(extra_sitemaps or [])
        targets.update(self.sitemap_urls)
        # Default sitemap candidates if none found yet
        if not targets:
            targets.add(urllib.parse.urljoin(self.origin, "/sitemap.xml"))
            targets.add(urllib.parse.urljoin(self.origin, "/sitemap_index.xml"))

        visited_sitemaps = set()
        sitemap_queue = list(targets)
        discovered_from_sitemaps = set()

        while sitemap_queue:
            sm_url = sitemap_queue.pop(0)
            if sm_url in visited_sitemaps:
                continue
            visited_sitemaps.add(sm_url)

            res = self._fetch(sm_url)
            if not res:
                continue

            data, _ = res
            try:
                # Parse XML
                root = ET.fromstring(data)
            except Exception:
                continue

            # Strip XML namespace if present
            tag = root.tag.split("}")[-1] if "}" in root.tag else root.tag

            if tag == "sitemapindex":
                # Nested sitemaps
                for elem in root.iter():
                    elem_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
                    if elem_tag == "loc" and elem.text:
                        sub_sm = elem.text.strip()
                        if sub_sm not in visited_sitemaps:
                            sitemap_queue.append(sub_sm)

            elif tag == "urlset":
                # Standard sitemap URLs
                for elem in root.iter():
                    elem_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
                    if elem_tag == "loc" and elem.text:
                        u = elem.text.strip()
                        norm = normalize_url(u)
                        discovered_from_sitemaps.add(norm)
                        self.discovered_urls.add((norm, "sitemap"))

        return discovered_from_sitemaps


# ---------------------------------------------------------------------------
# Active Recursive Web Crawler
# ---------------------------------------------------------------------------

class CrawlResult:
    """Stores the outcome of crawling a specific URL."""
    def __init__(self, url: str, status_code: Optional[int] = None, content_type: Optional[str] = None, error: Optional[str] = None):
        self.url = url
        self.status_code = status_code
        self.content_type = content_type
        self.error = error
        self.links: Set[str] = set()
        self.assets: Set[str] = set()


class WebCrawler:
    """Multi-threaded recursive crawler for exploring domain hierarchy."""

    def __init__(
        self,
        start_url: str,
        max_depth: int = DEFAULT_MAX_DEPTH,
        max_pages: int = DEFAULT_MAX_PAGES,
        delay: float = DEFAULT_DELAY,
        num_threads: int = DEFAULT_THREADS,
        include_assets: bool = False,
        include_subdomains: bool = False,
        include_query: bool = False,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: int = DEFAULT_TIMEOUT,
        verbose: bool = False,
        insecure_ssl: bool = False
    ):
        self.start_url = normalize_url(start_url, include_query=include_query)
        self.parsed_start = urllib.parse.urlparse(self.start_url)
        self.base_netloc = self.parsed_start.netloc
        self.max_depth = max_depth
        self.max_pages = max_pages
        self.delay = delay
        self.num_threads = max(1, num_threads)
        self.include_assets = include_assets
        self.include_subdomains = include_subdomains
        self.include_query = include_query
        self.user_agent = user_agent
        self.timeout = timeout
        self.verbose = verbose

        if insecure_ssl:
            self.ssl_context = ssl._create_unverified_context()
        else:
            self.ssl_context = ssl.create_default_context()

        # State & Thread Safety
        self.lock = threading.Lock()
        self.visited_urls: Set[str] = set()
        self.results: Dict[str, CrawlResult] = {}
        self.pages_crawled_count = 0
        self.stop_requested = False

    def is_in_scope(self, url: str) -> bool:
        """Determines if a target URL is in crawl scope."""
        try:
            p = urllib.parse.urlparse(url)
        except Exception:
            return False
        if p.scheme not in ("http", "https"):
            return False
        return is_same_domain(self.base_netloc, p.netloc, self.include_subdomains)

    def _fetch_and_parse(self, url: str) -> CrawlResult:
        """Fetches a URL and extracts links and assets."""
        if self.delay > 0:
            time.sleep(self.delay)

        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Encoding": "gzip, deflate"
            }
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl_context) as resp:
                status_code = resp.status
                headers = {k.lower(): v for k, v in resp.headers.items()}
                content_type = headers.get("content-type", "").split(";")[0].strip()

                result = CrawlResult(url, status_code=status_code, content_type=content_type)

                # Only parse HTML content
                if "text/html" in content_type or "application/xhtml+xml" in content_type or not content_type:
                    raw_data = resp.read(5 * 1024 * 1024)  # Limit 5MB
                    if headers.get("content-encoding") == "gzip" or raw_data[:2] == b"\x1f\x8b":
                        try:
                            raw_data = gzip.decompress(raw_data)
                        except Exception:
                            pass

                    encoding = "utf-8"
                    ct_header = resp.headers.get("content-type", "")
                    if "charset=" in ct_header.lower():
                        encoding = ct_header.lower().split("charset=")[-1].split(";")[0].strip()

                    try:
                        html_text = raw_data.decode(encoding, errors="ignore")
                    except Exception:
                        html_text = raw_data.decode("utf-8", errors="ignore")

                    parser = LinkAndAssetExtractor(url, include_assets=self.include_assets)
                    try:
                        parser.feed(html_text)
                    except Exception:
                        pass

                    result.links = parser.links
                    result.assets = parser.assets

                return result

        except urllib.error.HTTPError as e:
            return CrawlResult(url, status_code=e.code, error=str(e))
        except Exception as e:
            return CrawlResult(url, error=str(e))

    def run(self, initial_seeds: Optional[Set[str]] = None) -> Dict[str, CrawlResult]:
        """
        Executes the recursive BFS crawl using a thread pool executor.
        """
        current_queue: List[Tuple[str, int]] = [(self.start_url, 0)]
        if initial_seeds:
            for seed in initial_seeds:
                norm_seed = normalize_url(seed, include_query=self.include_query)
                if self.is_in_scope(norm_seed) and norm_seed != self.start_url:
                    current_queue.append((norm_seed, 1))

        while current_queue and not self.stop_requested:
            # Filter unvisited items from the queue
            batch: List[Tuple[str, int]] = []
            with self.lock:
                while current_queue:
                    url, depth = current_queue.pop(0)
                    norm_url = normalize_url(url, include_query=self.include_query)
                    if norm_url not in self.visited_urls:
                        self.visited_urls.add(norm_url)
                        batch.append((norm_url, depth))
                        if self.max_pages > 0 and (self.pages_crawled_count + len(batch)) >= self.max_pages:
                            break

            if not batch:
                break

            next_depth_candidates: List[Tuple[str, int]] = []

            # Execute batch concurrently
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.num_threads) as executor:
                future_to_item = {
                    executor.submit(self._fetch_and_parse, url): (url, depth)
                    for url, depth in batch
                }

                for future in concurrent.futures.as_completed(future_to_item):
                    url, depth = future_to_item[future]
                    with self.lock:
                        self.pages_crawled_count += 1

                    try:
                        res = future.result()
                    except Exception as e:
                        res = CrawlResult(url, error=str(e))

                    with self.lock:
                        self.results[url] = res

                    if self.verbose:
                        status_str = f"[{res.status_code}]" if res.status_code else "[ERR]"
                        print(f"  {status_str} (Depth {depth}) {url}", file=sys.stderr)

                    # Discover links for next depth if within max_depth
                    if depth < self.max_depth:
                        for next_url in res.links:
                            norm_next = normalize_url(next_url, include_query=self.include_query)
                            if self.is_in_scope(norm_next):
                                with self.lock:
                                    if norm_next not in self.visited_urls:
                                        next_depth_candidates.append((norm_next, depth + 1))

                    # Process assets
                    if self.include_assets:
                        for asset_url in res.assets:
                            norm_asset = normalize_url(asset_url, include_query=self.include_query)
                            if self.is_in_scope(norm_asset):
                                with self.lock:
                                    if norm_asset not in self.results:
                                        self.results[norm_asset] = CrawlResult(
                                            norm_asset,
                                            status_code=200,
                                            content_type=classify_url_type(norm_asset)
                                        )

            # Check if max pages reached
            if self.max_pages > 0 and self.pages_crawled_count >= self.max_pages:
                break

            current_queue.extend(next_depth_candidates)

        return self.results


# ---------------------------------------------------------------------------
# Exporters & Renderers
# ---------------------------------------------------------------------------

class TreeRenderer:
    """Base class and common utilities for tree renderers."""

    @staticmethod
    def format_node_badge(node: TreeNode, use_color: bool = True) -> str:
        """Formats a status/type badge for console tree output."""
        badges = []
        if node.status_code:
            code = node.status_code
            code_str = f"[{code}]"
            if use_color:
                if 200 <= code < 300:
                    badges.append(f"{COLOR_GREEN}{code_str}{COLOR_RESET}")
                elif 300 <= code < 400:
                    badges.append(f"{COLOR_CYAN}{code_str}{COLOR_RESET}")
                elif 400 <= code < 500:
                    badges.append(f"{COLOR_YELLOW}{code_str}{COLOR_RESET}")
                else:
                    badges.append(f"{COLOR_RED}{code_str}{COLOR_RESET}")
            else:
                badges.append(code_str)

        if node.node_type == "asset":
            badge = "[ASSET]"
            badges.append(f"{COLOR_DIM}{badge}{COLOR_RESET}" if use_color else badge)
        elif "sitemap" in node.sources and not node.status_code:
            badge = "[SITEMAP]"
            badges.append(f"{COLOR_BLUE}{badge}{COLOR_RESET}" if use_color else badge)
        elif "robots.txt" in node.sources and not node.status_code:
            badge = "[ROBOTS]"
            badges.append(f"{COLOR_MAGENTA}{badge}{COLOR_RESET}" if use_color else badge)

        return (" " + " ".join(badges)) if badges else ""


class ConsoleRenderer(TreeRenderer):
    """Renders the directory tree to the terminal with Unicode glyphs."""

    def __init__(self, use_color: bool = True):
        self.use_color = use_color and supports_color()

    def render(self, tree: TrieTree) -> str:
        lines: List[str] = []
        root = tree.root

        root_name = root.name
        if self.use_color:
            root_name = f"{COLOR_BOLD}{COLOR_CYAN}{root_name}/{COLOR_RESET}"
        else:
            root_name = f"{root_name}/"
        lines.append(root_name)

        def _render_node(node: TreeNode, prefix: str):
            children = sorted(
                node.children.values(),
                key=lambda c: (not c.is_directory, c.name.lower())
            )
            total_children = len(children)

            for idx, child in enumerate(children):
                is_last = (idx == total_children - 1)
                connector = "└── " if is_last else "├── "
                child_prefix = prefix + ("    " if is_last else "│   ")

                # Format name
                name_display = child.name
                if child.is_directory:
                    name_display += "/"
                    if self.use_color:
                        name_display = f"{COLOR_BOLD}{COLOR_BLUE}{name_display}{COLOR_RESET}"
                elif child.node_type == "asset":
                    if self.use_color:
                        name_display = f"{COLOR_DIM}{name_display}{COLOR_RESET}"
                else:
                    if self.use_color:
                        name_display = f"{COLOR_RESET}{name_display}"

                badge = self.format_node_badge(child, use_color=self.use_color)
                lines.append(f"{prefix}{connector}{name_display}{badge}")

                _render_node(child, child_prefix)

        _render_node(root, "")
        return "\n".join(lines)


class MarkdownRenderer(TreeRenderer):
    """Renders the directory tree to Markdown format."""

    def render(self, tree: TrieTree, metadata: Optional[Dict[str, Any]] = None) -> str:
        stats = tree.get_stats()
        meta = metadata or {}
        lines: List[str] = [
            "# Web Directory Tree Report",
            "",
            f"**Target URL:** `{tree.root_url}`  ",
            f"**Generated:** {meta.get('timestamp', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}  ",
            f"**Total URLs Discovered:** {stats['total_urls']} | **Pages:** {stats['pages']} | **Directories:** {stats['directories']} | **Assets:** {stats['assets']}  ",
            "",
            "## Directory Hierarchy",
            "",
            "```text"
        ]

        # Use console renderer without colors inside the code block
        console_txt = ConsoleRenderer(use_color=False).render(tree)
        lines.append(console_txt)
        lines.append("```")
        lines.append("")

        # Summary Table
        lines.extend([
            "## Scan Statistics",
            "",
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| Total Nodes | {stats['total_nodes']} |",
            f"| Total Reachable URLs | {stats['total_urls']} |",
            f"| Directories | {stats['directories']} |",
            f"| HTML Pages | {stats['pages']} |",
            f"| Assets (CSS/JS/Images) | {stats['assets']} |",
            f"| Errors / 4xx / 5xx | {stats['errors']} |",
            f"| Maximum Depth | {stats['max_depth']} |",
            ""
        ])

        if stats["status_codes"]:
            lines.extend([
                "### HTTP Status Breakdown",
                "",
                "| Status Code | Count |",
                "| :--- | :--- |"
            ])
            for code, count in sorted(stats["status_codes"].items()):
                lines.append(f"| HTTP {code} | {count} |")
            lines.append("")

        return "\n".join(lines)


class JsonRenderer:
    """Renders the directory tree to a structured JSON object."""

    def render(self, tree: TrieTree, metadata: Optional[Dict[str, Any]] = None) -> str:
        meta = metadata or {}
        stats = tree.get_stats()
        data = {
            "meta": {
                "target_url": tree.root_url,
                "timestamp": meta.get("timestamp", datetime.datetime.now().isoformat()),
                "duration_seconds": meta.get("duration", 0),
                "options": meta.get("options", {})
            },
            "stats": stats,
            "tree": tree.root.to_dict()
        }
        return json.dumps(data, indent=2, ensure_ascii=False)


class HtmlRenderer:
    """Renders an interactive, self-contained, searchable HTML report."""

    def render(self, tree: TrieTree, metadata: Optional[Dict[str, Any]] = None) -> str:
        meta = metadata or {}
        stats = tree.get_stats()
        tree_dict = tree.root.to_dict()
        tree_json = json.dumps(tree_dict, ensure_ascii=False)
        stats_json = json.dumps(stats, ensure_ascii=False)
        target_url = html.escape(tree.root_url)
        timestamp = html.escape(str(meta.get("timestamp", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))))

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Spider-Tree: {target_url}</title>
  <style>
    :root {{
      --bg: #0f172a;
      --card-bg: #1e293b;
      --card-border: #334155;
      --text: #f8fafc;
      --text-muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0284c7;
      --dir: #60a5fa;
      --page: #34d399;
      --asset: #a78bfa;
      --error: #f87171;
      --badge-bg: #334155;
      --tree-line: #475569;
    }}
    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      background-color: var(--bg);
      color: var(--text);
      line-height: 1.5;
      padding: 24px;
    }}
    .container {{
      max-width: 1280px;
      margin: 0 auto;
    }}
    header {{
      margin-bottom: 24px;
      border-bottom: 1px solid var(--card-border);
      padding-bottom: 16px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      flex-wrap: wrap;
      gap: 16px;
    }}
    h1 {{
      font-size: 1.75rem;
      font-weight: 700;
      color: var(--text);
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    h1 span {{
      color: var(--accent);
    }}
    .subtitle {{
      color: var(--text-muted);
      font-size: 0.9rem;
      margin-top: 4px;
    }}
    .stats-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 16px;
      margin-bottom: 24px;
    }}
    .stat-card {{
      background-color: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 8px;
      padding: 16px;
      text-align: center;
    }}
    .stat-val {{
      font-size: 1.8rem;
      font-weight: 700;
      color: var(--accent);
    }}
    .stat-label {{
      font-size: 0.85rem;
      color: var(--text-muted);
      text-transform: uppercase;
      letter-spacing: 0.5px;
      margin-top: 4px;
    }}
    .controls {{
      display: flex;
      gap: 12px;
      margin-bottom: 16px;
      flex-wrap: wrap;
      align-items: center;
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      padding: 12px 16px;
      border-radius: 8px;
    }}
    .search-box {{
      flex: 1;
      min-width: 240px;
      position: relative;
    }}
    .search-box input {{
      width: 100%;
      padding: 8px 12px;
      background: #0f172a;
      border: 1px solid var(--card-border);
      border-radius: 6px;
      color: var(--text);
      font-size: 0.95rem;
    }}
    .search-box input:focus {{
      outline: none;
      border-color: var(--accent);
    }}
    .btn {{
      background-color: var(--card-border);
      color: var(--text);
      border: none;
      padding: 8px 14px;
      border-radius: 6px;
      font-size: 0.85rem;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s;
    }}
    .btn:hover {{
      background-color: var(--accent);
      color: #0f172a;
    }}
    .filter-group {{
      display: flex;
      gap: 6px;
    }}
    .filter-btn {{
      background: #0f172a;
      border: 1px solid var(--card-border);
      color: var(--text-muted);
      padding: 6px 12px;
      border-radius: 6px;
      font-size: 0.8rem;
      cursor: pointer;
    }}
    .filter-btn.active {{
      background: var(--accent);
      color: #0f172a;
      border-color: var(--accent);
      font-weight: 600;
    }}
    .tree-card {{
      background-color: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 8px;
      padding: 20px;
      overflow-x: auto;
    }}
    .tree-view ul {{
      list-style: none;
      padding-left: 20px;
      position: relative;
    }}
    .tree-view > ul {{
      padding-left: 0;
    }}
    .tree-view ul::before {{
      content: "";
      position: absolute;
      left: 7px;
      top: 0;
      bottom: 12px;
      width: 1px;
      background-color: var(--tree-line);
    }}
    .tree-view > ul::before {{
      display: none;
    }}
    .tree-node {{
      position: relative;
      margin: 4px 0;
    }}
    .tree-node::before {{
      content: "";
      position: absolute;
      left: -13px;
      top: 14px;
      width: 12px;
      height: 1px;
      background-color: var(--tree-line);
    }}
    .tree-view > ul > .tree-node::before {{
      display: none;
    }}
    .node-content {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 4px 8px;
      border-radius: 6px;
      cursor: pointer;
      user-select: none;
      font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
      font-size: 0.9rem;
    }}
    .node-content:hover {{
      background-color: rgba(255, 255, 255, 0.05);
    }}
    .toggle-icon {{
      width: 16px;
      height: 16px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 0.75rem;
      transition: transform 0.15s;
    }}
    .node-collapsed > .node-content .toggle-icon {{
      transform: rotate(-90deg);
    }}
    .node-collapsed > ul {{
      display: none;
    }}
    .type-dir {{ color: var(--dir); font-weight: 600; }}
    .type-page {{ color: var(--page); }}
    .type-asset {{ color: var(--asset); }}
    .type-error {{ color: var(--error); }}
    .badge {{
      font-size: 0.7rem;
      padding: 2px 6px;
      border-radius: 4px;
      background-color: var(--badge-bg);
      color: var(--text-muted);
      font-family: inherit;
    }}
    .badge-200 {{ background-color: rgba(52, 211, 153, 0.15); color: #34d399; }}
    .badge-300 {{ background-color: rgba(56, 189, 248, 0.15); color: #38bdf8; }}
    .badge-400, .badge-500 {{ background-color: rgba(248, 113, 113, 0.15); color: #f87171; }}
    .url-link {{
      color: var(--text-muted);
      text-decoration: none;
      margin-left: 6px;
      opacity: 0.4;
      transition: opacity 0.15s;
    }}
    .url-link:hover {{
      opacity: 1;
      color: var(--accent);
    }}
    .hidden {{ display: none !important; }}
    .highlight {{ background-color: rgba(253, 224, 71, 0.25); border-radius: 2px; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1><span>Spider-Tree</span> Report</h1>
        <div class="subtitle">Target: <strong>{target_url}</strong> &bull; Scanned at: {timestamp}</div>
      </div>
    </header>

    <div class="stats-grid">
      <div class="stat-card">
        <div class="stat-val" id="stat-total">{stats['total_urls']}</div>
        <div class="stat-label">Total Reachable URLs</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: var(--dir);">{stats['directories']}</div>
        <div class="stat-label">Directories</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: var(--page);">{stats['pages']}</div>
        <div class="stat-label">HTML Pages</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: var(--asset);">{stats['assets']}</div>
        <div class="stat-label">Assets & Resources</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: var(--error);">{stats['errors']}</div>
        <div class="stat-label">Errors / 4xx / 5xx</div>
      </div>
      <div class="stat-card">
        <div class="stat-val">{stats['max_depth']}</div>
        <div class="stat-label">Max Depth</div>
      </div>
    </div>

    <div class="controls">
      <div class="search-box">
        <input type="text" id="search-input" placeholder="Filter paths (e.g. /blog, .js, api)...">
      </div>
      <div class="filter-group">
        <button class="filter-btn active" data-filter="all">All</button>
        <button class="filter-btn" data-filter="page">Pages</button>
        <button class="filter-btn" data-filter="asset">Assets</button>
        <button class="filter-btn" data-filter="error">Errors</button>
      </div>
      <button class="btn" id="btn-expand-all">Expand All</button>
      <button class="btn" id="btn-collapse-all">Collapse All</button>
    </div>

    <div class="tree-card">
      <div id="tree-container" class="tree-view"></div>
    </div>
  </div>

  <script>
    const treeData = {tree_json};
    let currentFilter = 'all';

    function createTreeHtml(node) {{
      const isDir = node.is_directory || (node.children && node.children.length > 0);
      const li = document.createElement('li');
      li.className = 'tree-node';
      li.dataset.type = node.node_type || (isDir ? 'dir' : 'page');
      li.dataset.path = node.path || '';
      li.dataset.name = node.name || '';
      if (node.status_code && node.status_code >= 400) li.dataset.type = 'error';

      const content = document.createElement('div');
      content.className = 'node-content';

      // Toggle icon
      const icon = document.createElement('span');
      icon.className = 'toggle-icon';
      icon.innerHTML = isDir ? '▼' : '•';
      content.appendChild(icon);

      // Name
      const nameSpan = document.createElement('span');
      const typeClass = isDir ? 'type-dir' : (node.node_type === 'asset' ? 'type-asset' : (node.status_code >= 400 ? 'type-error' : 'type-page'));
      nameSpan.className = typeClass;
      nameSpan.textContent = node.name + (isDir ? '/' : '');
      content.appendChild(nameSpan);

      // Badges
      if (node.status_code) {{
        const b = document.createElement('span');
        b.className = 'badge';
        if (node.status_code >= 200 && node.status_code < 300) b.classList.add('badge-200');
        else if (node.status_code >= 300 && node.status_code < 400) b.classList.add('badge-300');
        else b.classList.add('badge-400');
        b.textContent = node.status_code;
        content.appendChild(b);
      }}

      if (node.sources && node.sources.includes('sitemap') && !node.status_code) {{
        const b = document.createElement('span');
        b.className = 'badge';
        b.textContent = 'sitemap';
        content.appendChild(b);
      }}

      if (node.full_url) {{
        const link = document.createElement('a');
        link.className = 'url-link';
        link.href = node.full_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.title = 'Open link';
        link.textContent = '↗';
        content.appendChild(link);
      }}

      li.appendChild(content);

      if (isDir && node.children && node.children.length > 0) {{
        const ul = document.createElement('ul');
        node.children.forEach(child => {{
          ul.appendChild(createTreeHtml(child));
        }});
        li.appendChild(ul);

        content.addEventListener('click', (e) => {{
          if (e.target.tagName === 'A') return;
          li.classList.toggle('node-collapsed');
        }});
      }}

      return li;
    }}

    const container = document.getElementById('tree-container');
    const rootUl = document.createElement('ul');
    rootUl.appendChild(createTreeHtml(treeData));
    container.appendChild(rootUl);

    // Expand / Collapse
    document.getElementById('btn-expand-all').addEventListener('click', () => {{
      document.querySelectorAll('.tree-node').forEach(el => el.classList.remove('node-collapsed'));
    }});

    document.getElementById('btn-collapse-all').addEventListener('click', () => {{
      document.querySelectorAll('.tree-node').forEach((el, idx) => {{
        if (idx !== 0) el.classList.add('node-collapsed');
      }});
    }});

    // Filters
    document.querySelectorAll('.filter-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentFilter = btn.dataset.filter;
        applyFilters();
      }});
    }});

    // Search
    const searchInput = document.getElementById('search-input');
    searchInput.addEventListener('input', () => applyFilters());

    function applyFilters() {{
      const query = searchInput.value.toLowerCase().trim();
      const nodes = document.querySelectorAll('.tree-node');

      if (!query && currentFilter === 'all') {{
        nodes.forEach(n => {{
          n.classList.remove('hidden');
          const txtSpan = n.querySelector('.node-content > span:nth-child(2)');
          if (txtSpan && txtSpan.dataset.origText) {{
            txtSpan.textContent = txtSpan.dataset.origText;
          }}
        }});
        return;
      }}

      nodes.forEach(n => {{
        const name = (n.dataset.name || '').toLowerCase();
        const path = (n.dataset.path || '').toLowerCase();
        const type = n.dataset.type || '';
        
        let matchesQuery = !query || name.includes(query) || path.includes(query);
        let matchesFilter = currentFilter === 'all' || 
          (currentFilter === 'page' && type === 'page') ||
          (currentFilter === 'asset' && type === 'asset') ||
          (currentFilter === 'error' && type === 'error');

        if (matchesQuery && matchesFilter) {{
          n.classList.remove('hidden');
          // Expand parents so matching node is visible
          let parent = n.parentElement;
          while (parent && parent !== container) {{
            if (parent.classList && parent.classList.contains('tree-node')) {{
              parent.classList.remove('node-collapsed', 'hidden');
            }}
            parent = parent.parentElement;
          }}
        }} else {{
          // If it is a directory with visible children, keep it visible
          const hasVisibleChild = n.querySelector('.tree-node:not(.hidden)');
          if (hasVisibleChild) {{
            n.classList.remove('hidden');
          }} else {{
            n.classList.add('hidden');
          }}
        }}
      }});
    }}
  </script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Main Orchestrator / Pipeline
# ---------------------------------------------------------------------------

def run_spider_tree(
    target_url: str,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_pages: int = DEFAULT_MAX_PAGES,
    delay: float = DEFAULT_DELAY,
    num_threads: int = DEFAULT_THREADS,
    include_assets: bool = False,
    no_sitemap: bool = False,
    include_subdomains: bool = False,
    include_query: bool = False,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: int = DEFAULT_TIMEOUT,
    verbose: bool = False,
    quiet: bool = False,
    output_path: Optional[str] = None,
    no_color: bool = False
) -> TrieTree:
    """
    Executes the full Spider-Tree discovery, crawl, trie construction, and export pipeline.
    """
    start_time = time.time()
    
    # Ensure scheme
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url

    parsed_target = urllib.parse.urlparse(target_url)
    root_name = parsed_target.netloc

    if not quiet:
        print(f"{COLOR_BOLD}{COLOR_CYAN}Spider Tree - Web Directory Tree Generator{COLOR_RESET}" if not no_color and supports_color() else "Spider Tree - Web Directory Tree Generator")
        print(f"[*] Target URL : {target_url}")
        print(f"[*] Max Depth  : {max_depth} | Max Pages: {max_pages} | Concurrency: {num_threads} threads")
        print(f"[*] Assets     : {'Enabled' if include_assets else 'Disabled'}")
        print(f"[*] Discovery  : {'Crawler Only' if no_sitemap else 'Passive (Robots/Sitemap) + Active Crawler'}\n")

    trie = TrieTree(root_name, target_url)
    discovered_seeds: Set[str] = set()

    # Phase 1: Passive Discovery
    if not no_sitemap:
        if not quiet:
            print("[1/3] Running passive discovery (robots.txt & sitemaps)...", file=sys.stderr)
        passive = PassiveDiscovery(target_url, user_agent=user_agent, timeout=timeout)
        try:
            passive.discover_robots()
            passive.discover_sitemaps()

            for u, src in passive.discovered_urls:
                discovered_seeds.add(u)
                node_type = classify_url_type(u)
                if not include_assets and node_type == "asset":
                    continue
                trie.insert(u, node_type=node_type, source=src)

            if not quiet:
                print(f"      Found {len(passive.discovered_urls)} candidate URLs from passive discovery.", file=sys.stderr)
        except Exception as e:
            if verbose:
                print(f"      [!] Passive discovery warning: {e}", file=sys.stderr)

    # Phase 2: Active Recursive Crawler
    if not quiet:
        print(f"[2/3] Crawling target website (max depth: {max_depth})...", file=sys.stderr)

    crawler = WebCrawler(
        start_url=target_url,
        max_depth=max_depth,
        max_pages=max_pages,
        delay=delay,
        num_threads=num_threads,
        include_assets=include_assets,
        include_subdomains=include_subdomains,
        include_query=include_query,
        user_agent=user_agent,
        timeout=timeout,
        verbose=verbose
    )

    try:
        crawl_results = crawler.run(initial_seeds=discovered_seeds)
    except KeyboardInterrupt:
        print("\n[!] Crawl interrupted by user. Generating tree from discovered URLs so far...", file=sys.stderr)
        crawl_results = crawler.results

    # Populate Trie with crawl results
    for url, res in crawl_results.items():
        node_type = classify_url_type(url, res.content_type)
        if not include_assets and node_type == "asset":
            continue
        trie.insert(
            url=url,
            node_type=node_type,
            status_code=res.status_code,
            content_type=res.content_type,
            source="crawler"
        )

    duration = round(time.time() - start_time, 2)
    stats = trie.get_stats()

    if not quiet:
        print(f"[3/3] Directory tree construction complete in {duration}s.\n", file=sys.stderr)

    # Output rendering
    meta = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration": duration,
        "options": {
            "max_depth": max_depth,
            "max_pages": max_pages,
            "include_assets": include_assets,
            "include_subdomains": include_subdomains
        }
    }

    # Console display if not quiet
    if not quiet:
        console_out = ConsoleRenderer(use_color=not no_color).render(trie)
        print(console_out)
        print("\n" + "=" * 60)
        print(f"Summary: {stats['total_urls']} reachable URLs | {stats['pages']} pages | {stats['directories']} dirs | {stats['assets']} assets | {duration}s")
        print("=" * 60)

    # Save to file if requested
    if output_path:
        ext = os.path.splitext(output_path)[-1].lower()
        if ext == ".json":
            content = JsonRenderer().render(trie, meta)
        elif ext == ".html" or ext == ".htm":
            content = HtmlRenderer().render(trie, meta)
        elif ext == ".md":
            content = MarkdownRenderer().render(trie, meta)
        else:  # Default to plain text tree
            content = MarkdownRenderer().render(trie, meta)

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
        if not quiet:
            print(f"\n[+] Exported tree successfully to: {output_path}")

    return trie


# ---------------------------------------------------------------------------
# CLI Argument Parser
# ---------------------------------------------------------------------------

def parse_args(args: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="directory_tree.py",
        description="Spider Tree: Web Directory Tree Generator (Passive discovery + Active Crawler + Multi-format Exporter)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python directory_tree.py https://example.com
  python directory_tree.py https://example.com -d 4 -m 200 -o report.html
  python directory_tree.py https://example.com -a -o tree.json
  python directory_tree.py https://example.com --no-sitemap -t 10 -o tree.md
        """
    )

    parser.add_argument(
        "url",
        nargs="?",
        default=None,
        help="Target website URL (e.g. https://example.com). If omitted, opens the graphical interface."
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch the Spider Tree Graphical User Interface (GUI)"
    )
    parser.add_argument(
        "-d", "--max-depth",
        type=int,
        default=DEFAULT_MAX_DEPTH,
        help=f"Maximum crawl recursion depth (default: {DEFAULT_MAX_DEPTH})"
    )
    parser.add_argument(
        "-m", "--max-pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help=f"Maximum pages to crawl, 0 for unlimited (default: {DEFAULT_MAX_PAGES})"
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"Delay between crawl requests in seconds (default: {DEFAULT_DELAY})"
    )
    parser.add_argument(
        "-t", "--threads",
        type=int,
        default=DEFAULT_THREADS,
        help=f"Number of concurrent crawler threads (default: {DEFAULT_THREADS})"
    )
    parser.add_argument(
        "-a", "--include-assets",
        action="store_true",
        help="Include CSS, JS, images, fonts, and static assets in tree"
    )
    parser.add_argument(
        "--no-sitemap",
        action="store_true",
        help="Disable passive robots.txt and sitemap.xml discovery"
    )
    parser.add_argument(
        "--include-subdomains",
        action="store_true",
        help="Include subdomains under the same main domain in scope"
    )
    parser.add_argument(
        "--include-query",
        action="store_true",
        help="Keep query parameters in URL normalization"
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        default=None,
        help="Save directory tree to file (.txt, .md, .json, .html)"
    )
    parser.add_argument(
        "--user-agent",
        type=str,
        default=DEFAULT_USER_AGENT,
        help="Custom HTTP User-Agent header"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"HTTP request timeout in seconds (default: {DEFAULT_TIMEOUT})"
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colored console output"
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose crawling output"
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress console output, only write to output file"
    )

    return parser.parse_args(args)


def main():
    args = parse_args()
    
    # If no URL is provided or --gui flag is present, open GUI
    if args.gui or not args.url:
        try:
            from gui import start_gui
            start_gui()
            return
        except ImportError as e:
            if args.gui:
                print(f"[!] Errore nel caricamento della GUI: {e}", file=sys.stderr)
                sys.exit(1)
            # If GUI cannot be loaded and no args were given, show help
            parse_args(["--help"])
            return

    try:
        run_spider_tree(
            target_url=args.url,
            max_depth=args.max_depth,
            max_pages=args.max_pages,
            delay=args.delay,
            num_threads=args.threads,
            include_assets=args.include_assets,
            no_sitemap=args.no_sitemap,
            include_subdomains=args.include_subdomains,
            include_query=args.include_query,
            user_agent=args.user_agent,
            timeout=args.timeout,
            verbose=args.verbose,
            quiet=args.quiet,
            output_path=args.output,
            no_color=args.no_color
        )
    except Exception as e:
        print(f"\n[!] Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
