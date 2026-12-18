"""Deterministic assessment plus optional read-only scientific agents."""
from agents import sensor_agent, rain_agent, movement_agent, explanation_agent
from agents.scientific_reasoning import run_reasoning, select_roles, cite


# TERRAWATCH_AUTO_ALERT_V1: automatic jobs can explicitly disable cloud reasoning.
def run(assessment, *, llm_enabled=None):
    f = assessment['features']
    notes = {'sensor_agent': sensor_agent.run(f), 'rain_agent': rain_agent.run(f),
             'movement_agent': movement_agent.run(f)}
    queries = {
        'movement': 'slope deformation displacement tilt acceleration slope movement monitoring limitations',
        'hydrology': 'soil wetness rainfall infiltration pore water pressure slope instability measurement limitations',
        'geology': 'slope stability rainfall moisture movement monitoring limitations',
        'historical': 'historical field monitoring rainfall antecedent moisture displacement slope failure'
    }
    roles = select_roles(f)
    role_queries = {role: (queries[role], 'historical' if role == 'historical' else 'geology') for role in roles}
    # Only selected measurements, not full DB rows, identifiers or credentials, go to optional Groq calls.
    measurements = {k: f.get(k) for k in ('moisture_pct', 'rain_wetness_pct', 'tilt_deg',
                    'displacement_cm', 'vibration', 'vibration_std', 'distance_fresh', 'quality')}
    observations = {'sensor_proxies': measurements, 'notes': dict(notes),
                    'prototype_only': True}
    # TERRAWATCH_MEMORY_V1: local history is kept separate from measurements and RAG evidence.
    import os
    from agents.agent_memory import note, cloud_context, empty
    memory = assessment.get('_agent_memory', empty('no_current_hardware_data'))
    memory_note = note(memory)
    notes['memory_agent'] = memory_note
    # Existing snapshot sharing is unchanged. Extra trend sharing is explicit opt-in only.
    if os.environ.get('TERRAWATCH_MEMORY_SHARE_WITH_LLM') == '1':
        context = cloud_context(memory)
        if context is not None:
            observations['recorded_same_run_trends'] = context
    outcome = run_reasoning('Provide scientific context for this prototype snapshot, not a hazard decision.',
                            observations, role_queries, enabled=llm_enabled)
    for role in roles:
        category = 'historical' if role == 'historical' else 'geology'
        rows = [r for r in outcome['sources'] if r['category'] == category]
        sources_text = ' '.join(f"[{cite(r)}] {r['title']}" +
                                (f" (PDF page {r['page']})" if r.get('page') else '') for r in rows)
        notes[f'{category}_agent'] = sources_text or 'No matching scientific evidence.'
        agent = outcome['agent_results'][role]
        if agent['claim']:
            notes[f'{role}_llm_agent'] = 'AI interpretation: ' + agent['claim']['interpretation'] + ' [' + agent['claim']['source_id'] + ']'
    notes['evidence_verification_agent'] = ('Exact excerpts and citation membership checked; optional AI review: '
                                            + outcome['verification_status'] + '. Not independent factual validation.')
    return {'explanation': explanation_agent.run(assessment, notes) + ' ' + memory_note,
            'sub_agent_notes': notes, 'agent_memory': memory, **outcome}
