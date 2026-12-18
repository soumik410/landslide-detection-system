from rag.retriever import retrieve

def run(query,category=None,top_k=2):
    hits=retrieve(query,top_k,category)
    return {'text':' '.join(f"[{h['source']}#{h['chunk_id']}] {h['text']}" for h in hits) or 'No matching local evidence; do not infer a real event.', 'sources':hits}
