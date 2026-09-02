#!/usr/bin/env python3
"""
Spider Tree - Multi-Step Graphical User Interface
==================================================
Interfaccia grafica moderna a 4 passaggi (Wizard) con caricamento circolare animato.
Palette:
--text: #1e392a;
--background: #f7f7f7;
--primary: #337147;
--secondary: #3bc47b;
--accent: #ababab;
"""

import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Optional
import urllib.parse
import webbrowser

try:
    import customtkinter as ctk
    from PIL import Image, ImageTk
except ImportError:
    import tkinter as ctk
    Image = None
    ImageTk = None

# Add current directory and parent to path for resilient imports
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
for p in (current_dir, parent_dir):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from src.directory_tree import (
        HtmlRenderer,
        JsonRenderer,
        MarkdownRenderer,
        PassiveDiscovery,
        TrieTree,
        WebCrawler,
        normalize_url,
    )
except ImportError:
    from directory_tree import (
        HtmlRenderer,
        JsonRenderer,
        MarkdownRenderer,
        PassiveDiscovery,
        TrieTree,
        WebCrawler,
        normalize_url,
    )

# CustomTkinter Configuration (Light Theme)
ctk.set_appearance_mode("Light")
ctk.set_default_color_theme("blue")

# Theme Palette (Configurata con i nuovi colori)
COLOR_BG = "#f7f7f7"            # --background: #f7f7f7
COLOR_CARD = "#ffffff"          # Clean card surface
COLOR_CARD_ACTIVE = "#e8f5ec"   # Active card mint tint
COLOR_BORDER = "#ababab"        # --accent: #ababab
COLOR_BORDER_LIGHT = "#dbe3de"  # Soft divider border
COLOR_PRIMARY = "#337147"       # --primary: #337147
COLOR_PRIMARY_HOVER = "#275836" # Darker primary hover
COLOR_SECONDARY = "#3bc47b"     # --secondary: #3bc47b
COLOR_SECONDARY_HOVER = "#2fa767"
COLOR_DANGER = "#e11d48"        # Soft red
COLOR_DANGER_HOVER = "#be123c"
COLOR_TEXT = "#1e392a"          # --text: #1e392a
COLOR_MUTED = "#5c7968"         # Muted green-gray text
COLOR_WHITE = "#ffffff"


# ---------------------------------------------------------------------------
# Circular Loading Spinner Widget
# ---------------------------------------------------------------------------

class CircularSpinner(tk.Canvas):
    """Smooth, modern rotating circular loading spinner."""

    def __init__(
        self,
        parent,
        size: int = 64,
        bg_color: str = COLOR_CARD,
        ring_bg_color: str = "#e2ece5",
        arc_color: str = COLOR_PRIMARY,
        secondary_arc_color: str = COLOR_SECONDARY,
        thickness: int = 5,
        **kwargs
    ):
        super().__init__(
            parent,
            width=size,
            height=size,
            bg=bg_color,
            highlightthickness=0,
            **kwargs
        )
        self.size = size
        self.thickness = thickness
        self.ring_bg_color = ring_bg_color
        self.arc_color = arc_color
        self.secondary_arc_color = secondary_arc_color
        
        self.angle = 0
        self.is_spinning = False
        self._after_id = None

        self._draw_static()

    def _draw_static(self):
        self.delete("all")
        p = self.thickness + 2
        self.create_oval(
            p, p, self.size - p, self.size - p,
            outline=self.ring_bg_color,
            width=self.thickness
        )

    def start(self):
        if not self.is_spinning:
            self.is_spinning = True
            self.angle = 0
            self._spin()

    def stop(self):
        self.is_spinning = False
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        self._draw_static()

    def _spin(self):
        if not self.is_spinning:
            return

        self.delete("all")
        p = self.thickness + 2

        # Background Ring
        self.create_oval(
            p, p, self.size - p, self.size - p,
            outline=self.ring_bg_color,
            width=self.thickness
        )

        # Primary Arc (90 deg)
        self.create_arc(
            p, p, self.size - p, self.size - p,
            start=self.angle,
            extent=90,
            outline=self.arc_color,
            style="arc",
            width=self.thickness
        )

        # Secondary Accent Arc (45 deg)
        self.create_arc(
            p, p, self.size - p, self.size - p,
            start=(self.angle + 180) % 360,
            extent=45,
            outline=self.secondary_arc_color,
            style="arc",
            width=self.thickness
        )

        self.angle = (self.angle + 14) % 360
        self._after_id = self.after(30, self._spin)


