#!/usr/bin/env python3
"""
STEP 2 - LOAD INTO THE SYSTEM (run after the counselor has reviewed review.csv)

Keeps ONLY chunks that are not auto-excluded and are marked approved = Y in
review.csv, uses the counselor's "lay_text" when filled in, and stores them in
the SAME ChromaDB collection your app reads from.

Put this file in  <project root>/scripts/  and run from the project root:

  python scripts/ingest_chunks.py --check      # health check, changes nothing
  python scripts/ingest_chunks.py --dry-run    # shows what would be loaded
  python scripts/ingest_chunks.py              # load (replaces old seeded chunks)
  python scripts/ingest_chunks.py --wipe       # delete the whole collection first

By default it imports the client, embedding function and collection name from
app/services/rag_service.py, so it cannot drift away from the app's settings.
If that import fails it falls back to the values found in your audit:
  collection  emora_knowledge_base
  chroma path ./data/chroma
  embeddings  nomic-embed-text @ http://localhost:11434/api/embeddings

Distance metric: the collection MUST use cosine distance. ChromaDB's default is
L2, which makes the app's "similarity = 1 - distance" score wrong and can make
every result fall under RELEVANCE_THRESHOLD. An EMPTY collection is recreated
with cosine automatically; a non-empty one needs --wipe.
"""
import argparse, collections, csv, io, json, re, sys
from pathlib import Path

FALLBACK_COLLECTION = "emora_knowledge_base"


# ------------------------------------------------------------ data prep ----
def load(chunks_path: Path, review_path: Path):
    chunks = [json.loads(l) for l in open(chunks_path, encoding="utf-8")]
    review = {}
    if review_path.exists():
        raw = review_path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Saved from Excel as plain "CSV (Comma delimited)" -> Windows encoding.
            # Read it anyway, but warn: re-save as "CSV UTF-8" to protect lay_text.
            text = raw.decode("cp1252", errors="replace")
            print("WARNING: review.csv is not UTF-8 (Excel plain CSV). Read as Windows-1252.\n"
                  "         Re-save it as 'CSV UTF-8 (Comma-delimited)' to avoid damaged text.")
        import io
        for row in csv.DictReader(io.StringIO(text, newline="")):
            review[row["id"]] = row
    keep, skipped = [], {"excluded": 0, "not_approved": 0}
    for c in chunks:
        if c["exclude_reason"]:
            skipped["excluded"] += 1
            continue
        r = review.get(c["id"], {})
        if (r.get("approved") or "").strip().upper() != "Y":
            skipped["not_approved"] += 1
            continue
        lay = (r.get("lay_text") or "").strip()
        c["final_text"] = lay if lay else c["text"]
        c["rewritten_by_counselor"] = bool(lay)
        keep.append(c)
    return keep, skipped


# ------------------------------------------------- cleaning + topic labels ---
# Page ranges of the five skills in "Doing What Matters in Times of Stress".
# (first_page, last_page, topic title, plain description used to help retrieval)
DWM_TOPICS = [
    (16, 54,  "Grounding yourself",
     "calming down when stressed, anxious or panicking: slow breathing, noticing your body and surroundings"),
    (55, 81,  "Unhooking from difficult thoughts and feelings",
     "dealing with worrying, self-critical or repeating thoughts, guilt and strong feelings"),
    (82, 99,  "Acting on your values",
     "doing meaningful actions when feeling low, stuck or unmotivated"),
    (100, 107, "Being kind",
     "kindness to yourself and others, coping with self-criticism"),
    (108, 123, "Making room for difficult feelings",
     "accepting and making space for painful emotions instead of fighting them"),
    (124, 999, "Summary of the five skills",
     "a quick reminder of grounding, unhooking, values, kindness and making room"),
]
MODULE_TITLES = {
    "ECP": "Essential care and communication", "DEP": "Depression",
    "CMH": "Child and adolescent mental health", "SUI": "Self-harm and suicide",
    "OTH": "Other significant mental health complaints",
}
RUNNING_HEADER = re.compile(
    r"\bPart \d:?\s+(?:GROUNDING|UNHOOKING|ACTING ON YOUR VALUES|BEING KIND|MAKING ROOM)\b")
