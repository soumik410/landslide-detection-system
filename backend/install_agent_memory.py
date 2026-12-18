"""Install TerraWatch persistent observational memory. Stop FastAPI first.
Works with the advanced agentic RAG upgrade, with or without the SHAP update.
No model, data source, alert logic, .env, or database schema changes.
"""
from pathlib import Path
from datetime import datetime
import os
import shutil

# Embedded modules are filled in when packaging.
MEMORY = '"""Persistent observational memory backed by existing hardware-only risk records.\n\nRead-only: no writes, new samples, training, risk decisions or alarm control.\n"""\nimport math\nfrom datetime import timedelta\nfrom statistics import median\nfrom sqlalchemy import func\nfrom database.models import RiskAssessment\n\nWINDOW_SECONDS = 120\nMAX_ROWS = 240\nEDGE = 5\nLIMIT = (\'Recorded prototype observations, not verified slope events. \'\n         \'Trends are descriptive, not forecasts or safety decisions. Relative measurements \'\n         \'from separately calibrated runs are not directly comparable.\')\nFIELDS = {\'moisture_pct\': \'soil wetness proxy (percentage points)\',\n          \'rain_wetness_pct\': \'rain-pad wetness proxy (percentage points)\',\n          \'tilt_deg\': \'relative tilt (degrees)\',\n          \'displacement_cm\': \'relative displacement (cm)\',\n          \'vibration\': \'gyro residual (degrees/s)\',\n          \'risk_score\': \'prototype indicator (points)\',\n          \'model_score\': \'experimental ML score (points)\'}\n\n\ndef finite(v):\n    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)\n\n\ndef empty(reason):\n    return {\'status\': reason, \'sample_count\': 0, \'trends\': {}, \'limitations\': LIMIT}\n\n\ndef current_memory(session, latest):\n    """As-of snapshot, bounded to the contiguous ready tail of this calibration run."""\n    if latest is None:\n        return empty(\'no_current_hardware_data\')\n    f = latest.features or {}\n    run_id = f.get(\'run_id\')\n    if f.get(\'source\') != \'hardware\' or not run_id:\n        return empty(\'hardware_only\')\n    if f.get(\'quality\') != \'ready\' or f.get(\'distance_fresh\') is not True:\n        return empty(\'degraded_snapshot\')\n    R = RiskAssessment\n    rows = (session.query(R).filter(R.features[\'source\'].as_string() == \'hardware\',\n                R.features[\'run_id\'].as_string() == run_id, R.id <= latest.id,\n                R.timestamp >= latest.timestamp - timedelta(seconds=WINDOW_SECONDS),\n                R.timestamp <= latest.timestamp).order_by(R.id.desc()).limit(MAX_ROWS).all())\n    tail = []\n    for row in rows:\n        x = row.features or {}\n        idx = x.get(\'sample_index\')\n        if (x.get(\'quality\') != \'ready\' or x.get(\'distance_fresh\') is not True\n                or not isinstance(idx, int) or isinstance(idx, bool)):\n            break\n        if tail:\n            previous = tail[-1]\n            dt = (previous.timestamp - row.timestamp).total_seconds()\n            if (previous.features[\'sample_index\'] - idx != 1 or not 0 <= dt <= 3):\n                break\n        tail.append(row)\n    tail.reverse()\n    result = empty(\'insufficient_history\')\n    result.update(sample_count=len(tail), run_id=run_id, assessment_id=latest.id)\n    if tail:\n        result.update(start=tail[0].timestamp.isoformat(), end=tail[-1].timestamp.isoformat(),\n                      span_seconds=round((tail[-1].timestamp-tail[0].timestamp).total_seconds(), 3))\n    if len(tail) < EDGE*2:\n        return result\n    def value(row, key):\n        return getattr(row, key) if key in (\'risk_score\', \'model_score\') else row.features.get(key)\n    for key, unit in FIELDS.items():\n        vals = [value(row, key) for row in tail]\n        if not all(finite(v) for v in vals):\n            continue\n        first, last = median(vals[:EDGE]), median(vals[-EDGE:])\n        result[\'trends\'][key] = {\'label\': unit, \'initial_median\': round(first, 4),\n                                 \'recent_median\': round(last, 4), \'delta\': round(last-first, 4)}\n    result[\'status\'] = \'ready\' if result[\'trends\'] else \'insufficient_history\'\n    return result\n\n\ndef prior_runs(session, current_run):\n    """Last three hardware run summaries; strictly historical, not agent evidence of a real event."""\n    R = RiskAssessment\n    run = R.features[\'run_id\'].as_string()\n    q = session.query(run.label(\'run_id\'), func.min(R.timestamp), func.max(R.timestamp),\n                      func.count(R.id), func.max(R.risk_score)).filter(\n        R.features[\'source\'].as_string() == \'hardware\', run.is_not(None), run != \'\')\n    if current_run:\n        q = q.filter(run != current_run)\n    return [{\'run_id\': r, \'first_record_utc\': start.isoformat(), \'last_record_utc\': end.isoformat(),\n             \'assessment_count\': count, \'peak_prototype_score\': peak, \'historical_only\': True}\n            for r, start, end, count, peak in q.group_by(run).order_by(func.max(R.id).desc()).limit(3).all()]\n\n\ndef note(memory):\n    if memory.get(\'status\') != \'ready\':\n        return (\'No sufficient contiguous, fresh hardware history for a trend estimate \'\n                f"({memory.get(\'status\', \'unavailable\')}). No simulated readings substituted.")\n    parts = [f"{v[\'label\']}: {v[\'initial_median\']:.3f} → {v[\'recent_median\']:.3f} (Δ {v[\'delta\']:+.3f})"\n             for v in memory[\'trends\'].values()]\n    return (f"Same-run memory: {memory[\'sample_count\']} consecutive recorded assessments over "\n            f"{memory[\'span_seconds\']:.1f} s; first/last five-sample medians. " + \'; \'.join(parts) + \'. \' + LIMIT)\n\n\ndef cloud_context(memory):\n    """Only de-identified current-run aggregates; no previous runs, IDs or timestamps."""\n    if memory.get(\'status\') != \'ready\':\n        return None\n    return {\'sample_count\': memory[\'sample_count\'], \'span_seconds\': memory[\'span_seconds\'],\n            \'trends\': memory[\'trends\'], \'limitations\': LIMIT}\n'
TESTS = '"""Isolated SQLite fixtures, never the user\'s live database or dashboard."""\nimport tempfile\nimport unittest\nfrom datetime import datetime, timedelta\nfrom pathlib import Path\nfrom sqlalchemy import create_engine\nfrom sqlalchemy.orm import Session\nfrom database.models import Base, RiskAssessment\nfrom agents.agent_memory import current_memory, prior_runs, note, cloud_context\n\nclass MemoryTests(unittest.TestCase):\n    def setUp(self):\n        self.tmp = tempfile.TemporaryDirectory()\n        self.url = \'sqlite:///\' + (Path(self.tmp.name)/\'test.db\').as_posix()\n        self.engine = create_engine(self.url)\n        Base.metadata.create_all(self.engine)\n        self.db = Session(self.engine)\n        self.start = datetime(2026, 1, 1)\n\n    def tearDown(self):\n        self.db.close(); self.engine.dispose(); self.tmp.cleanup()\n\n    def add(self, i, run=\'live\', source=\'hardware\', quality=\'ready\', dt=None, model=True):\n        row = RiskAssessment(timestamp=self.start+timedelta(seconds=i*.5 if dt is None else dt),\n            risk_score=float(i), model_score=float(i) if model else None, rule_score=0, risk_level=\'LOW\',\n            triggered_rules=[], features=dict(source=source, run_id=run, sample_index=i,\n            quality=quality, distance_fresh=quality==\'ready\', moisture_pct=float(i), rain_wetness_pct=1.,\n            tilt_deg=0.1, displacement_cm=.2, vibration=.3))\n        self.db.add(row); self.db.commit(); return row\n\n    def fill(self):\n        for i in range(1, 13): row=self.add(i)\n        return row\n\n    def test_trend_and_snapshot_cutoff(self):\n        row=self.fill(); self.add(13)\n        m=current_memory(self.db,row)\n        self.assertEqual(m[\'sample_count\'],12)\n        self.assertEqual(m[\'trends\'][\'moisture_pct\'][\'delta\'],7.)\n        self.assertIn(\'Same-run memory\',note(m))\n\n    def test_source_and_run_isolation(self):\n        self.add(1,run=\'old\'); self.add(1,run=\'sim\',source=\'simulation\')\n        self.add(1,source=\'replay\'); row=self.fill()\n        self.assertEqual(current_memory(self.db,row)[\'sample_count\'],12)\n        self.assertEqual([r[\'run_id\'] for r in prior_runs(self.db,\'live\')],[\'old\'])\n        self.assertEqual(current_memory(self.db,self.add(13,source=\'simulation\'))[\'status\'],\'hardware_only\')\n\n    def test_gaps_and_degraded(self):\n        self.fill(); row=self.add(14)\n        self.assertEqual(current_memory(self.db,row)[\'sample_count\'],1)\n        self.assertEqual(current_memory(self.db,self.add(15,quality=\'degraded_distance\'))[\'status\'],\'degraded_snapshot\')\n        row=self.add(16); self.assertEqual(current_memory(self.db,row)[\'sample_count\'],1)\n        row=self.add(17,dt=100); self.assertEqual(current_memory(self.db,row)[\'sample_count\'],1)\n\n    def test_no_data(self):\n        self.assertEqual(current_memory(self.db,None)[\'status\'],\'no_current_hardware_data\')\n        self.assertEqual(prior_runs(self.db,None),[])\n\n    def test_no_model_and_cloud_privacy(self):\n        for i in range(1,13): row=self.add(i,model=False)\n        m=current_memory(self.db,row); ctx=cloud_context(m)\n        self.assertNotIn(\'model_score\',ctx[\'trends\'])\n        for k in (\'run_id\',\'assessment_id\',\'start\',\'end\'):\n            self.assertNotIn(k,ctx)\n        self.assertIsNone(cloud_context(current_memory(self.db,None)))\n\n    def test_persists_after_reopening_database(self):\n        self.fill(); self.db.close(); self.engine.dispose()\n        self.engine=create_engine(self.url); self.db=Session(self.engine)\n        rows=prior_runs(self.db,\'new_run\')\n        self.assertEqual(rows[0][\'assessment_count\'],12)\n        self.assertTrue(rows[0][\'historical_only\'])\n\n    def test_window_bounded(self):\n        for i in range(1,250): row=self.add(i)\n        m=current_memory(self.db,row)\n        self.assertLessEqual(m[\'sample_count\'],240)\n        self.assertLessEqual(m[\'span_seconds\'],120)\n\nif __name__==\'__main__\': unittest.main()\n'
MARK = 'TERRAWATCH_MEMORY_V1'
ROUTE = '''

# TERRAWATCH_MEMORY_V1: on-demand local observational memory, not a safety assessment.
@router.get('/memory')
def read_agent_memory(request: Request, session: Session = Depends(get_session)):
    from agents.agent_memory import current_memory, prior_runs, empty, LIMIT
    status = request.app.state.monitor_status
    run_id = status.get('run_id')
    memory = empty('no_current_hardware_data')
    if status.get('source') == 'hardware' and run_id and hardware_current(status):
        latest = (session.query(RiskAssessment)
                  .filter(RiskAssessment.features['run_id'].as_string() == run_id,
                          RiskAssessment.features['source'].as_string() == 'hardware')
                  .order_by(RiskAssessment.id.desc()).first())
        memory = current_memory(session, latest)
    historical = prior_runs(session, run_id)
    if status.get('run_id') != run_id or not hardware_current(status):
        memory = empty('no_current_hardware_data')
    return {'current_run': memory, 'previous_hardware_runs': historical,
            'prototype_only': True, 'limitations': LIMIT}
'''

