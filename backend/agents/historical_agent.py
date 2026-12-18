from agents.rag_agent import run as rag_run


def run(f):
    query = 'historical field monitoring displacement rainfall soil moisture landslide'
    if (f.get('moisture_pct', 0) or 0) >= 70:
        query += ' antecedent wet conditions Oso moisture precipitation'
    result = rag_run(query, category='historical', top_k=2)
    result['text'] = 'Historical reference only; no current event or site match established. ' + result['text']
    return result
