"""Ingest trusted, text-based scientific PDFs into TerraWatch's local RAG corpus."""
import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from config.settings import settings

ROOT = Path(settings.KNOWLEDGE_BASE_DIR)
PDF_ROOT = ROOT / 'papers'
OUTPUT = ROOT / 'pdf_chunks.json'
CATEGORIES = ('geology', 'historical')


def clean(text):
    text = unicodedata.normalize('NFKC', text).replace('\u00ad', '')
    text = re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', text)
    return ' '.join(text.split())


def chunks(text, size=100, overlap=20):
    words = text.split()
    for start in range(0, len(words), size-overlap):
        end = min(start+size, len(words))
        yield ' '.join(words[start:end])
        if end == len(words):
            break


def metadata(path, doc):
    info = doc.metadata or {}
    sidecar = path.with_suffix('.json')
    supplied = json.loads(sidecar.read_text(encoding='utf-8-sig')) if sidecar.exists() else {}
    if not isinstance(supplied, dict):
        raise ValueError('Metadata sidecar must be a JSON object.')
    title = supplied.get('title') or info.get('title') or path.stem
    authors = supplied.get('authors') or info.get('author') or ''
    url = supplied.get('source_url') or ''
    if not isinstance(url, str) or (url and (urlsplit(url).scheme not in ('http','https') or not urlsplit(url).netloc)):
        raise ValueError('source_url must be a valid http(s) URL or empty.')
    if isinstance(authors, list):
        authors = ', '.join(map(str, authors))
    return {'title': clean(str(title)), 'authors': clean(str(authors)), 'source_url': url,
            'doi': str(supplied.get('doi') or ''), 'year': supplied.get('year'),
            'metadata_origin': 'sidecar_and_pdf_metadata' if sidecar.exists() else 'pdf_metadata_or_filename'}


def ingest():
    import pymupdf
    all_chunks, seen, failures = [], set(), []
    count = 0
    for category in CATEGORIES:
        folder = PDF_ROOT / category
        folder.mkdir(parents=True, exist_ok=True)
        for path in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
            if not path.is_file() or path.suffix.lower() != '.pdf':
                continue
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest in seen:
                    print(f'Skipped duplicate PDF: {category}/{path.name}')
                    continue
                slug = re.sub(r'[^a-z0-9]+', '_', path.stem.lower()).strip('_')[:48] or 'paper'
                source = f'pdf_{slug}_{digest[:16]}'
                rows, blank = [], []
                with pymupdf.open(path) as doc:
                    if doc.needs_pass:
                        raise ValueError('Password-protected PDF')
                    meta = metadata(path, doc)
                    for page_no, page in enumerate(doc, 1):
                        text = clean(page.get_text('text', sort=True))
                        if not text:
                            blank.append(page_no)
                            continue
                        for i, chunk in enumerate(chunks(text), 1):
                            rows.append({**meta, 'source': source, 'chunk_id': f'p{page_no}-c{i}',
                                'category': category, 'page': page_no, 'filename': path.name,
                                'sha256': digest, 'evidence_type': 'user_supplied_pdf_text', 'text': chunk})
                if not rows:
                    raise ValueError('No extractable text; OCR or a searchable PDF is required.')
                if blank:
                    print(f'Warning: {path.name}: no text on PDF pages {blank}; skipped.')
                all_chunks.extend(rows)
                seen.add(digest)
                count += 1
                print(f'{category}/{path.name}: {len(rows)} chunks')
            except Exception as exc:
                failures.append(f'{category}/{path.name}: {exc}')
    if failures:
        for failure in failures:
            print('ERROR:', failure)
        raise SystemExit('Ingestion aborted. Previous corpus and index were left intact. Fix or remove the affected PDFs.')
    if not count and OUTPUT.exists():
        raise SystemExit('No PDFs found. Existing PDF corpus retained; put papers in the category folders.')
    if not count:
        print('No PDFs found. Add searchable PDFs to', PDF_ROOT)
        return
    temp = OUTPUT.with_suffix('.tmp')
    temp.write_text(json.dumps(all_chunks, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temp.replace(OUTPUT)
    print(f'Ingested {count} unique PDFs, {len(all_chunks)} page-linked chunks.')
    print('Curated summaries unchanged. Next: python -m rag.retriever --build')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    ingest()


if __name__ == '__main__':
    main()
