"""Scientific keyword + semantic retrieval; independent of hazard inference."""
import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from config.settings import settings

logger = logging.getLogger(__name__)
MODEL_ID = 'sentence-transformers/all-MiniLM-L6-v2'
ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / 'semantic_model'
INDEX_FILE = ROOT / 'scientific_vectors.npz'


def _corpus():
    path = Path(settings.KNOWLEDGE_BASE_DIR) / 'scientific_sources.json'
    if not path.is_file():
        return [], ''
    raw = path.read_bytes()
    docs = json.loads(raw.decode('utf-8'))
    pdf_path = path.with_name('pdf_chunks.json')
    if pdf_path.is_file():
        pdf_raw = pdf_path.read_bytes()
        pdf_docs = json.loads(pdf_raw.decode('utf-8'))
        if pdf_docs:
            docs.extend(pdf_docs)
            raw = raw + b'\x00PDF_CORPUS\x00' + pdf_raw
    return docs, hashlib.sha256(raw).hexdigest()


def _text(d):
    return d['title'] + ' ' + d['text'].split(' Reference: ')[0]


@lru_cache(maxsize=1)
def _encoder():
    from sentence_transformers import SentenceTransformer
    # Downloads only occur in the explicit build command, not in API requests.
    return SentenceTransformer(str(MODEL_DIR), device='cpu', local_files_only=True)


def build_index():
    from sentence_transformers import SentenceTransformer
    docs, digest = _corpus()
    if not docs:
        raise RuntimeError('No scientific documents found.')
    if MODEL_DIR.is_dir():
        model = _encoder()
    else:
        model = SentenceTransformer(MODEL_ID, device='cpu')
        model.save(str(MODEL_DIR))
    vectors = model.encode([_text(d) for d in docs], normalize_embeddings=True,
                           convert_to_numpy=True, show_progress_bar=True)
    _encoder.cache_clear()
    temp = INDEX_FILE.with_suffix('.tmp.npz')
    np.savez_compressed(temp, vectors=vectors, digest=np.array(digest), model=np.array(MODEL_ID))
    temp.replace(INDEX_FILE)
    print(f'Indexed {len(docs)} scientific entries; {vectors.shape[1]} dimensions.')
    print('Local index:', INDEX_FILE)


@lru_cache(maxsize=1)
def _vectors(digest, mtime):
    with np.load(INDEX_FILE, allow_pickle=False) as stored:
        if stored['digest'].item() != digest or stored['model'].item() != MODEL_ID:
            raise ValueError('Scientific corpus changed. Rebuild the semantic index.')
        return stored['vectors']


def _semantic(query, digest, indices, count):
    if not MODEL_DIR.is_dir() or not INDEX_FILE.is_file():
        return None
    try:
        mat = _vectors(digest, INDEX_FILE.stat().st_mtime_ns)
        if mat.ndim != 2 or len(mat) != count or not np.isfinite(mat).all():
            raise ValueError('Invalid vector index.')
        q = _encoder().encode([query], normalize_embeddings=True, convert_to_numpy=True)[0]
        scores = mat[indices] @ q
        if not np.isfinite(scores).all():
            raise ValueError('Invalid semantic scores.')
        return scores
    except Exception as exc:
        logger.warning('Semantic retrieval unavailable; using keyword retrieval: %s', exc)
        return None


def retrieve(query, top_k=3, category=None):
    all_docs, digest = _corpus()
    if not str(query).strip() or top_k <= 0:
        return []
    indices = [i for i, d in enumerate(all_docs) if category is None or d['category'] == category]
    docs = [all_docs[i] for i in indices]
    if not docs:
        return []
    try:
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words='english', sublinear_tf=True)
        matrix = vectorizer.fit_transform([_text(d) for d in docs])
        lexical = cosine_similarity(vectorizer.transform([query]), matrix)[0]
    except ValueError:
        lexical = np.zeros(len(docs))
    keyword_rank = [i for i in sorted(range(len(docs)), key=lambda i: -lexical[i]) if lexical[i] > 0]
    semantic = _semantic(query, digest, indices, len(all_docs))
    if semantic is None:
        return [{**docs[i], 'score': float(lexical[i]), 'keyword_score': float(lexical[i]),
                 'semantic_score': None, 'retrieval_mode': 'keyword'} for i in keyword_rank[:top_k]]
    # 0.25 is an initial retrieval cutoff, not a validated threshold.
    semantic_rank = [i for i in sorted(range(len(docs)), key=lambda i: -semantic[i]) if semantic[i] >= 0.25]
    # Reciprocal rank fusion; scores are rankings, not probabilities.
    fused = {}
    for ranking in (keyword_rank, semantic_rank):
        for rank, i in enumerate(ranking, 1):
            fused[i] = fused.get(i, 0.0) + 1.0 / (60 + rank)
    return [{**docs[i], 'score': float(fused[i]), 'keyword_score': float(lexical[i]),
             'semantic_score': float(semantic[i]), 'retrieval_mode': 'hybrid'}
            for i in sorted(fused, key=lambda i: (-fused[i], -semantic[i], i))[:top_k]]


def retrieve_context_text(query, top_k=3, category=None):
    return '\n\n'.join(f"[{r['source']}#{r['chunk_id']}] {r['text']}" for r in retrieve(query, top_k, category)) or 'No matching scientific evidence.'


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--build', action='store_true')
    args = parser.parse_args()
    if args.build:
        build_index()
    else:
        parser.error('Use --build to download the encoder and create the local scientific index.')