UPPER_RUN = re.compile(r"(?:\b[A-Z][A-Z’']{0,12}\b\s+){2,}\b[A-Z][A-Z’']{0,12}\b")


def start_page(c):
    m = re.match(r"\d+", str(c["pages"]))
    return int(m.group(0)) if m else 0


def enrich(keep):
    """1) remove repeated page headers and garbled illustration text (self-help guide only)
       2) put a short topic label in front of every chunk."""
    dwm = [c for c in keep if c["source_id"] == "dwm" and not c["rewritten_by_counselor"]]
    body = " ".join(c["final_text"] for c in dwm)
    vocab = set(w.lower() for w in re.findall(r"\b[a-z]{2,}\b", body))

    def bad(tok):
        if tok in ("I", "A"):
            return False
        return len(tok) == 1 or tok.lower().replace("’", "'") not in vocab

    def drop_garble(m):
        toks = m.group(0).split()
        n = sum(bad(t) for t in toks)
        return " " if (n >= 2 and n / len(toks) >= 0.5) else m.group(0)

    removed = 0
    for c in keep:
        text = c["final_text"]
        if c["source_id"] == "dwm" and not c["rewritten_by_counselor"]:
            before = len(text)
            text = RUNNING_HEADER.sub(" ", text)
            text = UPPER_RUN.sub(drop_garble, text)
            text = re.sub(r"\s+", " ", text).strip()
            removed += before - len(text)
        if c["source_id"] == "dwm":
            sp = start_page(c)
            title, desc = next(((t, d) for a, b, t, d in DWM_TOPICS if a <= sp <= b),
                               ("Self-help skills", "coping with stress"))
            c["topic_title"] = title
            head = f"[Topic: {title} - {desc}]"
        else:
            title = MODULE_TITLES.get(c["topic"], c["topic"])
            c["topic_title"] = title
            head = f"[Topic: {title}]"
        c["final_text"] = head + "\n" + text
    return removed


def build_records(keep):
    """Metadata uses the SAME keys the app already writes/reads
    (document_id, title, source, chunk_index) plus extra keys for filtering."""
    ids, docs, metas = [], [], []
    counters = {}
    for c in keep:
        n = counters.get(c["source_id"], 0)
        counters[c["source_id"]] = n + 1
        ids.append(c["id"])
        docs.append(c["final_text"])
        metas.append({
            "document_id": f"seed-{c['source_id']}",
            "title": c["source"],                              # e.g. "WHO mhGAP Intervention Guide v2.0"
            "source": f"{c['year']}, p. {c['pages']}",         # shown after the title in the prompt
            "chunk_index": n,
            "origin": "seed",                                  # lets us refresh without touching admin uploads
            "category": c["category"],
            "topic": c.get("topic_title", c["topic"]),
            "audience": c["audience"],
            "year": int(c["year"]),
            "license": c["license"],
            "language": c["language"],
            "counselor_rewritten": bool(c["rewritten_by_counselor"]),
        })
    return ids, docs, metas


# ------------------------------------------------------- chroma plumbing ---
def get_client_and_ef(args):
    """Prefer the app's own helpers; fall back to audit values."""
    try:
        sys.path.insert(0, str(Path.cwd()))
        from app.services import rag_service as rs
        client = rs._get_chroma_client()
        ef = rs._get_embedding_function()
        name = getattr(rs, "CHROMA_COLLECTION_NAME", FALLBACK_COLLECTION)
        return client, ef, name, "app/services/rag_service.py"
    except Exception as e:
        print(f"(could not import the app's rag_service: {e!r}\n using fallback settings)")
        import chromadb
        from chromadb.utils.embedding_functions import OllamaEmbeddingFunction
        client = chromadb.PersistentClient(path=args.chroma_path)
        ef = OllamaEmbeddingFunction(url=f"{args.ollama_url}/api/embeddings",
                                     model_name=args.model)
        return client, ef, args.collection or FALLBACK_COLLECTION, "fallback"


def metric_of(col):
    md = col.metadata or {}
    return md.get("hnsw:space", "l2 (default)")


