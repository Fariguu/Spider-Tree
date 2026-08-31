#!/usr/bin/env python3
"""
Spider-Tree GUI - Graphical User Interface
==========================================
Interfaccia grafica moderna in Python/Tkinter per Spider-Tree.
Permette di inserire il dominio target, selezionare in anticipo il formato di esportazione,
avviare la scansione in background e scaricare/salvare il report finale.
"""

import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Optional
import urllib.parse
import webbrowser

# Import core library functions
from directory_tree import (
    DEFAULT_DELAY,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    DEFAULT_THREADS,
    DEFAULT_USER_AGENT,
    HtmlRenderer,
    JsonRenderer,
    MarkdownRenderer,
    PassiveDiscovery,
    TrieTree,
    WebCrawler,
    classify_url_type,
    normalize_url,
)

# ---------------------------------------------------------------------------
# Styling & Colors (Dark Slate Palette)
# ---------------------------------------------------------------------------
BG_MAIN = "#0f172a"        # Slate 900
BG_CARD = "#1e293b"        # Slate 800
BG_INPUT = "#0f172a"       # Slate 900
BORDER_COLOR = "#334155"   # Slate 700
TEXT_MAIN = "#f8fafc"      # Slate 50
TEXT_MUTED = "#94a3b8"     # Slate 400
ACCENT_BLUE = "#38bdf8"    # Sky 400
ACCENT_HOVER = "#0284c7"   # Sky 600
SUCCESS_GREEN = "#34d399"  # Emerald 400
ERROR_RED = "#f87171"      # Red 400
FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "Helvetica"


