# Spider-Tree 

**Spider-Tree** è uno strumento avanzato e leggero in Python progettato per analizzare qualsiasi sito o applicazione web, aggregare percorsi di directory, pagine e risorse statiche, e ricostruire fedelmente la gerarchia ad albero delle directory in stile `tree`.

> **Zero dipendenze esterne obbligatorie:** Funziona direttamente con la sola libreria standard di Python 3 (Python 3.8+).

---

## Caratteristiche Principali

- **Discovery Passiva Intelligente**:
  - Analisi automatica di `robots.txt` con rilevamento di percorsi `Disallow` e `Allow`.
  - Discovery e parsing ricorsivo di sitemap XML (`sitemap.xml`, `sitemap_index.xml`, archivi compressi `.xml.gz`).
- **Recursive Web Crawler Multithread**:
  - Crawling concorrente e configurabile (`--threads`).
  - Controllo granulare su profondità massima (`--max-depth`) e limite di pagine (`--max-pages`).
  - Rate limiting rispettoso del server target (`--delay`).
- **Asset Discovery Opzionale**:
  - Rilevamento di fogli di stile CSS, script JavaScript, immagini, font e file multimediali (`--include-assets`).
- **Trie Data Structure**:
  - Normalizzazione avanzata degli URL e decodifica dei percorsi.
  - Ricostruzione esatta delle directory intermedie e dei file foglia con tracciamento di status code HTTP e fonti di discovery.
- **Multi-Formato di Export**:
  - **Console ASCII / Unicode**: visualizzazione ad albero con colori ANSI e badge di stato.
  - **Markdown / TXT (`.md`, `.txt`)**: report con tabella di riepilogo e struttura directory formattata.
  - **JSON Strutturato (`.json`)**: gerarchia nidificata completa con metadati e statistiche per integrazione con altri tool.
  - **Report HTML Interattivo (`.html`)**: dashboard standalone offline con ricerca in tempo reale, filtri per tipologia (Pagine, Asset, Errori), espansione/collasso dei nodi e statistiche visive.

---

## Installazione

Nessuna installazione complessa necessaria. Basta clonare il repository:

```bash
git clone https://github.com/Fariguu/Spider-Tree.git
cd Spider-Tree
```

Requisiti:
- **Python 3.8+**

---

---

## Interfaccia Grafica (GUI)

Spider-Tree include un'interfaccia grafica moderna per avviare scansioni in modo visuale:

```bash
# Avvio della GUI
python gui.py
# oppure semplicemente avviando lo script senza parametri
python directory_tree.py
```

### Funzionalità dell'interfaccia:
1. **Inserimento del dominio target** con pulsante per incollare rapidamente dagli appunti.
2. **Selezione in anticipo del formato di output**:
   - *HTML Interattivo* (`.html`)
   - *Markdown* (`.md`)
   - *JSON Strutturato* (`.json`)
   - *Testo Semplice* (`.txt`)
3. **Opzioni di scansione**: regolazione di profondità massima, limite di pagine, asset, sitemap e thread concorrenti.
4. **Scansione asincrona in background**: barra di avanzamento e visualizzazione del log live delle pagine scansionate.
5. **Download e visualizzazione**: pulsanti dedicati per scaricare/salvare il report nel percorso desiderato ed aprirlo immediatamente nel browser o nell'editor.

---

## Utilizzo Rapido da Linea di Comando (CLI)

### Scansione di base con visualizzazione su console
```bash
python directory_tree.py https://example.com
```

### Esportazione del report interattivo HTML
```bash
python directory_tree.py https://example.com -d 3 -m 150 -o report.html
```

### Inclusione di tutti gli asset statici (CSS, JS, immagini) ed export JSON
```bash
python directory_tree.py https://example.com --include-assets -o tree.json
```

### Scansione rapida crawler puro (senza sitemap) con 10 thread
```bash
python directory_tree.py https://example.com --no-sitemap -t 10 -o tree.md
```

---

## Opzioni da Linea di Comando (CLI)

| Parametro | Descrizione | Default |
| :--- | :--- | :--- |
| `url` | URL di destinazione (es. `https://example.com`) | *Obbligatorio* |
| `-d, --max-depth` | Profondità massima di ricorsione del crawler | `3` |
| `-m, --max-pages` | Numero massimo di pagine da scansionare (`0` = illimitato) | `100` |
| `-t, --threads` | Numero di thread paralleli per il crawling | `5` |
| `--delay` | Tempo di attesa in secondi tra le richieste HTTP | `0.1` |
| `-a, --include-assets` | Include file statici (CSS, JS, immagini, font, media) nell'albero | `False` |
| `--no-sitemap` | Disabilita la discovery passiva da `robots.txt` e `sitemap.xml` | `False` |
| `--include-subdomains` | Include i sottodomini dello stesso dominio principale nello scope | `False` |
| `--include-query` | Mantiene i parametri di query negli URL normalizzati | `False` |
| `-o, --output` | Salva il report su file (`.html`, `.json`, `.md`, `.txt`) | `None` (solo console) |
| `--user-agent` | Intestazione HTTP `User-Agent` personalizzata | `SpiderTree/1.0` |
| `--timeout` | Timeout delle richieste HTTP in secondi | `10` |
| `--no-color` | Disabilita l'output colorato ANSI su terminale | `False` |
| `-v, --verbose` | Mostra dettagli di log durante il crawling | `False` |
| `-q, --quiet` | Disabilita la stampa a console (utile per salvataggi silenti) | `False` |

---

## Esempio di Output Console

```text
Spider-Tree - Web Directory Tree Generator
[*] Target URL : https://example.com
[*] Max Depth  : 3 | Max Pages: 100 | Concurrency: 5 threads
[*] Assets     : Enabled
[*] Discovery  : Passive (Robots/Sitemap) + Active Crawler

example.com/
├── api/
│   ├── v1/
│   │   ├── docs.html [200]
│   │   └── schema.json [200] [ASSET]
│   └── health/ [200]
├── blog/
│   ├── 2026/
│   │   ├── guida-python.html [200]
│   │   └── release-notes.html [200]
│   └── index.html [200]
├── assets/
│   ├── css/
│   │   └── style.css [200] [ASSET]
│   └── js/
│       └── app.js [200] [ASSET]
├── about/ [200]
├── contact/ [200]
└── index.html [200]

============================================================
Summary: 14 reachable URLs | 7 pages | 5 dirs | 3 assets | 1.12s
============================================================
```

---

## Report HTML Interattivo

Quando esporti in `.html` (`-o report.html`), viene generato un unico file HTML autonomo (senza dipendenze esterne da CDN, completamente funzionante offline):

- **Barra di ricerca live**: Filtra istantaneamente percorsi, estensioni e directory espandendo automaticamente i genitori.
- **Filtri a schede**: Mostra solo Pagine, solo Asset o solo Errori HTTP.
- **Espansione interattiva**: Clicca su qualsiasi directory per aprirla o chiuderla, oppure usa i pulsanti *Expand All* / *Collapse All*.
- **Dashboard metriche**: Conteggio immediato di URL totali, profondità massima, suddivisione pagine/directory/asset ed errori.

---

## Esecuzione dei Test

I test unitari e di integrazione (incluso mock HTTP server locale) possono essere eseguiti con il modulo standard `unittest`:

```bash
python -m unittest discover tests
```

---

## Licenza

Questo progetto è rilasciato sotto licenza [MIT](LICENSE).
