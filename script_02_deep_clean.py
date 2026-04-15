#!/usr/bin/env python3
"""
script_02_deep_clean.py — Second-Pass Cleaner
===============================================
Processes the output of script_01_clean.py:
  1. Removes everything between <<TABLE_START>> and <<TABLE_END>> markers
  2. Applies publisher-specific patterns from config JSON
  3. Final quality pass (short lines, orphaned text, etc.)
  4. Re-generates BERT chunks from the final cleaned text

Usage:
  python script_02_deep_clean.py ./output_clean/
  python script_02_deep_clean.py ./output_clean/ --config patterns.json
"""

import sys
import re
import json
import argparse
from pathlib import Path

# ── Import chunker ──
from patterns.mod_chunker import chunk_text


# ═══════════════════════════════════════════════════════════════════════
# TABLE MARKER REMOVAL
# ═══════════════════════════════════════════════════════════════════════

TABLE_BLOCK = re.compile(r'<<TABLE_START>>.*?<<TABLE_END>>', re.DOTALL)

def remove_marked_tables(text: str) -> str:
    """Strip everything between <<TABLE_START>> and <<TABLE_END>> markers."""
    return TABLE_BLOCK.sub('', text)


# ═══════════════════════════════════════════════════════════════════════
# PUBLISHER PATTERN CLEANING (from external JSON)
# ═══════════════════════════════════════════════════════════════════════

def load_patterns(config_path: str) -> list:
    """Load regex patterns from JSON config file."""
    if not config_path or not Path(config_path).exists():
        return []
    with open(config_path, 'r') as f:
        data = json.load(f)
    return data.get("patterns", [])


def apply_patterns(text: str, patterns: list) -> str:
    """Apply each regex pattern (as removal or replacement)."""
    for p in patterns:
        flags = re.MULTILINE | re.IGNORECASE if p.get("ignorecase", True) else re.MULTILINE
        if p.get("dotall", False):
            flags |= re.DOTALL
        try:
            text = re.sub(p["regex"], p.get("replacement", ""), text, flags=flags)
        except re.error as e:
            print(f"  ⚠ Bad regex pattern: {p['regex']} — {e}")
    return text


# ═══════════════════════════════════════════════════════════════════════
# QUALITY PASS
# ═══════════════════════════════════════════════════════════════════════

def quality_pass(text: str) -> str:
    """Final cleanup: remove orphan lines, fix spacing, remove residual noise."""
    lines = text.split('\n')
    clean = []
    for line in lines:
        stripped = line.strip()
        # Skip very short orphan lines (likely artifacts)
        if 0 < len(stripped) < 5 and not stripped[-1] in '.!?':
            continue
        # Skip leftover marker fragments
        if '<<TABLE' in stripped or 'TABLE>>' in stripped:
            continue
        clean.append(line)

    text = '\n'.join(clean)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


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
    parser = argparse.ArgumentParser(description="Second-pass table & artifact remover")
    parser.add_argument("input_dir", help="Directory from script_01 output")
    parser.add_argument("--config", "-c", default="patterns.json", help="Publisher patterns JSON")
    parser.add_argument("--output", "-o", default=None, help="Output dir (default: in-place)")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    patterns = load_patterns(args.config)

    # Find all *_cleaned.txt files from script 1
    cleaned_files = sorted(input_dir.rglob("*_cleaned.txt"), key=natural_sort_key)
    if not cleaned_files:
        print("No *_cleaned.txt files found. Run script_01_clean.py first.")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  Deep Cleaner — Script 2 (Second Pass)")
    print(f"  Files: {len(cleaned_files)} | Patterns: {len(patterns)}")
    print(f"{'='*60}\n")

    total_chunks = 0

    for f in cleaned_files:
        name = f.stem.replace("_cleaned", "")
        print(f"  Processing: {name}")

        text = f.read_text(encoding="utf-8")
        original_len = len(text)

        # Step 1: Remove marked tables
        text = remove_marked_tables(text)

        # Step 2: Apply publisher patterns
        if patterns:
            text = apply_patterns(text, patterns)

        # Step 3: Quality pass
        text = quality_pass(text)

        # Save final text
        out_dir = Path(args.output) if args.output else f.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{name}_final.txt"
        out_path.write_text(text, encoding="utf-8")

        reduction = (1 - len(text) / max(original_len, 1)) * 100

        # Step 4: Re-generate chunks from final text
        chunks = chunk_text(text)
        total_chunks += len(chunks)

        chunks_dir = out_dir / "chunks"
        chunks_dir.mkdir(exist_ok=True)

        # Clear old chunks first
        for old_chunk in chunks_dir.glob("chunk_*.txt"):
            old_chunk.unlink()

        # Write new chunks
        for i, chunk in enumerate(chunks, 1):
            (chunks_dir / f"chunk_{i:03d}.txt").write_text(chunk, encoding="utf-8")

        print(f"    {original_len:,} → {len(text):,} chars (-{reduction:.1f}%) | {len(chunks)} chunks\n")

    print(f"{'='*60}")
    print(f"  Done: {len(cleaned_files)} files processed")
    print(f"  Total chunks: {total_chunks}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()