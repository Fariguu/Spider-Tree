#!/usr/bin/env python3
"""
Test Suite for Spider-Tree (directory_tree.py)
"""

import http.server
import json
import os
import sys
import threading
import unittest
from urllib.parse import urlparse

# Add parent directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from directory_tree import (
    normalize_url,
    is_same_domain,
    classify_url_type,
    LinkAndAssetExtractor,
    TrieTree,
    TreeNode,
    ConsoleRenderer,
    MarkdownRenderer,
    JsonRenderer,
    HtmlRenderer,
    PassiveDiscovery,
    WebCrawler,
    run_spider_tree
)


class TestURLUtilities(unittest.TestCase):

    def test_normalize_url(self):
        # Basic fragment removal
        self.assertEqual(
            normalize_url("https://example.com/blog#section1"),
            "https://example.com/blog"
        )
        # Port removal
        self.assertEqual(
            normalize_url("https://example.com:443/about"),
            "https://example.com/about"
        )
        self.assertEqual(
            normalize_url("http://example.com:80/about"),
            "http://example.com/about"
        )
        # Slashes and dot segments
        self.assertEqual(
            normalize_url("https://example.com/a//b/../c/"),
            "https://example.com/a/c/"
        )
        # Query stripping
        self.assertEqual(
            normalize_url("https://example.com/search?q=python", include_query=False),
            "https://example.com/search"
        )
        self.assertEqual(
            normalize_url("https://example.com/search?q=python", include_query=True),
            "https://example.com/search?q=python"
        )

    def test_is_same_domain(self):
        self.assertTrue(is_same_domain("example.com", "example.com"))
        self.assertTrue(is_same_domain("www.example.com", "example.com"))
        self.assertTrue(is_same_domain("example.com", "www.example.com"))
        self.assertFalse(is_same_domain("example.com", "other.com"))

        # Subdomains
        self.assertTrue(is_same_domain("example.com", "blog.example.com", include_subdomains=True))
        self.assertFalse(is_same_domain("example.com", "blog.example.com", include_subdomains=False))

    def test_classify_url_type(self):
        self.assertEqual(classify_url_type("https://example.com/app.js"), "asset")
        self.assertEqual(classify_url_type("https://example.com/style.css"), "asset")
        self.assertEqual(classify_url_type("https://example.com/image.png"), "asset")
        self.assertEqual(classify_url_type("https://example.com/about.html"), "page")
        self.assertEqual(classify_url_type("https://example.com/docs/"), "directory")
        self.assertEqual(classify_url_type("https://example.com/docs"), "page")


class TestHTMLExtractor(unittest.TestCase):

    def test_link_and_asset_extraction(self):
        sample_html = """
        <!DOCTYPE html>
        <html>
        <head>
            <link rel="stylesheet" href="/assets/style.css">
            <script src="/assets/app.js"></script>
        </head>
        <body>
            <a href="/about">About Us</a>
            <a href="https://example.com/contact.html">Contact</a>
            <a href="mailto:info@example.com">Email</a>
            <a href="#top">Anchor</a>
            <img src="/img/logo.png" alt="Logo">
        </body>
        </html>
        """
        parser = LinkAndAssetExtractor("https://example.com/index.html", include_assets=True)
        parser.feed(sample_html)

        self.assertIn("https://example.com/about", parser.links)
        self.assertIn("https://example.com/contact.html", parser.links)
        self.assertNotIn("mailto:info@example.com", parser.links)

        self.assertIn("https://example.com/assets/style.css", parser.assets)
        self.assertIn("https://example.com/assets/app.js", parser.assets)
        self.assertIn("https://example.com/img/logo.png", parser.assets)


