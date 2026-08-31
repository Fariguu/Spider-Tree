# Spider Tree

**Spider Tree** è uno strumento in Python per mappare e visualizzare la struttura gerarchica ad albero di **tutte le pagine web navigabili** di un sito o applicazione web.

---

## Caratteristiche Principali

- **Focalizzato sulle Pagine Web**: Mappa tutte le rotte e pagine HTML navigabili dal visitatore (escludendo file statici come immagini, video, font e fogli di stile).
- **Interfaccia Multi-Step (Wizard a 4 Passaggi)**:
  1. **Inserimento del dominio**: inserisci l'indirizzo del sito target.
  2. **Scelta del formato di esportazione**: *HTML Interattivo*, *Markdown*, *JSON* o *Testo*.
  3. **Scansione in tempo reale**: con caricamento circolare animato, timer, contatori live e registro attività.
  4. **Download immediato**: pulsante dedicato per salvare il report nel formato desiderato e aprirlo direttamente.
- **Avvio Rapido con Doppio Clic**: Avviatore dedicato con icona (`Spider Tree.lnk` e `Spider Tree.bat`) in primo piano nella cartella.
- **Multi-Formato di Esportazione**:
  - **HTML Interattivo (`.html`)**: dashboard autonoma e navigabile offline con barra di ricerca live e nodi espandibili.
  - **Markdown (`.md`)**: report formattato con tabelle di riepilogo.
  - **JSON (`.json`)**: gerarchia dati nidificata completa.
  - **Testo (`.txt`)**: albero ASCII puro.

---

## Struttura del Progetto

La cartella principale è organizzata in modo pulito e intuitivo:

```text
Spider-Tree/
├── Spider Tree.lnk           # Collegamento rapido con icona ufficiale (doppio clic)
├── Spider Tree.bat           # File batch di avvio
├── SpiderTree.ico            # Icona dell'applicazione
├── LogoSpiderTree.png        # Logo grafico
├── README.md                 # Documentazione
├── LICENSE                   # Licenza MIT
└── src/                      # Codice sorgente e logica interna
    ├── gui.py                # Interfaccia grafica Multi-Step
    ├── directory_tree.py     # Motore di scansione e Trie
    ├── requirements.txt      # Dipendenze (customtkinter, pillow)
    └── tests/                # Test automatizzati
```

---

## Installazione e Avvio

### 1. Requisiti
- **Python 3.8+**
- Installa le dipendenze per l'interfaccia grafica:
  ```bash
  pip install -r src/requirements.txt
  ```

### 2. Avvio dell'Interfaccia Grafica
- Fai **doppio clic su `Spider Tree`** (o `Spider Tree.bat`) nella cartella principale.
- Oppure da riga di comando:
  ```bash
  python src/gui.py
  ```

### 3. Avvio da Riga di Comando (CLI)
```bash
python src/directory_tree.py https://example.com -o report.html
```

---

## Esecuzione dei Test

```bash
python -m unittest discover src/tests
```

---

## Licenza

Rilasciato sotto licenza [MIT](LICENSE).