def main():
    here = Path.cwd()
    root = next((p for p in (here, here/'backend') if (p/'main.py').is_file() and (p/'agents/scientific_reasoning.py').is_file()), None)
    if root is None:
        raise SystemExit('Run from TerraWatch backend after installing agentic RAG. No changes.')
    if not (root/'database/models.py').is_file():
        raise SystemExit('Expected database schema not found. No changes.')
    staged = {}
    def read(p): return p.read_text(encoding='utf-8-sig')
    def stage(p, s):
        compile(s, str(p), 'exec')
        if not p.exists() or read(p) != s: staged[p] = s
    def new(p, s):
        if p.exists() and read(p) != s: raise SystemExit(f'Unexpected existing file {p}; no changes.')
        stage(p, s)
    def once(s, old, replacement, p):
        if s.count(old) != 1: raise SystemExit(f'Unexpected code in {p}; no changes. Inspect before merging.')
        return s.replace(old, replacement, 1)
    new(root/'agents/agent_memory.py', MEMORY)
    new(root/'tests/test_agent_memory.py', TESTS)
    p = root/'api/ai_routes.py'; s = read(p)
    if MARK not in s:
        if 'def hardware_current(status):' not in s or '    result = run_orchestrator(assessment)' not in s:
            raise SystemExit('Expected advanced agentic API not found. No changes.')
        old = '    session.rollback()  # no SQLite read transaction held while Groq processes the snapshot'
        patch = '''    # TERRAWATCH_MEMORY_V1: use only recorded history at or before this snapshot.
    from agents.agent_memory import current_memory, empty
    try:
        assessment['_agent_memory'] = current_memory(session, latest)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Local agent memory unavailable')
        assessment['_agent_memory'] = empty('unavailable')
'''
        s = once(s, old, patch+old, p)
        stage(p, s.rstrip()+ROUTE)
    p = root/'agents/orchestrator.py'; s = read(p)
    if MARK not in s:
        old = "    outcome = run_reasoning('Provide scientific context for this prototype snapshot, not a hazard decision.',"
        patch = '''    # TERRAWATCH_MEMORY_V1: local history is kept separate from measurements and RAG evidence.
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
'''
        s = once(s,old,patch+old,p)
        old = "    return {'explanation': explanation_agent.run(assessment, notes), 'sub_agent_notes': notes, **outcome}"
        new_line = "    return {'explanation': explanation_agent.run(assessment, notes) + ' ' + memory_note,\n            'sub_agent_notes': notes, 'agent_memory': memory, **outcome}"
        stage(p,once(s,old,new_line,p))
    if not staged:
        print('Persistent agent memory already installed.'); return
    backup = root/('agent_memory_backup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for p in staged:
        if p.exists():
            dst = backup/p.relative_to(root); dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(p,dst)
    changed=[]
    try:
        for p, s in staged.items():
            p.parent.mkdir(parents=True,exist_ok=True)
            tmp=p.with_name(p.name+'.memory.tmp'); tmp.write_text(s,encoding='utf-8'); os.replace(tmp,p)
            changed.append(p); print('Updated:',p.relative_to(root))
    except Exception:
        for p in reversed(changed):
            old=backup/p.relative_to(root)
            if old.exists(): shutil.copy2(old,p)
            else: p.unlink(missing_ok=True)
        raise
    print('Backup:',backup)
    print('Run: python -m unittest discover -s tests -p test_agent_memory.py')
    print('Restart FastAPI. GET /api/ai/memory; Generate analysis displays the memory agent when live data is available.')
    print('No synthetic readings, new database tables, model changes or alert changes. Trend sharing with Groq is off by default.')

if __name__=='__main__': main()