class TestTrieTree(unittest.TestCase):

    def test_trie_insertion_and_stats(self):
        trie = TrieTree("example.com", "https://example.com")
        trie.insert("https://example.com/blog/2026/article-1.html", status_code=200, source="crawler")
        trie.insert("https://example.com/blog/2026/article-2.html", status_code=200, source="crawler")
        trie.insert("https://example.com/assets/css/style.css", status_code=200, source="crawler")
        trie.insert("https://example.com/missing-page", status_code=404, source="crawler")

        stats = trie.get_stats()
        self.assertGreaterEqual(stats["total_urls"], 4)
        self.assertGreaterEqual(stats["directories"], 3)  # blog, 2026, assets, css
        self.assertEqual(stats["errors"], 1)  # 404
        self.assertIn("200", stats["status_codes"])
        self.assertIn("404", stats["status_codes"])

    def test_renderers(self):
        trie = TrieTree("example.com", "https://example.com")
        trie.insert("https://example.com/blog/post.html", status_code=200, source="crawler")

        # Console
        console_out = ConsoleRenderer(use_color=False).render(trie)
        self.assertIn("example.com/", console_out)
        self.assertIn("blog/", console_out)
        self.assertIn("post.html", console_out)

        # Markdown
        md_out = MarkdownRenderer().render(trie)
        self.assertIn("# Web Directory Tree Report", md_out)
        self.assertIn("post.html", md_out)

        # JSON
        json_str = JsonRenderer().render(trie)
        json_data = json.loads(json_str)
        self.assertEqual(json_data["meta"]["target_url"], "https://example.com")
        self.assertIn("tree", json_data)

        # HTML
        html_out = HtmlRenderer().render(trie)
        self.assertIn("<!DOCTYPE html>", html_out)
        self.assertIn("Spider-Tree", html_out)


# ---------------------------------------------------------------------------
# Mock HTTP Server for End-to-End Crawler Testing
# ---------------------------------------------------------------------------

class MockServerHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Suppress server logs during test

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/robots.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            body = "User-agent: *\nDisallow: /admin/\nSitemap: /sitemap.xml\n"
            self.wfile.write(body.encode("utf-8"))

        elif path == "/sitemap.xml":
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                <url><loc>http://127.0.0.1:{port}/sitemap-page.html</loc></url>
            </urlset>""".format(port=self.server.server_port)
            self.wfile.write(xml.encode("utf-8"))

        elif path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            html_body = """
            <!DOCTYPE html>
            <html>
            <head><link rel="stylesheet" href="/css/style.css"></head>
            <body>
                <h1>Home</h1>
                <a href="/about/">About</a>
                <a href="/products/item1.html">Item 1</a>
            </body>
            </html>
            """
            self.wfile.write(html_body.encode("utf-8"))

        elif path == "/about/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html><body><h1>About Us</h1><a href='/contact'>Contact</a></body></html>")

        elif path == "/contact":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html><body><h1>Contact</h1></body></html>")

        elif path == "/products/item1.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html><body><h1>Product 1</h1></body></html>")

        elif path == "/sitemap-page.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html><body><h1>Discovered via Sitemap</h1></body></html>")

        elif path == "/css/style.css":
            self.send_response(200)
            self.send_header("Content-Type", "text/css")
            self.end_headers()
            self.wfile.write(b"body { margin: 0; }")

        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")


class TestEndToEndMockServer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.httpd = http.server.HTTPServer(("127.0.0.1", 0), MockServerHandler)
        cls.port = cls.httpd.server_port
        cls.server_thread = threading.Thread(target=cls.httpd.serve_forever)
        cls.server_thread.daemon = True
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_full_pipeline_crawl(self):
        target_url = f"http://127.0.0.1:{self.port}/"
        out_html = os.path.join(os.path.dirname(__file__), "test_report.html")

        trie = run_spider_tree(
            target_url=target_url,
            max_depth=3,
            max_pages=50,
            delay=0.0,
            num_threads=2,
            include_assets=True,
            no_sitemap=False,
            output_path=out_html,
            quiet=True
        )

        stats = trie.get_stats()

        # Check discovered paths
        self.assertGreaterEqual(stats["total_urls"], 4)
        self.assertIn("products", trie.root.children)
        self.assertIn("about", trie.root.children)
        self.assertIn("css", trie.root.children)

        # Check export file was created
        self.assertTrue(os.path.exists(out_html))
        with open(out_html, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("Spider-Tree", content)
            self.assertIn("products", content)

        # Cleanup
        if os.path.exists(out_html):
            os.remove(out_html)


class TestGUIAndCLI(unittest.TestCase):

    def test_cli_parser_defaults(self):
        from directory_tree import parse_args
        args = parse_args([])
        self.assertIsNone(args.url)
        self.assertFalse(args.gui)

        args_with_url = parse_args(["https://example.com", "-d", "4"])
        self.assertEqual(args_with_url.url, "https://example.com")
        self.assertEqual(args_with_url.max_depth, 4)

    def test_gui_module_importable(self):
        import gui
        self.assertTrue(hasattr(gui, "SpiderTreeGUI"))
        self.assertTrue(hasattr(gui, "start_gui"))


if __name__ == "__main__":
    unittest.main()
