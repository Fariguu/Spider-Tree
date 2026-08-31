#!/usr/bin/env python3
"""
Test Suite for Spider Tree
"""

import http.server
import json
import os
import sys
import threading
import unittest
from urllib.parse import urlparse

# Add src to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from directory_tree import (
    normalize_url,
    is_same_domain,
    is_ignored_resource,
    WebPageLinkExtractor,
    TrieTree,
    ConsoleRenderer,
    MarkdownRenderer,
    JsonRenderer,
    HtmlRenderer,
    run_spider_tree
)


class TestSpiderTreeCore(unittest.TestCase):

    def test_normalize_url(self):
        self.assertEqual(normalize_url("https://example.com/blog#section"), "https://example.com/blog")
        self.assertEqual(normalize_url("https://example.com:443/about"), "https://example.com/about")
        self.assertEqual(normalize_url("https://example.com/a//b/../c/"), "https://example.com/a/c/")

    def test_ignored_resource(self):
        self.assertTrue(is_ignored_resource("https://example.com/image.png"))
        self.assertTrue(is_ignored_resource("https://example.com/style.css"))
        self.assertTrue(is_ignored_resource("https://example.com/script.js"))
        self.assertTrue(is_ignored_resource("https://example.com/video.mp4"))
        self.assertFalse(is_ignored_resource("https://example.com/about"))
        self.assertFalse(is_ignored_resource("https://example.com/contact.html"))
        self.assertFalse(is_ignored_resource("https://example.com/blog/"))

    def test_html_link_extractor(self):
        html_doc = """
        <html><body>
            <a href="/about">About Us</a>
            <a href="/logo.png">Logo</a>
            <a href="https://example.com/contact.php">Contact</a>
        </body></html>
        """
        parser = WebPageLinkExtractor("https://example.com/index.html")
        parser.feed(html_doc)
        self.assertIn("https://example.com/about", parser.links)
        self.assertIn("https://example.com/contact.php", parser.links)
        # Ignored static image
        self.assertNotIn("https://example.com/logo.png", parser.links)

    def test_trie_construction(self):
        trie = TrieTree("example.com", "https://example.com")
        trie.insert("https://example.com/blog/2026/guida.html", status_code=200)
        trie.insert("https://example.com/chi-siamo", status_code=200)

        stats = trie.get_stats()
        self.assertEqual(stats["total_pages"], 2)
        self.assertGreaterEqual(stats["directories"], 2)

    def test_gui_module_importable(self):
        import gui
        self.assertTrue(hasattr(gui, "SpiderTreeWizard"))
        self.assertTrue(hasattr(gui, "start_gui"))


if __name__ == "__main__":
    unittest.main()
