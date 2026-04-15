"""
generate_ner_annotations.py
----------------------------
Recorre todas las carpetas de articulos en `cleaned/`, lee los chunks
de cada articulo y genera anotaciones NER estilo Doccano en formato JSONL.

v3 — sin expansion de terminos:
  Usa unicamente los terminos exactos del diccionario, sin generar
  plurales, variantes con/sin guion ni caracteres griegos.
  Esto reduce el ruido en las anotaciones.

Salida:
  - ner_annotations.jsonl  -> Un ejemplo por chunk (formato Doccano/HuggingFace NER)
  - annotation_stats.json  -> Estadisticas del proceso

Uso:
  python generate_ner_annotations.py \
    --corpus_dir "C:/ruta/a/cleaned" \
    --output_dir "C:/ruta/a/output" \
    --dictionary "C:/ruta/a/dictionary.json" \
    --negative_ratio 0.05
"""

import re
import json
import random
import argparse
from pathlib import Path


# ---------------------------------------------------------------------------
# Carga del diccionario externo
# ---------------------------------------------------------------------------

def load_dictionary(dict_path: str) -> dict:
    """Carga el dictionary.json y retorna {LABEL: [terminos]}."""
    with open(dict_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    entities = {}
    if "entities" in raw:
        for label, data in raw["entities"].items():
            if isinstance(data, dict) and "terms" in data:
                entities[label] = data["terms"]
            elif isinstance(data, list):
                entities[label] = data
    else:
        for label, terms in raw.items():
            if label == "metadata":
                continue
            if isinstance(terms, list):
                entities[label] = terms

    return entities


# ---------------------------------------------------------------------------
# Compilacion de patrones regex — terminos exactos unicamente
# ---------------------------------------------------------------------------

def build_patterns(entities: dict) -> list:
    """
    Construye lista de (compiled_pattern, label, term_length).
    Ordenada por longitud descendente para que terminos largos tengan
    prioridad sobre terminos cortos.

    - Siglas puras en MAYUSCULAS (2-6 chars): case-sensitive + word boundary
    - Todos los demas: case-insensitive + word boundary
    Sin ninguna expansion de variantes.
    """
    patterns = []
    for label, terms in entities.items():
        for term in terms:
            if not term or not term.strip():
                continue
            term = term.strip()

            if term.isupper() and 2 <= len(term) <= 6 and term.isalpha():
                # Siglas: case-sensitive
                pattern = re.compile(r'\b' + re.escape(term) + r'\b')
            else:
                # Todo lo demas: case-insensitive
                pattern = re.compile(r'\b' + re.escape(term) + r'\b', re.IGNORECASE)

            patterns.append((pattern, label, len(term)))

    # Terminos largos primero para evitar solapamientos
    patterns.sort(key=lambda x: -x[2])
    return patterns


# ---------------------------------------------------------------------------
# Anotacion de texto
# ---------------------------------------------------------------------------

def annotate_text(text: str, patterns: list) -> list:
    """
    Retorna lista de [start, end, label] sin solapamientos.
    Usa mascara de posiciones ocupadas para evitar overlaps.
    """
    occupied    = [False] * len(text)
    annotations = []

    for pattern, label, _ in patterns:
        for match in pattern.finditer(text):
            s, e = match.start(), match.end()
            if not any(occupied[s:e]):
                annotations.append([s, e, label])
                for i in range(s, e):
                    occupied[i] = True

    annotations.sort(key=lambda x: x[0])
    return annotations


# ---------------------------------------------------------------------------
# Procesamiento del corpus
# ---------------------------------------------------------------------------

def process_corpus(corpus_dir: str, output_dir: str, dictionary_path: str,
                   negative_ratio: float = 0.05, seed: int = 42):
    corpus_path = Path(corpus_dir)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    jsonl_path = output_path / "ner_annotations.jsonl"
    stats_path = output_path / "annotation_stats.json"

    # Cargar diccionario
    entities_raw = load_dictionary(dictionary_path)
    print(f"Diccionario cargado: {len(entities_raw)} etiquetas")
    for label, terms in entities_raw.items():
        print(f"  {label:<40}: {len(terms)} terminos")

    # Compilar patrones (sin expansion)
    patterns = build_patterns(entities_raw)
    print(f"\nPatrones compilados: {len(patterns)} (terminos exactos, sin expansion)")
    print(f"Ratio de chunks negativos a conservar: {negative_ratio:.0%}\n")

    annotated_records = []
    negative_records  = []

    stats = {
        "total_articles": 0,
        "total_chunks_read": 0,
        "total_annotations": 0,
        "annotations_per_label": {label: 0 for label in entities_raw},
        "chunks_with_annotations": 0,
        "chunks_with_zero_annotations_found": 0,
        "chunks_with_zero_annotations_kept": 0,
        "negative_ratio_target": negative_ratio,
        "articles_processed": [],
    }

    article_dirs = sorted([d for d in corpus_path.iterdir() if d.is_dir()])

    for article_dir in article_dirs:
        chunks_dir = article_dir / "chunks"
        if not chunks_dir.exists():
            continue

        chunk_files = sorted(chunks_dir.glob("chunk_*.txt"))
        if not chunk_files:
            continue

        stats["total_articles"] += 1
        article_id          = article_dir.name
        article_chunk_count = 0

        for chunk_file in chunk_files:
            try:
                text = chunk_file.read_text(encoding="utf-8").strip()
            except Exception as e:
                print(f"  [ERROR] No se pudo leer {chunk_file}: {e}")
                continue

            if not text:
                continue

            chunk_id    = f"{article_id}_{chunk_file.stem}"
            annotations = annotate_text(text, patterns)
            record      = {"id": chunk_id, "text": text, "label": annotations}

            stats["total_chunks_read"] += 1
            article_chunk_count += 1

            if annotations:
                annotated_records.append(record)
                stats["chunks_with_annotations"] += 1
                stats["total_annotations"] += len(annotations)
                for _, _, label in annotations:
                    stats["annotations_per_label"][label] += 1
            else:
                negative_records.append(record)
                stats["chunks_with_zero_annotations_found"] += 1

        stats["articles_processed"].append({
            "article": article_id,
            "chunks":  article_chunk_count,
        })
        print(f"  [OK] {article_id}: {article_chunk_count} chunks")

    # Muestreo de chunks negativos
    random.seed(seed)
    n_keep         = min(max(1, int(len(negative_records) * negative_ratio)), len(negative_records))
    kept_negatives = random.sample(negative_records, n_keep) if negative_records else []
    stats["chunks_with_zero_annotations_kept"] = len(kept_negatives)

    # Combinar, ordenar y escribir
    all_records = sorted(annotated_records + kept_negatives, key=lambda r: r["id"])
    with open(jsonl_path, "w", encoding="utf-8") as out_f:
        for record in all_records:
            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")

    stats["total_chunks_output"] = len(all_records)
    stats["chunks_discarded"]    = (
        stats["chunks_with_zero_annotations_found"]
        - stats["chunks_with_zero_annotations_kept"]
    )
    stats["avg_annotations_per_annotated_chunk"] = round(
        stats["total_annotations"] / stats["chunks_with_annotations"], 2
    ) if stats["chunks_with_annotations"] > 0 else 0

    with open(stats_path, "w", encoding="utf-8") as sf:
        json.dump(stats, sf, indent=2, ensure_ascii=False)

    print("\n" + "=" * 65)
    print(f"RESUMEN:")
    print(f"  Articulos procesados              : {stats['total_articles']}")
    print(f"  Chunks leidos (total)             : {stats['total_chunks_read']}")
    print(f"  Chunks con anotaciones            : {stats['chunks_with_annotations']}")
    print(f"  Chunks sin anotaciones (total)    : {stats['chunks_with_zero_annotations_found']}")
    print(f"  Chunks negativos conservados       : {stats['chunks_with_zero_annotations_kept']}")
    print(f"  Chunks descartados                : {stats['chunks_discarded']}")
    print(f"  Chunks en salida final            : {stats['total_chunks_output']}")
    print(f"  Anotaciones totales               : {stats['total_annotations']}")
    print(f"  Promedio anotaciones/chunk         : {stats['avg_annotations_per_annotated_chunk']}")
    print(f"\nAnotaciones por etiqueta:")
    for label, count in sorted(stats["annotations_per_label"].items(), key=lambda x: -x[1]):
        bar = "█" * min(50, count // 20)
        print(f"    {label:<40} : {count:>6}  {bar}")
    print(f"\nArchivos generados:")
    print(f"  {jsonl_path}")
    print(f"  {stats_path}")
    print("=" * 65)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Genera anotaciones NER — terminos exactos, sin expansion"
    )
    parser.add_argument("--corpus_dir",     type=str,   required=True)
    parser.add_argument("--output_dir",     type=str,   required=True)
    parser.add_argument("--dictionary",     type=str,   required=True)
    parser.add_argument("--negative_ratio", type=float, default=0.05)
    args = parser.parse_args()

    print(f"Corpus          : {args.corpus_dir}")
    print(f"Salida          : {args.output_dir}")
    print(f"Diccionario     : {args.dictionary}")
    print(f"Ratio negativos : {args.negative_ratio:.0%}\n")

    process_corpus(args.corpus_dir, args.output_dir, args.dictionary, args.negative_ratio)