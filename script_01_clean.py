#!/usr/bin/env python3
"""
script_01_clean.py — First-Pass Academic PDF Cleaner
=====================================================
Orchestrates modules to:
  1. Extract text (multi-library fallback, column-aware)
  2. Remove non-content sections (refs, acks, figures, authors)
  3. Remove headers/footers and page artifacts
  4. Clean symbols, indices, and encoding artifacts
  5. Mark tables with <<TABLE_START>> / <<TABLE_END>> tokens
  6. Chunk into ~506 token segments for BERT

Output: one .txt file per chunk in an organized folder structure.

Usage:
  python script_01_clean.py input.pdf
  python script_01_clean.py ./pdfs_folder/
  python script_01_clean.py ./pdfs_folder/ --output ./cleaned/
"""

import sys
import os
import re
import argparse
from pathlib import Path

# ── Import project modules ──
from patterns.mod_extractor import extract_text
from patterns.mod_chunker import chunk_text
from patterns.mod_tables import mark_tables
from patterns.mod_sections import clean_all_sections
from patterns.mod_symbols import clean_symbols


# ═══════════════════════════════════════════════════════════════════════
# PIPELINE
# ═══════════════════════════════════════════════════════════════════════

def process_pdf(pdf_path: str, output_dir: str) -> dict:
    """Run the full first-pass cleaning pipeline on a single PDF."""
    name = Path(pdf_path).stem
    stats = {"file": name, "original_chars": 0, "clean_chars": 0, "chunks": 0}

    # Step 1: Extract
    result = extract_text(pdf_path)
    if not result["success"]:
        print(f"  ✗ Could not extract text from {name}")
        stats["error"] = "extraction_failed"
        return stats

    raw = result["text"]
    stats["original_chars"] = len(raw)
    stats["layout"] = result["layout"]
    stats["engine"] = result["engine"]
    print(f"  ✓ Extracted ({result['engine']}, {result['layout']} column) — {len(raw):,} chars")

    # Step 2: Remove sections (refs, acks, figures, authors, headers/footers)
    text = clean_all_sections(raw)

    # Step 3: Clean symbols and indices
    text = clean_symbols(text)

    # Step 4: Collapse and normalize
    text = re.sub(r'\n{3,}', '\n\n', text).strip()

    # Step 5: Mark tables with tokens (AFTER cleaning so markers don't get destroyed)
    text = mark_tables(text)

    stats["clean_chars"] = len(text)

    # Save intermediate (full cleaned text with table markers for script 2)
    article_dir = Path(output_dir) / name
    article_dir.mkdir(parents=True, exist_ok=True)

    intermediate_path = article_dir / f"{name}_cleaned.txt"
    intermediate_path.write_text(text, encoding="utf-8")

    # Step 6: Chunk for BERT (remove table markers before chunking)
    text_no_tables = re.sub(
        r'<<TABLE_START>>.*?<<TABLE_END>>', '', text, flags=re.DOTALL
    )
    text_no_tables = re.sub(r'\n{3,}', '\n\n', text_no_tables).strip()

    chunks = chunk_text(text_no_tables)
    stats["chunks"] = len(chunks)

    chunks_dir = article_dir / "chunks"
    chunks_dir.mkdir(exist_ok=True)
    for i, chunk in enumerate(chunks, 1):
        (chunks_dir / f"chunk_{i:03d}.txt").write_text(chunk, encoding="utf-8")

    reduction = (1 - len(text_no_tables) / max(len(raw), 1)) * 100
    stats["reduction_pct"] = round(reduction, 1)
    print(f"  ✓ Cleaned: {stats['clean_chars']:,} chars | {stats['chunks']} chunks | -{reduction:.1f}%")

    return stats


# ═══════════════════════════════════════════════════════════════════════
# NATURAL SORT
# ═══════════════════════════════════════════════════════════════════════

def natural_sort_key(path):
    """Sort files in natural numerical order (1, 2, 10 instead of 1, 10, 2)."""
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r'(\d+)', str(path))]


# ═══════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="First-pass academic PDF cleaner")
    parser.add_argument("input", help="PDF file or folder of PDFs")
    parser.add_argument("--output", "-o", default="./output_clean", help="Output directory")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Collect PDFs
    if input_path.is_file() and input_path.suffix.lower() == ".pdf":
        pdfs = [input_path]
    elif input_path.is_dir():
        pdfs = sorted(input_path.glob("*.pdf"), key=natural_sort_key)
    else:
        print(f"Error: {input_path} is not a PDF or directory.")
        sys.exit(1)

    if not pdfs:
        print("No PDF files found.")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  Academic PDF Cleaner — Script 1 (First Pass)")
    print(f"  Files: {len(pdfs)} | Output: {output_dir}")
    print(f"{'='*60}\n")

    all_stats = []
    for i, pdf in enumerate(pdfs, 1):
        print(f"[{i}/{len(pdfs)}] {pdf.name}")
        stats = process_pdf(str(pdf), str(output_dir))
        all_stats.append(stats)
        print()

    # Summary
    successful = [s for s in all_stats if "error" not in s]
    print(f"{'='*60}")
    print(f"  Done: {len(successful)}/{len(all_stats)} files processed")
    if successful:
        total_chunks = sum(s["chunks"] for s in successful)
        avg_reduction = sum(s.get("reduction_pct", 0) for s in successful) / len(successful)
        print(f"  Total chunks: {total_chunks}")
        print(f"  Avg reduction: {avg_reduction:.1f}%")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()