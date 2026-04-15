# Academic PDF Cleaner — Modular Pipeline for BERT Training

## Architecture

```
academic_cleaner/
├── script_01_clean.py      ← Main pipeline (run this first)
├── script_02_deep_clean.py ← Second pass: removes marked tables + publisher patterns
├── patterns.json           ← External config: publisher-specific regex patterns
├── mod_extractor.py        ← PDF extraction (3-library fallback + column detection)
├── mod_tables.py           ← Table detection → <<TABLE_START>> / <<TABLE_END>>
├── mod_sections.py         ← Section removal (refs, acks, figures, authors, headers)
├── mod_symbols.py          ← Symbol/index cleaning (roman numerals, citations, encoding)
└── mod_chunker.py          ← BERT chunker (~506 tokens with overlap)
```

## Pipeline Flow

```
PDF → [Script 1] → cleaned text with TABLE markers + chunks/
                         ↓
                    [Script 2] → final text (tables removed, publisher patterns applied)
```

## Usage

```bash
# Single file
python script_01_clean.py paper.pdf --output ./cleaned/

# Folder of PDFs
python script_01_clean.py ./pdfs/ --output ./cleaned/

# Second pass (removes tables + publisher artifacts)
python script_02_deep_clean.py ./cleaned/ --config patterns.json
```

## Requirements

```
pip install pdfplumber pdfminer.six pypdf
# Optional for precise tokenization:
pip install transformers
```

## Modules

| Module | Responsibility |
|---|---|
| `mod_extractor` | Multi-library PDF extraction with dual/single column detection |
| `mod_tables` | Detects tables and marks them with `<<TABLE_START>>` / `<<TABLE_END>>` |
| `mod_sections` | Removes references, acknowledgements, figures, headers/footers, authors |
| `mod_symbols` | Cleans indices (i., I., 1., 1.)), citations, encoding artifacts |
| `mod_chunker` | Splits into ~506-token chunks with 50-token overlap for BERT |

## Adding Publisher Patterns

Edit `patterns.json` — no code changes needed:

```json
{
  "name": "my_publisher",
  "regex": "pattern to match",
  "replacement": "",
  "ignorecase": true
}
```