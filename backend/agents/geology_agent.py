from agents.rag_agent import run as rag_run


def run(f):
    query = 'slope stability rainfall soil moisture pore pressure field monitoring'
    if abs(f.get('tilt_deg', 0) or 0) >= 2 or abs(f.get('displacement_cm', 0) or 0) >= 2:
        query += ' displacement movement tilt accelerometer'
    return rag_run(query, category='geology', top_k=2)