# ---------------------------------------------------------------------------
# Main Wizard Application
# ---------------------------------------------------------------------------

class SpiderTreeWizard(ctk.CTk):
    """Multi-step Wizard Application for Spider Tree."""

    def __init__(self):
        super().__init__()

        # Window Settings
        self.title("Spider Tree")
        self.geometry("780x680")
        self.minsize(700, 600)
        self.configure(fg_color=COLOR_BG)

        # Set Window Icons
        self._setup_window_icon()

        # State Variables
        self.current_step = 1
        self.target_url = ""
        self.export_format = "html"  # html, md, json, txt

        # Crawl State
        self.is_scanning = False
        self.cancel_event = threading.Event()
        self.scan_thread: Optional[threading.Thread] = None
        self.current_trie: Optional[TrieTree] = None
        self.generated_content: Optional[str] = None
        self.last_saved_path: Optional[str] = None
        self.start_timestamp: float = 0.0
        self._timer_after_id: Optional[str] = None

        # Build Main Layout
        self._build_stepper_header()
        self._build_step_containers()
        self._show_step(1)

    def _setup_window_icon(self):
        """Loads and sets the window icon from ICO or PNG."""
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ico_path = os.path.join(base_dir, "SpiderTree.ico")
        png_path = os.path.join(base_dir, "LogoSpiderTree.png")

        if os.path.exists(ico_path):
            try:
                self.iconbitmap(default=ico_path)
            except Exception:
                pass

        if os.path.exists(png_path) and Image:
            try:
                icon_img = Image.open(png_path)
                photo = ImageTk.PhotoImage(icon_img.resize((64, 64), Image.Resampling.LANCZOS))
                self.wm_iconphoto(True, photo)
                self._icon_ref = photo
            except Exception:
                pass

    # ---------------------------------------------------------------------------
    # Stepper Header (1 -> 2 -> 3 -> 4)
    # ---------------------------------------------------------------------------

    def _build_stepper_header(self):
        """Builds top stepper bar showing wizard steps."""
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.pack(fill="x", padx=24, pady=(18, 12))

        # Logo + App Name
        brand_row = ctk.CTkFrame(self.header_frame, fg_color="transparent")
        brand_row.pack(fill="x", pady=(0, 14))

        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        png_path = os.path.join(base_dir, "LogoSpiderTree.png")
        if os.path.exists(png_path) and Image:
            try:
                logo_pil = Image.open(png_path)
                self.logo_ctk = ctk.CTkImage(light_image=logo_pil, dark_image=logo_pil, size=(38, 38))
                ctk.CTkLabel(brand_row, image=self.logo_ctk, text="").pack(side="left", padx=(0, 10))
            except Exception:
                pass

        ctk.CTkLabel(
            brand_row,
            text="Spider Tree",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color=COLOR_PRIMARY
        ).pack(side="left")

        # Step indicator badges
        self.steps_bar = ctk.CTkFrame(
            self.header_frame,
            fg_color=COLOR_CARD,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER
        )
        self.steps_bar.pack(fill="x", ipady=4)

        self.step_labels = []
        step_names = ["1. Dominio", "2. Formato", "3. Scansione", "4. Download"]

        for i, name in enumerate(step_names, 1):
            lbl = ctk.CTkLabel(
                self.steps_bar,
                text=name,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=COLOR_MUTED,
                padx=14,
                pady=5,
                corner_radius=6
            )
            lbl.pack(side="left", expand=True)
            self.step_labels.append(lbl)

    def _update_stepper(self, step_num: int):
        """Updates active step badge appearance."""
        for i, lbl in enumerate(self.step_labels, 1):
            if i == step_num:
                lbl.configure(text_color=COLOR_WHITE, fg_color=COLOR_PRIMARY)
            elif i < step_num:
                lbl.configure(text_color=COLOR_SECONDARY, fg_color="transparent")
            else:
                lbl.configure(text_color=COLOR_MUTED, fg_color="transparent")

    # ---------------------------------------------------------------------------
    # Step Containers
    # ---------------------------------------------------------------------------

    def _build_step_containers(self):
        """Creates containers for all 4 wizard steps."""
        self.content_area = ctk.CTkFrame(self, fg_color="transparent")
        self.content_area.pack(fill="both", expand=True, padx=24, pady=(0, 18))

        self._build_step1_view()
        self._build_step2_view()
        self._build_step3_view()
        self._build_step4_view()

    def _show_step(self, step_num: int):
        """Switches visible view to the specified step."""
        self.current_step = step_num
        self._update_stepper(step_num)

        self.step1_frame.pack_forget()
        self.step2_frame.pack_forget()
        self.step3_frame.pack_forget()
        self.step4_frame.pack_forget()

        if step_num == 1:
            self.step1_frame.pack(fill="both", expand=True)
            self.domain_input.focus_set()
        elif step_num == 2:
            self.step2_target_lbl.configure(text=f"Sito selezionato: {self.target_url}")
            self.step2_frame.pack(fill="both", expand=True)
        elif step_num == 3:
            self.step3_frame.pack(fill="both", expand=True)
        elif step_num == 4:
            self.step4_frame.pack(fill="both", expand=True)

    # ---------------------------------------------------------------------------
    # STEP 1: Inserisci Dominio Target
    # ---------------------------------------------------------------------------

    def _build_step1_view(self):
        self.step1_frame = ctk.CTkFrame(
            self.content_area,
            fg_color=COLOR_CARD,
            corner_radius=16,
            border_width=1,
            border_color=COLOR_BORDER
        )

        center_box = ctk.CTkFrame(self.step1_frame, fg_color="transparent")
        center_box.pack(expand=True, padx=30, pady=20, fill="x")

        ctk.CTkLabel(
            center_box,
            text="Quale sito web vuoi mappare?",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=COLOR_TEXT
        ).pack(pady=(0, 6))

        ctk.CTkLabel(
            center_box,
            text="Inserisci l'indirizzo del sito web per ricostruire l'albero di tutte le sue pagine.",
            font=ctk.CTkFont(size=13),
            text_color=COLOR_MUTED
        ).pack(pady=(0, 24))

        input_row = ctk.CTkFrame(center_box, fg_color="transparent")
        input_row.pack(fill="x", pady=(0, 24))

        self.domain_input = ctk.CTkEntry(
            input_row,
            placeholder_text="es. https://example.com oppure example.com",
            height=46,
            corner_radius=12,
            font=ctk.CTkFont(size=14),
            fg_color=COLOR_CARD,
            text_color=COLOR_TEXT,
            border_color=COLOR_BORDER
        )
        self.domain_input.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.domain_input.bind("<Return>", lambda e: self._on_step1_submit())

        paste_btn = ctk.CTkButton(
            input_row,
            text="📋 Incolla",
            width=90,
            height=46,
            corner_radius=12,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=COLOR_BG,
            text_color=COLOR_TEXT,
            border_width=1,
            border_color=COLOR_BORDER,
            hover_color=COLOR_CARD_ACTIVE,
            command=self._paste_clipboard
        )
        paste_btn.pack(side="right")

        submit_btn = ctk.CTkButton(
            center_box,
            text="Continua ➔",
            height=48,
            corner_radius=12,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLOR_PRIMARY,
            text_color=COLOR_WHITE,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._on_step1_submit
        )
        submit_btn.pack(fill="x")

    def _paste_clipboard(self):
        try:
            txt = self.clipboard_get().strip()
            if txt:
                self.domain_input.delete(0, "end")
                self.domain_input.insert(0, txt)
        except Exception:
            pass

    def _on_step1_submit(self):
        url = self.domain_input.get().strip()
        if not url:
            messagebox.showwarning("Dominio Mancante", "Inserisci l'indirizzo del sito web.")
            return

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        try:
            parsed = urllib.parse.urlparse(url)
            if not parsed.netloc:
                messagebox.showerror("URL Non Valido", "L'indirizzo inserito non è valido. Verifica la sintassi.")
                return
        except Exception as e:
            messagebox.showerror("Errore URL", f"Errore parsing: {e}")
            return

        self.target_url = url
        self._show_step(2)

    # ---------------------------------------------------------------------------
    # STEP 2: Scelta del Formato di Output
    # ---------------------------------------------------------------------------

    def _build_step2_view(self):
        self.step2_frame = ctk.CTkFrame(
            self.content_area,
            fg_color=COLOR_CARD,
            corner_radius=16,
            border_width=1,
            border_color=COLOR_BORDER
        )

        inner = ctk.CTkFrame(self.step2_frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=24, pady=20)

        # Header with target badge & back button
        top_row = ctk.CTkFrame(inner, fg_color="transparent")
        top_row.pack(fill="x", pady=(0, 16))

        self.step2_target_lbl = ctk.CTkLabel(
            top_row,
            text="Sito selezionato: ",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=COLOR_PRIMARY
        )
        self.step2_target_lbl.pack(side="left")

        change_btn = ctk.CTkButton(
            top_row,
            text="✏️ Modifica Dominio",
            width=130,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(size=11),
            fg_color=COLOR_BG,
            text_color=COLOR_TEXT,
            border_width=1,
            border_color=COLOR_BORDER,
            hover_color=COLOR_CARD_ACTIVE,
            command=lambda: self._show_step(1)
        )
        change_btn.pack(side="right")

        ctk.CTkLabel(
            inner,
            text="Scegli il formato del report finale",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=COLOR_TEXT
        ).pack(anchor="w", pady=(0, 4))

        ctk.CTkLabel(
            inner,
            text="Il programma mapperà automaticamente tutte le pagine web navigabili del sito.",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED
        ).pack(anchor="w", pady=(0, 16))

        # 4 Format Cards Grid
        self.format_cards_frame = ctk.CTkFrame(inner, fg_color="transparent")
        self.format_cards_frame.pack(fill="both", expand=True, pady=(0, 16))

        self.format_cards = {}
        formats = [
            ("html", "🌐 HTML Interattivo", "Dashboard grafica autonoma (funziona offline)\ncon ricerca in tempo reale ed espansione cartelle."),
            ("md", "📄 Documento Markdown (.md)", "Report strutturato con tabelle riassuntive\ne gerarchia ad albero, ideale per documentazione."),
            ("json", "📦 Dati JSON (.json)", "Struttura gerarchica completa in formato JSON,\nperfetta per sviluppatori ed elaborazioni software."),
            ("txt", "📝 Testo Semplice (.txt)", "Albero testuale pulito con caratteri ASCII standard,\nleggero e leggibile in qualsiasi editor.")
        ]

        for i, (fmt_key, title, desc) in enumerate(formats):
            card = ctk.CTkFrame(
                self.format_cards_frame,
                fg_color=COLOR_CARD_ACTIVE if fmt_key == "html" else COLOR_CARD,
                corner_radius=12,
                border_width=2 if fmt_key == "html" else 1,
                border_color=COLOR_PRIMARY if fmt_key == "html" else COLOR_BORDER,
                cursor="hand2"
            )
            card.grid(row=i // 2, column=i % 2, padx=8, pady=8, sticky="nsew")

            t_lbl = ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=14, weight="bold"), text_color=COLOR_PRIMARY if fmt_key == "html" else COLOR_TEXT)
            t_lbl.pack(anchor="w", padx=14, pady=(12, 4))

            d_lbl = ctk.CTkLabel(card, text=desc, font=ctk.CTkFont(size=11), text_color=COLOR_MUTED, justify="left")
            d_lbl.pack(anchor="w", padx=14, pady=(0, 12))

            # Bind click event
            for w in (card, t_lbl, d_lbl):
                w.bind("<Button-1>", lambda e, k=fmt_key: self._select_format(k))

            self.format_cards[fmt_key] = card

        self.format_cards_frame.columnconfigure(0, weight=1)
        self.format_cards_frame.columnconfigure(1, weight=1)
        self.format_cards_frame.rowconfigure(0, weight=1)
        self.format_cards_frame.rowconfigure(1, weight=1)

        # Action button
        start_scan_btn = ctk.CTkButton(
            inner,
            text="🚀 Avvia Scansione Pagine Web",
            height=48,
            corner_radius=12,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLOR_PRIMARY,
            text_color=COLOR_WHITE,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._start_scan_pipeline
        )
        start_scan_btn.pack(fill="x")

    def _select_format(self, fmt_key: str):
        """Handles selecting one of the format cards."""
        self.export_format = fmt_key
        for k, card in self.format_cards.items():
            t_lbl = card.winfo_children()[0]
            if k == fmt_key:
                card.configure(fg_color=COLOR_CARD_ACTIVE, border_color=COLOR_PRIMARY, border_width=2)
                t_lbl.configure(text_color=COLOR_PRIMARY)
            else:
                card.configure(fg_color=COLOR_CARD, border_color=COLOR_BORDER, border_width=1)
                t_lbl.configure(text_color=COLOR_TEXT)

    # ---------------------------------------------------------------------------
    # STEP 3: Scansione in Tempo Reale con Caricamento Circolare
    # ---------------------------------------------------------------------------

    def _build_step3_view(self):
        self.step3_frame = ctk.CTkFrame(
            self.content_area,
            fg_color=COLOR_CARD,
            corner_radius=16,
            border_width=1,
            border_color=COLOR_BORDER
        )

        inner = ctk.CTkFrame(self.step3_frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=24, pady=18)

        # Top status row
        top_row = ctk.CTkFrame(inner, fg_color="transparent")
        top_row.pack(fill="x", pady=(0, 6))

        self.step3_status_lbl = ctk.CTkLabel(
            top_row,
            text="Scansione in corso...",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLOR_TEXT
        )
        self.step3_status_lbl.pack(side="left")

        self.time_badge_lbl = ctk.CTkLabel(
            top_row,
            text="⏱️ 0.0s",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLOR_PRIMARY
        )
        self.time_badge_lbl.pack(side="right")

        # Center Spinner Section
        spinner_section = ctk.CTkFrame(inner, fg_color="transparent")
        spinner_section.pack(fill="x", pady=(8, 12))

        self.spinner = CircularSpinner(
            spinner_section,
            size=68,
            bg_color=COLOR_CARD,
            ring_bg_color="#e2ece5",
            arc_color=COLOR_PRIMARY,
            secondary_arc_color=COLOR_SECONDARY,
            thickness=5
        )
        self.spinner.pack(anchor="center", pady=(0, 4))

        self.spinner_status_lbl = ctk.CTkLabel(
            spinner_section,
            text="Mappatura delle pagine web in tempo reale...",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED
        )
        self.spinner_status_lbl.pack(anchor="center")

        # Metrics Row
        metrics_row = ctk.CTkFrame(inner, fg_color="transparent")
        metrics_row.pack(fill="x", pady=(0, 10))

        self.metric_pages_lbl = self._create_metric_card(metrics_row, "Pagine Trovate", "0", 0)
        self.metric_dirs_lbl = self._create_metric_card(metrics_row, "Sezioni / Cartelle", "0", 1)

        # Current scanning URL display
        self.current_url_lbl = ctk.CTkLabel(
            inner,
            text="Inizializzazione scansione...",
            font=ctk.CTkFont(size=11),
            text_color=COLOR_MUTED,
            anchor="w"
        )
        self.current_url_lbl.pack(fill="x", pady=(0, 6))

        # Real-time Activity Log Box
        self.log_box = ctk.CTkTextbox(
            inner,
            height=130,
            corner_radius=10,
            font=ctk.CTkFont(family="Consolas" if sys.platform == "win32" else "Courier", size=11),
            fg_color=COLOR_BG,
            text_color=COLOR_TEXT,
            border_width=1,
            border_color=COLOR_BORDER
        )
        self.log_box.pack(fill="both", expand=True, pady=(0, 12))
        self.log_box.configure(state="disabled")

        # Stop button
        self.stop_btn = ctk.CTkButton(
            inner,
            text="⏹️ Ferma Scansione e Mostra Risultati",
            height=40,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=COLOR_BG,
            text_color=COLOR_DANGER,
            border_width=1,
            border_color=COLOR_BORDER,
            hover_color="#fee2e2",
            command=self._stop_scan
        )
        self.stop_btn.pack(fill="x")

    def _create_metric_card(self, parent, title: str, initial_val: str, col_idx: int) -> ctk.CTkLabel:
        card = ctk.CTkFrame(parent, fg_color=COLOR_BG, corner_radius=10, border_width=1, border_color=COLOR_BORDER)
        card.pack(side="left", fill="x", expand=True, padx=4)

        val_lbl = ctk.CTkLabel(card, text=initial_val, font=ctk.CTkFont(size=18, weight="bold"), text_color=COLOR_PRIMARY)
        val_lbl.pack(pady=(6, 2))

        ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=10, weight="bold"), text_color=COLOR_MUTED).pack(pady=(0, 6))
        return val_lbl

    # ---------------------------------------------------------------------------
    # STEP 4: Download & Risultati
    # ---------------------------------------------------------------------------

    def _build_step4_view(self):
        self.step4_frame = ctk.CTkFrame(
            self.content_area,
            fg_color=COLOR_CARD,
            corner_radius=16,
            border_width=1,
            border_color=COLOR_BORDER
        )

        inner = ctk.CTkFrame(self.step4_frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=24, pady=24)

        # Success Banner
        ctk.CTkLabel(
            inner,
            text="🎉 Scansione Completata!",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color=COLOR_PRIMARY
        ).pack(pady=(10, 6))

        self.step4_summary_lbl = ctk.CTkLabel(
            inner,
            text="Tutte le pagine web del sito sono state mappate con successo.",
            font=ctk.CTkFont(size=13),
            text_color=COLOR_MUTED
        )
        self.step4_summary_lbl.pack(pady=(0, 20))

        # Big Download Button
        self.download_btn = ctk.CTkButton(
            inner,
            text="💾 Scarica Report",
            height=50,
            corner_radius=12,
            font=ctk.CTkFont(size=16, weight="bold"),
            fg_color=COLOR_PRIMARY,
            text_color=COLOR_WHITE,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._save_file_dialog
        )
        self.download_btn.pack(fill="x", pady=(0, 14))

        # Secondary action row
        actions_row = ctk.CTkFrame(inner, fg_color="transparent")
        actions_row.pack(fill="x", pady=(0, 20))

        self.open_file_btn = ctk.CTkButton(
            actions_row,
            text="👁️ Apri File",
            height=42,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=COLOR_BG,
            text_color=COLOR_TEXT,
            border_width=1,
            border_color=COLOR_BORDER,
            hover_color=COLOR_CARD_ACTIVE,
            command=self._open_saved_file
        )
        self.open_file_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.open_folder_btn = ctk.CTkButton(
            actions_row,
            text="📂 Apri Cartella",
            height=42,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=COLOR_BG,
            text_color=COLOR_TEXT,
            border_width=1,
            border_color=COLOR_BORDER,
            hover_color=COLOR_CARD_ACTIVE,
            command=self._open_saved_folder
        )
        self.open_folder_btn.pack(side="right", fill="x", expand=True, padx=(6, 0))

        # New scan button
        ctk.CTkButton(
            inner,
            text="🔄 Mappa un Altro Sito",
            height=42,
            corner_radius=10,
            font=ctk.CTkFont(size=13),
            fg_color="transparent",
            text_color=COLOR_MUTED,
            border_width=1,
            border_color=COLOR_BORDER,
            hover_color=COLOR_BG,
            command=self._reset_to_step1
        ).pack(fill="x")

    # ---------------------------------------------------------------------------
    # Execution Logic
    # ---------------------------------------------------------------------------

    def _start_scan_pipeline(self):
        """Transitions to Step 3 and launches background crawl with spinner."""
        self._show_step(3)
        self.is_scanning = True
        self.cancel_event.clear()
        self.start_timestamp = time.time()

        self.spinner.start()
        self.time_badge_lbl.configure(text="⏱️ 0.0s")
        self.step3_status_lbl.configure(text="Discovery e scansione in corso...")
        self.spinner_status_lbl.configure(text="Mappatura delle pagine web in tempo reale...")
        self.stop_btn.configure(state="normal")

        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

        self._append_log(f"[*] Avvio scansione: {self.target_url}")
        self._append_log(f"[*] Formato output: {self.export_format.upper()}")

        self._start_timer()

        self.scan_thread = threading.Thread(target=self._run_crawl_worker)
        self.scan_thread.daemon = True
        self.scan_thread.start()

    def _start_timer(self):
        """Starts the smooth real-time timer loop."""
        self._stop_timer()
        self._update_timer()

    def _update_timer(self):
        """Updates real-time elapsed time badge smoothly at 100ms intervals."""
        if not self.is_scanning:
            return
        elapsed = time.time() - self.start_timestamp
        self.time_badge_lbl.configure(text=f"⏱️ {elapsed:.1f}s")
        self._timer_after_id = self.after(100, self._update_timer)

    def _stop_timer(self):
        """Stops the real-time timer loop."""
        if hasattr(self, "_timer_after_id") and self._timer_after_id:
            try:
                self.after_cancel(self._timer_after_id)
            except Exception:
                pass
            self._timer_after_id = None

    def _stop_scan(self):
        if self.is_scanning:
            self.cancel_event.set()
            self.step3_status_lbl.configure(text="Interruzione in corso...")
            self.spinner_status_lbl.configure(text="Completamento delle pagine raccolte...")
            self._append_log("[!] Interruzione richiesta. Elaborazione delle pagine raccolte...")
            self.stop_btn.configure(state="disabled")

    def _on_crawler_progress(self, processed: int, total_estimate: int, current_url: str, total_found: int):
        """Callback from background thread to update spinner text and metrics."""
        def _ui():
            self.metric_pages_lbl.configure(text=str(total_found))
            self.current_url_lbl.configure(text=f"Analisi: {current_url[:75]}...")
            self._append_log(f"  📄 [OK] {current_url}")

        self.after(0, _ui)

    def _run_crawl_worker(self):
        """Background thread executing passive discovery and active crawl."""
        try:
            parsed = urllib.parse.urlparse(self.target_url)
            root_name = parsed.netloc
            trie = TrieTree(root_name, self.target_url)
            seeds = set()

            # 1. Passive Discovery
            if not self.cancel_event.is_set():
                passive = PassiveDiscovery(self.target_url)
                seeds = passive.run()
                for s in seeds:
                    trie.insert(s, source="sitemap")
                if seeds:
                    count = len(seeds)
                    self._append_log(f"[+] Trovate {count} pagine da sitemap.xml")
                    self.after(0, lambda c=count: self.metric_pages_lbl.configure(text=str(c)))

            # 2. Active Web Page Crawler
            if not self.cancel_event.is_set():
                crawler = WebCrawler(
                    start_url=self.target_url,
                    progress_callback=self._on_crawler_progress,
                    cancel_event=self.cancel_event
                )
                results = crawler.run(initial_seeds=seeds)
                for u, status in results.items():
                    trie.insert(url=u, status_code=status, source="crawler")

            duration = round(time.time() - self.start_timestamp, 1)
            stats = trie.get_stats()
            self.current_trie = trie

            meta = {
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "duration": duration
            }

            # Generate content in selected format
            if self.export_format == "html":
                self.generated_content = HtmlRenderer().render(trie, meta)
            elif self.export_format == "json":
                self.generated_content = JsonRenderer().render(trie, meta)
            elif self.export_format == "md":
                self.generated_content = MarkdownRenderer().render(trie, meta)
            else:
                self.generated_content = MarkdownRenderer().render(trie, meta)

            # Auto-save a default copy in output folder for instant access
            self._auto_save_copy()

            self.after(0, lambda: self._on_scan_completed(stats, duration))

        except Exception as e:
            self._append_log(f"\n[!] Errore scansione: {e}")
            self.after(0, lambda: self._on_scan_failed(str(e)))

    def _auto_save_copy(self):
        """Saves a default copy so Open File works immediately."""
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            out_dir = os.path.join(base_dir, "output")
            os.makedirs(out_dir, exist_ok=True)

            host = self.current_trie.root.name.replace(":", "_").replace("/", "_").replace(".", "_")
            ts = time.strftime("%Y%m%d_%H%M%S")
            filename = f"report_{host}_{ts}.{self.export_format}"
            path = os.path.join(out_dir, filename)

            with open(path, "w", encoding="utf-8") as f:
                f.write(self.generated_content)

            self.last_saved_path = path
        except Exception:
            pass

    def _on_scan_completed(self, stats: dict, duration: float):
        """Transitions to Step 4 on completion."""
        self.is_scanning = False
        self._stop_timer()
        self.time_badge_lbl.configure(text=f"⏱️ {duration:.1f}s")
        self.spinner.stop()

        # Update Step 4 view texts
        self.download_btn.configure(text=f"💾 Scarica Report (.{self.export_format})")
        self.step4_summary_lbl.configure(
            text=f"Trovate {stats['total_pages']} pagine web e {stats['directories']} sezioni in {duration}s."
        )

        self._show_step(4)

    def _on_scan_failed(self, err_msg: str):
        self.is_scanning = False
        self._stop_timer()
        self.spinner.stop()
        messagebox.showerror("Errore Scansione", f"Si è verificato un errore: {err_msg}")
        self._show_step(2)

    def _append_log(self, text: str):
        def _w():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", text + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.after(0, _w)

    # ---------------------------------------------------------------------------
    # Download & File Handling
    # ---------------------------------------------------------------------------

    def _save_file_dialog(self):
        """Prompts native Save As dialog directly to save the file."""
        if not self.generated_content or not self.current_trie:
            messagebox.showwarning("Nessun Dato", "Nessun report generato da salvare.")
            return

        fmt = self.export_format
        ext_map = {
            "html": ("File HTML (*.html)", "*.html"),
            "md": ("File Markdown (*.md)", "*.md"),
            "json": ("File JSON (*.json)", "*.json"),
            "txt": ("File di Testo (*.txt)", "*.txt")
        }

        flbl, fpat = ext_map.get(fmt, ("File di Testo (*.txt)", "*.txt"))
        host = self.current_trie.root.name.replace(":", "_").replace("/", "_").replace(".", "_")
        init_name = f"SpiderTree_{host}.{fmt}"

        file_path = filedialog.asksaveasfilename(
            parent=self,
            title="Salva Report Spider Tree",
            initialfile=init_name,
            defaultextension=f".{fmt}",
            filetypes=[(flbl, fpat), ("Tutti i file", "*.*")]
        )

        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(self.generated_content)

                self.last_saved_path = file_path
                messagebox.showinfo("Download Completato", f"Report salvato con successo in:\n{file_path}")
            except Exception as e:
                messagebox.showerror("Errore Salvataggio", f"Impossibile salvare il file: {e}")

    def _open_saved_file(self):
        if self.last_saved_path and os.path.exists(self.last_saved_path):
            try:
                if self.last_saved_path.endswith((".html", ".htm")):
                    webbrowser.open("file://" + os.path.abspath(self.last_saved_path))
                else:
                    if sys.platform == "win32":
                        os.startfile(self.last_saved_path)
                    else:
                        os.system(f"open '{self.last_saved_path}'")
            except Exception as e:
                messagebox.showerror("Errore Apertura", f"Impossibile aprire il file: {e}")
        else:
            self._save_file_dialog()

    def _open_saved_folder(self):
        target = self.last_saved_path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")
        folder = os.path.dirname(os.path.abspath(target)) if os.path.isfile(target) else target
        os.makedirs(folder, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            os.system(f"open '{folder}'")

    def _reset_to_step1(self):
        self._stop_timer()
        self.domain_input.delete(0, "end")
        self.target_url = ""
        self.generated_content = None
        self.last_saved_path = None
        self._show_step(1)


SpiderTreeApp = SpiderTreeWizard
SpiderTreeGUI = SpiderTreeWizard


def start_gui():
    app = SpiderTreeWizard()
    app.mainloop()


if __name__ == "__main__":
    start_gui()