class SpiderTreeGUI:
    """Main Application Window for Spider-Tree GUI."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Spider Tree - Web Directory Tree Generator")
        self.root.geometry("820x760")
        self.root.minsize(740, 680)
        self.root.configure(bg=BG_MAIN)

        # Set window icon
        self._set_window_icon()

        # State Variables
        self.target_url_var = tk.StringVar(value="")
        self.export_format_var = tk.StringVar(value="html")  # html, json, md, txt
        self.max_depth_var = tk.IntVar(value=DEFAULT_MAX_DEPTH)
        self.max_pages_var = tk.IntVar(value=DEFAULT_MAX_PAGES)
        self.threads_var = tk.IntVar(value=DEFAULT_THREADS)
        self.delay_var = tk.DoubleVar(value=DEFAULT_DELAY)
        self.include_assets_var = tk.BooleanVar(value=False)
        self.enable_sitemap_var = tk.BooleanVar(value=True)
        self.include_subdomains_var = tk.BooleanVar(value=False)

        # Scanning State
        self.is_scanning = False
        self.cancel_event = threading.Event()
        self.scan_thread: Optional[threading.Thread] = None
        self.current_trie: Optional[TrieTree] = None
        self.generated_content: Optional[str] = None
        self.last_saved_path: Optional[str] = None
        self.start_timestamp: float = 0.0

        self._setup_styles()
        self._build_ui()

    def _set_window_icon(self):
        """Loads and sets the window icon from ICO or PNG."""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        ico_path = os.path.join(base_dir, "SpiderTree.ico")
        png_path = os.path.join(base_dir, "LogoSpiderTree.png")

        if os.path.exists(ico_path):
            try:
                self.root.iconbitmap(default=ico_path)
            except Exception:
                pass

        if os.path.exists(png_path):
            try:
                raw_img = tk.PhotoImage(file=png_path)
                # Keep reference so GC doesn't remove it
                self._app_icon_img = raw_img
                self.root.iconphoto(True, raw_img)
            except Exception:
                pass

    def _setup_styles(self):
        """Configures modern ttk styles."""
        self.style = ttk.Style()
        self.style.theme_use("clam")

        # Base Frame styles
        self.style.configure("TFrame", background=BG_MAIN)
        self.style.configure("Card.TFrame", background=BG_CARD, relief="flat")
        
        # Label styles
        self.style.configure("TLabel", background=BG_MAIN, foreground=TEXT_MAIN, font=(FONT_FAMILY, 10))
        self.style.configure("Card.TLabel", background=BG_CARD, foreground=TEXT_MAIN, font=(FONT_FAMILY, 10))
        self.style.configure("Muted.TLabel", background=BG_CARD, foreground=TEXT_MUTED, font=(FONT_FAMILY, 9))
        self.style.configure("Title.TLabel", background=BG_MAIN, foreground=TEXT_MAIN, font=(FONT_FAMILY, 18, "bold"))
        self.style.configure("Subtitle.TLabel", background=BG_MAIN, foreground=TEXT_MUTED, font=(FONT_FAMILY, 9))
        self.style.configure("Section.TLabel", background=BG_CARD, foreground=ACCENT_BLUE, font=(FONT_FAMILY, 11, "bold"))
        
        # Radiobutton styles
        self.style.configure(
            "TRadiobutton",
            background=BG_CARD,
            foreground=TEXT_MAIN,
            font=(FONT_FAMILY, 10),
            focuscolor=BG_CARD
        )
        self.style.map(
            "TRadiobutton",
            background=[("active", BG_CARD)],
            foreground=[("active", ACCENT_BLUE)]
        )

        # Checkbutton styles
        self.style.configure(
            "TCheckbutton",
            background=BG_CARD,
            foreground=TEXT_MAIN,
            font=(FONT_FAMILY, 10),
            focuscolor=BG_CARD
        )
        self.style.map(
            "TCheckbutton",
            background=[("active", BG_CARD)],
            foreground=[("active", ACCENT_BLUE)]
        )

        # Progressbar style
        self.style.configure(
            "Custom.Horizontal.TProgressbar",
            troughcolor=BG_MAIN,
            background=ACCENT_BLUE,
            darkcolor=ACCENT_BLUE,
            lightcolor=ACCENT_BLUE,
            bordercolor=BORDER_COLOR
        )

    def _build_ui(self):
        """Constructs the complete layout."""
        # Top Container with padding
        main_container = ttk.Frame(self.root, style="TFrame", padding="20")
        main_container.pack(fill="both", expand=True)

        # -------------------------------------------------------------
        # 1. Header (with Logo if available)
        # -------------------------------------------------------------
        header_frame = ttk.Frame(main_container, style="TFrame")
        header_frame.pack(fill="x", pady=(0, 16))

        header_content = tk.Frame(header_frame, bg=BG_MAIN)
        header_content.pack(fill="x")

        # Load Logo thumbnail if available
        base_dir = os.path.dirname(os.path.abspath(__file__))
        png_path = os.path.join(base_dir, "LogoSpiderTree.png")
        if os.path.exists(png_path):
            try:
                full_logo = tk.PhotoImage(file=png_path)
                # Subsample down to ~48x48
                sub_factor = max(1, full_logo.width() // 48)
                self.logo_thumb = full_logo.subsample(sub_factor, sub_factor)
                logo_lbl = tk.Label(header_content, image=self.logo_thumb, bg=BG_MAIN)
                logo_lbl.pack(side="left", padx=(0, 12))
            except Exception:
                pass

        header_text_frame = tk.Frame(header_content, bg=BG_MAIN)
        header_text_frame.pack(side="left", fill="y")

        title_lbl = ttk.Label(header_text_frame, text="Spider Tree", style="Title.TLabel")
        title_lbl.pack(anchor="w")

        subtitle_lbl = ttk.Label(
            header_text_frame,
            text="Web Directory Tree Generator • Scansione gerarchica del dominio ed esportazione",
            style="Subtitle.TLabel"
        )
        subtitle_lbl.pack(anchor="w", pady=(2, 0))

        # -------------------------------------------------------------
        # 2. Main Configuration Card
        # -------------------------------------------------------------
        config_card = tk.Frame(main_container, bg=BG_CARD, bd=1, relief="solid", highlightbackground=BORDER_COLOR, highlightthickness=1)
        config_card.pack(fill="x", pady=(0, 14), ipadx=14, ipady=12)

        # Target Domain Input
        url_section_lbl = tk.Label(
            config_card,
            text="1. Inserisci Dominio o URL Target",
            bg=BG_CARD,
            fg=ACCENT_BLUE,
            font=(FONT_FAMILY, 11, "bold")
        )
        url_section_lbl.pack(anchor="w", padx=14, pady=(6, 6))

        url_input_frame = tk.Frame(config_card, bg=BG_CARD)
        url_input_frame.pack(fill="x", padx=14, pady=(0, 12))

        self.url_entry = tk.Entry(
            url_input_frame,
            textvariable=self.target_url_var,
            bg=BG_INPUT,
            fg=TEXT_MAIN,
            insertbackground=ACCENT_BLUE,
            font=(FONT_FAMILY, 11),
            bd=1,
            relief="solid",
            highlightbackground=BORDER_COLOR,
            highlightthickness=1
        )
        self.url_entry.pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 8))
        self.url_entry.focus_set()

        paste_btn = tk.Button(
            url_input_frame,
            text="📋 Incolla",
            command=self._paste_clipboard,
            bg=BORDER_COLOR,
            fg=TEXT_MAIN,
            activebackground=ACCENT_BLUE,
            activeforeground=BG_MAIN,
            bd=0,
            padx=12,
            pady=4,
            font=(FONT_FAMILY, 9, "bold"),
            cursor="hand2"
        )
        paste_btn.pack(side="right")

        # -------------------------------------------------------------
        # 3. Export Format Selection in Advance
        # -------------------------------------------------------------
        format_section_lbl = tk.Label(
            config_card,
            text="2. Scegli in anticipo il Formato di Output",
            bg=BG_CARD,
            fg=ACCENT_BLUE,
            font=(FONT_FAMILY, 11, "bold")
        )
        format_section_lbl.pack(anchor="w", padx=14, pady=(4, 6))

        format_grid = tk.Frame(config_card, bg=BG_CARD)
        format_grid.pack(fill="x", padx=14, pady=(0, 10))

        formats = [
            ("html", "🌐 HTML Interattivo", "Report navigabile offline con ricerca e filtri live"),
            ("md", "📄 Markdown (.md)", "Documento formattato con tabelle statistiche"),
            ("json", "📦 JSON Strutturato", "Albero dati completo per elaborazioni software"),
            ("txt", "📝 Testo Semplice (.txt)", "Rappresentazione ad albero ASCII standard")
        ]

        for idx, (fmt_val, fmt_title, fmt_desc) in enumerate(formats):
            item_frame = tk.Frame(format_grid, bg=BG_CARD)
            item_frame.grid(row=idx // 2, column=idx % 2, sticky="w", padx=10, pady=4)

            rb = ttk.Radiobutton(
                item_frame,
                text=fmt_title,
                value=fmt_val,
                variable=self.export_format_var,
                style="TRadiobutton"
            )
            rb.pack(anchor="w")

            desc_lbl = tk.Label(
                item_frame,
                text=fmt_desc,
                bg=BG_CARD,
                fg=TEXT_MUTED,
                font=(FONT_FAMILY, 8)
            )
            desc_lbl.pack(anchor="w", padx=(22, 0))

        format_grid.columnconfigure(0, weight=1)
        format_grid.columnconfigure(1, weight=1)

        # -------------------------------------------------------------
        # 4. Advanced Options (Collapsible / Inline)
        # -------------------------------------------------------------
        options_section_lbl = tk.Label(
            config_card,
            text="3. Opzioni di Scansione",
            bg=BG_CARD,
            fg=ACCENT_BLUE,
            font=(FONT_FAMILY, 11, "bold")
        )
        options_section_lbl.pack(anchor="w", padx=14, pady=(6, 6))

        opts_frame = tk.Frame(config_card, bg=BG_CARD)
        opts_frame.pack(fill="x", padx=14, pady=(0, 6))

        # Row 1: Spinboxes for Depth, Max Pages, Threads
        row1 = tk.Frame(opts_frame, bg=BG_CARD)
        row1.pack(fill="x", pady=2)

        tk.Label(row1, text="Profondità max:", bg=BG_CARD, fg=TEXT_MAIN, font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Spinbox(
            row1, from_=1, to=10, textvariable=self.max_depth_var, width=4,
            bg=BG_INPUT, fg=TEXT_MAIN, insertbackground=TEXT_MAIN, bd=1, relief="solid"
        ).pack(side="left", padx=(4, 16))

        tk.Label(row1, text="Max Pagine (0=illimitate):", bg=BG_CARD, fg=TEXT_MAIN, font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Spinbox(
            row1, from_=0, to=1000, increment=25, textvariable=self.max_pages_var, width=5,
            bg=BG_INPUT, fg=TEXT_MAIN, insertbackground=TEXT_MAIN, bd=1, relief="solid"
        ).pack(side="left", padx=(4, 16))

        tk.Label(row1, text="Thread paralleli:", bg=BG_CARD, fg=TEXT_MAIN, font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Spinbox(
            row1, from_=1, to=20, textvariable=self.threads_var, width=4,
            bg=BG_INPUT, fg=TEXT_MAIN, insertbackground=TEXT_MAIN, bd=1, relief="solid"
        ).pack(side="left", padx=(4, 0))

        # Row 2: Checkboxes
        row2 = tk.Frame(opts_frame, bg=BG_CARD)
        row2.pack(fill="x", pady=(6, 0))

        ttk.Checkbutton(row2, text="Includi asset (CSS, JS, immagini)", variable=self.include_assets_var).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(row2, text="Discovery passiva (robots.txt & sitemap)", variable=self.enable_sitemap_var).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(row2, text="Includi sottodomini", variable=self.include_subdomains_var).pack(side="left")

        # -------------------------------------------------------------
        # 5. Action Buttons (Start / Stop)
        # -------------------------------------------------------------
        btn_action_frame = tk.Frame(main_container, bg=BG_MAIN)
        btn_action_frame.pack(fill="x", pady=(4, 12))

        self.start_btn = tk.Button(
            btn_action_frame,
            text="🚀 Conferma e Avvia Scansione",
            command=self._start_scan,
            bg=ACCENT_BLUE,
            fg="#0f172a",
            activebackground=ACCENT_HOVER,
            activeforeground=TEXT_MAIN,
            font=(FONT_FAMILY, 11, "bold"),
            bd=0,
            padx=20,
            pady=9,
            cursor="hand2"
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.stop_btn = tk.Button(
            btn_action_frame,
            text="⏹️ Interrompi",
            command=self._stop_scan,
            bg=BORDER_COLOR,
            fg=TEXT_MAIN,
            activebackground=ERROR_RED,
            activeforeground=TEXT_MAIN,
            font=(FONT_FAMILY, 10, "bold"),
            bd=0,
            padx=16,
            pady=9,
            state="disabled",
            cursor="hand2"
        )
        self.stop_btn.pack(side="right")

        # -------------------------------------------------------------
        # 6. Live Progress & Status Card
        # -------------------------------------------------------------
        self.status_card = tk.Frame(main_container, bg=BG_CARD, bd=1, relief="solid", highlightbackground=BORDER_COLOR, highlightthickness=1)
        self.status_card.pack(fill="both", expand=True, pady=(0, 12), ipadx=12, ipady=10)

        # Status text & metrics
        status_header = tk.Frame(self.status_card, bg=BG_CARD)
        status_header.pack(fill="x", padx=12, pady=(4, 6))

        self.status_msg_lbl = tk.Label(
            status_header,
            text="Pronto. Inserisci il dominio e clicca su Avvia.",
            bg=BG_CARD,
            fg=TEXT_MAIN,
            font=(FONT_FAMILY, 10, "bold")
        )
        self.status_msg_lbl.pack(side="left")

        self.metrics_lbl = tk.Label(
            status_header,
            text="URL: 0 | Pagine: 0 | Tempo: 0.0s",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=(FONT_FAMILY, 9)
        )
        self.metrics_lbl.pack(side="right")

        # Progress bar
        self.progressbar = ttk.Progressbar(
            self.status_card,
            style="Custom.Horizontal.TProgressbar",
            mode="indeterminate"
        )
        self.progressbar.pack(fill="x", padx=12, pady=(0, 8))

        # Log ScrolledText
        self.log_text = ScrolledText(
            self.status_card,
            height=8,
            bg=BG_INPUT,
            fg=TEXT_MUTED,
            insertbackground=TEXT_MAIN,
            font=("Consolas" if sys.platform == "win32" else "Courier", 9),
            bd=1,
            relief="solid",
            highlightbackground=BORDER_COLOR,
            highlightthickness=1
        )
        self.log_text.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.log_text.config(state="disabled")

        # -------------------------------------------------------------
        # 7. Download & Save Card (Activated on Completion)
        # -------------------------------------------------------------
        self.download_card = tk.Frame(main_container, bg=BG_CARD, bd=1, relief="solid", highlightbackground=SUCCESS_GREEN, highlightthickness=1)
        # Packed only upon scan completion

        self.download_inner = tk.Frame(self.download_card, bg=BG_CARD)
        self.download_inner.pack(fill="x", padx=14, pady=10)

        self.summary_result_lbl = tk.Label(
            self.download_inner,
            text="✅ Scansione completata con successo!",
            bg=BG_CARD,
            fg=SUCCESS_GREEN,
            font=(FONT_FAMILY, 11, "bold")
        )
        self.summary_result_lbl.pack(side="left")

        self.save_btn = tk.Button(
            self.download_inner,
            text="💾 Scarica / Salva File",
            command=self._save_output_file,
            bg=SUCCESS_GREEN,
            fg="#0f172a",
            activebackground="#059669",
            activeforeground=TEXT_MAIN,
            font=(FONT_FAMILY, 10, "bold"),
            bd=0,
            padx=14,
            pady=6,
            cursor="hand2"
        )
        self.save_btn.pack(side="right", padx=(8, 0))

        self.open_btn = tk.Button(
            self.download_inner,
            text="👁️ Apri File",
            command=self._open_saved_file,
            bg=BORDER_COLOR,
            fg=TEXT_MAIN,
            activebackground=ACCENT_BLUE,
            activeforeground=BG_MAIN,
            font=(FONT_FAMILY, 10, "bold"),
            bd=0,
            padx=12,
            pady=6,
            state="disabled",
            cursor="hand2"
        )
        self.open_btn.pack(side="right", padx=(8, 0))

        self.reset_btn = tk.Button(
            self.download_inner,
            text="🔄 Nuova Scansione",
            command=self._reset_ui,
            bg=BORDER_COLOR,
            fg=TEXT_MAIN,
            activebackground=BORDER_COLOR,
            activeforeground=TEXT_MAIN,
            font=(FONT_FAMILY, 10),
            bd=0,
            padx=10,
            pady=6,
            cursor="hand2"
        )
        self.reset_btn.pack(side="right")

    # ---------------------------------------------------------------------------
    # Helper Methods
    # ---------------------------------------------------------------------------

    def _paste_clipboard(self):
        """Pastes text from clipboard into URL entry."""
        try:
            clipboard_text = self.root.clipboard_get().strip()
            if clipboard_text:
                self.target_url_var.set(clipboard_text)
        except Exception:
            pass

    def _append_log(self, message: str):
        """Appends a line to the log window safely from any thread."""
        def _log():
            self.log_text.config(state="normal")
            self.log_text.insert("end", message + "\n")
            self.log_text.see("end")
            self.log_text.config(state="disabled")
        self.root.after(0, _log)

    def _update_status(self, msg: str, metrics: Optional[str] = None):
        """Updates status label and metrics from any thread."""
        def _update():
            self.status_msg_lbl.config(text=msg)
            if metrics:
                self.metrics_lbl.config(text=metrics)
        self.root.after(0, _update)

    # ---------------------------------------------------------------------------
    # Scan Execution
    # ---------------------------------------------------------------------------

    def _start_scan(self):
        """Validates input, configures state, and starts crawler thread."""
        raw_url = self.target_url_var.get().strip()
        if not raw_url:
            messagebox.showwarning("URL Mancante", "Inserisci un dominio o URL valido (es. example.com o https://example.com).")
            return

        # Ensure scheme
        if not raw_url.startswith(("http://", "https://")):
            raw_url = "https://" + raw_url
            self.target_url_var.set(raw_url)

        try:
            parsed = urllib.parse.urlparse(raw_url)
            if not parsed.netloc:
                messagebox.showerror("URL Non Valido", "L'URL inserito non sembra valido. Controlla il formato.")
                return
        except Exception as e:
            messagebox.showerror("Errore URL", f"Errore nel parsing dell'URL: {e}")
            return

        # Prepare UI for scanning state
        self.is_scanning = True
        self.cancel_event.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.url_entry.config(state="disabled")
        self.download_card.pack_forget()
        self.open_btn.config(state="disabled")
        self.last_saved_path = None
        self.generated_content = None

        # Reset Log
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")

        self.progressbar.start(10)
        self.start_timestamp = time.time()
        self._append_log(f"[*] Avvio scansione per: {raw_url}")
        self._append_log(f"[*] Formato di output selezionato: {self.export_format_var.get().upper()}")
        self._update_status("Scansione in corso...", "Inizializzazione...")

        # Spawn background scan thread
        self.scan_thread = threading.Thread(target=self._run_scan_thread, args=(raw_url,))
        self.scan_thread.daemon = True
        self.scan_thread.start()

    def _stop_scan(self):
        """Signals crawler to stop gracefully."""
        if self.is_scanning:
            self.cancel_event.set()
            self._update_status("Interruzione richiesta dall'utente...", "")
            self._append_log("[!] Interruzione richiesta. Elaborazione dei risultati raccolti finora...")
            self.stop_btn.config(state="disabled")

    def _run_scan_thread(self, target_url: str):
        """Worker thread executing discovery and crawl."""
        try:
            parsed_target = urllib.parse.urlparse(target_url)
            root_name = parsed_target.netloc
            trie = TrieTree(root_name, target_url)
            discovered_seeds = set()

            # 1. Passive Discovery
            if self.enable_sitemap_var.get() and not self.cancel_event.is_set():
                self._update_status("Fase 1/2: Discovery passiva (robots.txt & sitemap)...")
                self._append_log("[-] Controllo robots.txt e sitemap.xml...")

                passive = PassiveDiscovery(target_url, timeout=10)
                try:
                    passive.discover_robots()
                    passive.discover_sitemaps()

                    for u, src in passive.discovered_urls:
                        discovered_seeds.add(u)
                        node_type = classify_url_type(u)
                        if not self.include_assets_var.get() and node_type == "asset":
                            continue
                        trie.insert(u, node_type=node_type, source=src)

                    self._append_log(f"[+] Trovati {len(passive.discovered_urls)} URL da discovery passiva.")
                except Exception as e:
                    self._append_log(f"[!] Avviso discovery passiva: {e}")

            # 2. Active Crawler
            if not self.cancel_event.is_set():
                self._update_status("Fase 2/2: Crawling ricorsivo delle pagine...")
                self._append_log(f"[-] Avvio crawler (Profondità: {self.max_depth_var.get()}, Max pagine: {self.max_pages_var.get()})...")

                crawler = WebCrawler(
                    start_url=target_url,
                    max_depth=self.max_depth_var.get(),
                    max_pages=self.max_pages_var.get(),
                    delay=self.delay_var.get(),
                    num_threads=self.threads_var.get(),
                    include_assets=self.include_assets_var.get(),
                    include_subdomains=self.include_subdomains_var.get(),
                    verbose=False
                )

                # Periodic GUI updater while crawling
                def _crawl_worker():
                    return crawler.run(initial_seeds=discovered_seeds)

                # Run crawler
                crawl_results = crawler.run(initial_seeds=discovered_seeds)

                # Populate Trie
                for u, res in crawl_results.items():
                    node_type = classify_url_type(u, res.content_type)
                    if not self.include_assets_var.get() and node_type == "asset":
                        continue
                    trie.insert(
                        url=u,
                        node_type=node_type,
                        status_code=res.status_code,
                        content_type=res.content_type,
                        source="crawler"
                    )
                    status_badge = f"[{res.status_code}]" if res.status_code else "[OK]"
                    self._append_log(f"  {status_badge} {u}")

            # 3. Finalize
            duration = round(time.time() - self.start_timestamp, 2)
            stats = trie.get_stats()
            self.current_trie = trie

            # Generate output content in chosen format
            meta = {
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "duration": duration,
                "options": {
                    "max_depth": self.max_depth_var.get(),
                    "max_pages": self.max_pages_var.get(),
                    "include_assets": self.include_assets_var.get()
                }
            }

            fmt = self.export_format_var.get()
            if fmt == "html":
                self.generated_content = HtmlRenderer().render(trie, meta)
            elif fmt == "json":
                self.generated_content = JsonRenderer().render(trie, meta)
            elif fmt == "md":
                self.generated_content = MarkdownRenderer().render(trie, meta)
            else:  # txt
                self.generated_content = MarkdownRenderer().render(trie, meta)

            self._append_log(f"\n[+] Scansione completata in {duration}s!")
            self._append_log(f"[+] Totale URL: {stats['total_urls']} | Pagine: {stats['pages']} | Directory: {stats['directories']} | Asset: {stats['assets']}")

            self.root.after(0, lambda: self._on_scan_finished(stats, duration))

        except Exception as e:
            self._append_log(f"\n[!] Errore durante la scansione: {e}")
            self.root.after(0, lambda: self._on_scan_error(str(e)))

    def _on_scan_finished(self, stats: dict, duration: float):
        """Called on the main UI thread when scan completes."""
        self.is_scanning = False
        self.progressbar.stop()
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.url_entry.config(state="normal")

        summary_text = (
            f"✅ Scansione completata: {stats['total_urls']} URL trovati, "
            f"{stats['pages']} pagine, {stats['directories']} cartelle in {duration}s."
        )
        self._update_status("Scansione completata!", f"URL: {stats['total_urls']} | Durata: {duration}s")
        self.summary_result_lbl.config(text=summary_text)

        # Show Download Card
        self.download_card.pack(fill="x", pady=(4, 0))

    def _on_scan_error(self, err_msg: str):
        """Called when an unexpected error occurs."""
        self.is_scanning = False
        self.progressbar.stop()
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.url_entry.config(state="normal")
        self._update_status("Errore durante la scansione.", "")
        messagebox.showerror("Errore Scansione", f"Si è verificato un errore: {err_msg}")

    # ---------------------------------------------------------------------------
    # Download / Save Handling
    # ---------------------------------------------------------------------------

    def _save_output_file(self):
        """Prompts user with Save As dialog corresponding to chosen format."""
        if not self.generated_content:
            messagebox.showwarning("Nessun Dato", "Nessun output generato da salvare.")
            return

        fmt = self.export_format_var.get()
        ext_map = {
            "html": ("File HTML", "*.html"),
            "json": ("File JSON", "*.json"),
            "md": ("File Markdown", "*.md"),
            "txt": ("File di Testo", "*.txt")
        }

        file_label, ext_pattern = ext_map.get(fmt, ("File di Testo", "*.txt"))
        default_ext = f".{fmt}"
        target_name = self.current_trie.root.name if self.current_trie else "spider_tree"
        clean_name = target_name.replace(":", "_").replace("/", "_").replace(".", "_")
        initial_filename = f"tree_{clean_name}{default_ext}"

        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Salva Report Spider-Tree",
            initialfile=initial_filename,
            defaultextension=default_ext,
            filetypes=[(file_label, ext_pattern), ("Tutti i file", "*.*")]
        )

        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(self.generated_content)

                self.last_saved_path = file_path
                self.open_btn.config(state="normal")
                self._append_log(f"[+] File salvato con successo in: {file_path}")
                messagebox.showinfo("File Salvato", f"Report salvato con successo in:\n{file_path}")
            except Exception as e:
                messagebox.showerror("Errore Salvataggio", f"Impossibile salvare il file: {e}")

    def _open_saved_file(self):
        """Opens the exported file in the default system viewer/browser."""
        if self.last_saved_path and os.path.exists(self.last_saved_path):
            try:
                if self.last_saved_path.endswith((".html", ".htm")):
                    webbrowser.open("file://" + os.path.abspath(self.last_saved_path))
                else:
                    if sys.platform == "win32":
                        os.startfile(self.last_saved_path)
                    elif sys.platform == "darwin":
                        os.system(f"open '{self.last_saved_path}'")
                    else:
                        os.system(f"xdg-open '{self.last_saved_path}'")
            except Exception as e:
                messagebox.showerror("Errore Apertura", f"Impossibile aprire il file: {e}")

    def _reset_ui(self):
        """Resets the UI for a new scan."""
        self.download_card.pack_forget()
        self.open_btn.config(state="disabled")
        self.last_saved_path = None
        self.generated_content = None
        self.status_msg_lbl.config(text="Pronto per una nuova scansione.")
        self.metrics_lbl.config(text="URL: 0 | Pagine: 0 | Tempo: 0.0s")
        self.url_entry.focus_set()


def start_gui():
    """Entry point for launching the GUI application."""
    root = tk.Tk()
    app = SpiderTreeGUI(root)
    root.mainloop()


if __name__ == "__main__":
    start_gui()