def open_collection(client, ef, name, wipe):
    if wipe:
        try:
            client.delete_collection(name)
            print(f"collection '{name}' deleted")
        except Exception:
            pass
    col = None
    try:
        col = client.get_collection(name, embedding_function=ef)
    except Exception:
        col = None
    if col is not None and metric_of(col) != "cosine":
        if col.count() == 0:
            print(f"empty collection used '{metric_of(col)}' distance -> recreating with cosine")
            client.delete_collection(name)
            col = None
        else:
            sys.exit(f"!! '{name}' has {col.count()} chunks and uses {metric_of(col)} "
                     "distance. Re-run with --wipe (deletes everything in it, "
                     "including admin uploads).")
    if col is None:
        col = client.get_or_create_collection(
            name, embedding_function=ef, metadata={"hnsw:space": "cosine"})
    return col


def run_check(client, ef, name, mode):
    print(f"mode: {mode}\ncollection name used by the app: {name}")
    for c in client.list_collections():
        cname = getattr(c, "name", c)
        col = client.get_collection(cname, embedding_function=ef)
        print(f" - {cname}: {col.count()} chunks, metric = {metric_of(col)}")
    try:
        v = ef(["test sentence"])[0]
        print(f"embedding test OK: dimension {len(v)} (nomic-embed-text should be 768)")
    except Exception as e:
        print(f"!! EMBEDDING FAILED (is Ollama running? model pulled?): {e!r}")
        print("   The app swallows this error and silently runs without RAG.")


# ------------------------------------------------------------------ main ---
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", default="data/rag/chunks.jsonl")
    ap.add_argument("--review", default="data/rag/review.csv")
    ap.add_argument("--collection", default=None)
    ap.add_argument("--chroma-path", default="./data/chroma")
    ap.add_argument("--ollama-url", default="http://localhost:11434")
    ap.add_argument("--model", default="nomic-embed-text")
    ap.add_argument("--wipe", action="store_true", help="delete the whole collection first")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true", help="health check only")
    a = ap.parse_args()

    if a.check:
        client, ef, name, mode = get_client_and_ef(a)
        run_check(client, ef, name, mode)
        return

    keep, skipped = load(Path(a.chunks), Path(a.review))
    removed_chars = enrich(keep)
    print(f"Will load: {len(keep)} chunks")
    print(f"Skipped  : {skipped['excluded']} auto-excluded, "
          f"{skipped['not_approved']} not approved yet")
    by = {}
    for c in keep:
        k = (c["source_id"], c["category"])
        by[k] = by.get(k, 0) + 1
    for k, v in sorted(by.items()):
        print(f"   {k[0]:14s} category={k[1]:17s} {v}")
    print(f"Cleaning removed {removed_chars} characters of page headers / garbled captions "
          f"and added topic labels")
    if any(c["category"] == "crisis_reference" for c in keep):
        print("\nNOTE: 'crisis_reference' chunks are loaded but the app's search() must filter"
              "\n      them out (see the prompt for rag_service.py). Approve them only if"
              "\n      that filter is in place.")
    if a.dry_run or not keep:
        print("\n(dry run / nothing to load - database untouched)")
        return

    client, ef, name, mode = get_client_and_ef(a)
    print(f"\nusing {mode}; collection = {name}")
    col = open_collection(client, ef, name, a.wipe)
    ids, docs, metas = build_records(keep)

    try:
        col.delete(where={"origin": "seed"})           # refresh only our own chunks
    except Exception:
        pass
    for s in range(0, len(ids), 25):                   # Chroma embeds via the app's own EF
        col.upsert(ids=ids[s:s+25], documents=docs[s:s+25], metadatas=metas[s:s+25])
        print(f"  stored {min(s+25, len(ids))}/{len(ids)}")
    print(f"\nDone. '{name}' now holds {col.count()} chunks (metric: {metric_of(col)}).")

    q = "I feel very anxious about my exams and cannot sleep"
    res = col.query(query_texts=[q], n_results=3)
    print(f"\nTest query: {q}")
    for d, m, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        print(f" - score {1 - dist:.2f} | {m.get('title')} ({m.get('source')}) | {d[:80]}...")


if __name__ == "__main__":
    main()