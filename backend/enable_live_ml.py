"""TerraWatch V2/V3: enable experimental Random Forest on live Arduino frames.
Run from the backend directory, with the server stopped. Backups are saved.
No dependencies are installed, no model is retrained, no database is changed.
"""
from pathlib import Path
import re
import shutil
from datetime import datetime


def main():
    root = Path.cwd()
    if not (root / 'risk/model.py').is_file() and (root / 'backend/risk/model.py').is_file():
        root = root / 'backend'
    model = root / 'risk/model.py'
    config = root / 'config/settings.py'
    artifact = root / 'risk/trained_model_DEMO.joblib'
    if not all(p.is_file() for p in (model, config, artifact, root / 'main.py')):
        raise SystemExit('Run this from the V2/V3 backend folder (or its parent). No files changed.')
    changes = {}
    def edit(p, replacements, required=False):
        if not p.exists():
            if required: raise SystemExit(f'Missing {p}; no files changed.')
            return
        original = p.read_text(encoding='utf-8-sig')
        new = original
        for old, replacement in replacements:
            if replacement in new: continue
            if old in new: new = new.replace(old, replacement)
            elif required:
                raise SystemExit(f'Unexpected content in {p}; no files changed. Review your customized code manually.')
        if new != original: changes[p] = new
    edit(model, [
        ('"""Demo classifier must never be used for physical hardware."""', '"""Experimental classifier: live inference is allowed; training data is synthetic."""'),
        ("if settings.source == 'hardware' or not settings.ENABLE_DEMO_MODEL:", 'if not settings.ENABLE_DEMO_MODEL:'),
        ("            logging.warning('Demo model unavailable: %s',exc)", "            if settings.source == 'hardware':\n                raise RuntimeError('Live Arduino ML could not load the existing classifier; check the artifact and installed scikit-learn version.') from exc\n            logging.warning('Demo model unavailable: %s',exc)"),
    ], required=True)
    edit(config, [
        ('SIMULATE_HARDWARE: bool = True', 'SIMULATE_HARDWARE: bool = False'),
        ("return 'replay' if self.REPLAY_FILE else ('simulation' if self.SIMULATE_HARDWARE else 'hardware')", "return 'hardware' if not self.SIMULATE_HARDWARE else ('replay' if self.REPLAY_FILE else 'simulation')"),
    ], required=True)
    edit(root / 'risk/fusion.py', [
        ('# Model score drives demo alarm; rules are independently visible, not blended with probabilities.', '# Experimental model score drives the prototype indicator; rules remain independently visible.'),
    ])
    # Preserve all existing settings including COM port, credentials, and DB URL.
    env = root / '.env'
    env_text = env.read_text(encoding='utf-8-sig') if env.exists() else (root / '.env.example').read_text(encoding='utf-8-sig')
    new = env_text
    for key, value in {'SIMULATE_HARDWARE':'False','REPLAY_FILE':'','ENABLE_DEMO_MODEL':'True'}.items():
        pattern = rf'(?m)^\s*(?:export[ \t]+)?{key}[ \t]*=[^\r\n]*$'
        # Use horizontal whitespace only so adjacent blank lines are not consumed.
        pattern = pattern.replace(r'\s*', '[ \\t]*', 1)
        if re.search(pattern, new): new = re.sub(pattern, key+'='+value, new)
        else: new = new.rstrip('\n')+'\n'+key+'='+value+'\n'
    if not env.exists() or new != env_text: changes[env] = new
    edit(root / '.env.example', [('SIMULATE_HARDWARE=True','SIMULATE_HARDWARE=False')])
    # Update dashboard notices, including a separately extracted frontend, without replacing it.
    dirs = [root / 'dashboard']
    frontend = root.parent / 'frontend'
    if frontend.is_dir(): dirs += [p.parent for p in frontend.rglob('index.html') if p.parent.name == 'dashboard']
    for d in dict.fromkeys(dirs):
        edit(d / 'index.html', [('Hardware mode uses illustrative rules unless the backend is separately revised and validated.', 'Hardware mode processes live Arduino inputs with the experimental classifier when enabled. Field accuracy is unknown.')])
        edit(d / 'app.js', [('Physical sensor stream with unvalidated indicators. Not a public warning system.', 'Live Arduino sensor stream, not a capture replay. The experimental model is trained on synthetic data informed by hardware readings; its field accuracy is unknown.')])
    edit(root.parent / 'README.md', [
        ('illustrative rules alone drive the hardware fallback.', 'the same experimental classifier can score live Arduino readings when enabled.'),
        ('The demo model is never loaded in hardware mode.', 'Set ENABLE_DEMO_MODEL=True to enable the experimental classifier on live hardware. No replay is used when SIMULATE_HARDWARE=False.'),
        ('Only after a separate real-data validation protocol should the team consider changing the hardware-mode model restriction.', 'Live hardware inference is for experimental evaluation only; a separate real-data validation protocol is required before any operational use.'),
    ])
    edit(root / 'training/DATA_README.md', [('Replay/simulation can load the demo model; real hardware cannot. A missing or incompatible artifact results in explicitly labelled illustrative rules only.', 'Replay, simulation and experimental live hardware can load the model. In live hardware mode with ML enabled, an incompatible artifact stops startup instead of silently falling back.')])
    edit(root / 'training/train_model.py', [('Synthetic artifact is isolated from hardware.', 'Synthetic artifact is labelled and may be used for experimental live inference.')])
    edit(root / 'training/make_train_test_data.py', [('Files are named DEMO_*.csv so the server never loads a model\n!! trained from them.', 'Files are named DEMO_*.csv to preserve synthetic training provenance.')])
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    for path, content in changes.items():
        if path.exists(): shutil.copy2(path, path.with_name(path.name+'.before_live_ml_'+stamp+'.bak'))
        path.write_text(content, encoding='utf-8')
        print('Updated:', path.relative_to(root.parent))
    print('Live ML enabled. Existing model, database, custom dashboard mount and serial port preserved.')
    print('Set SERIAL_PORT in backend/.env to the actual Arduino COM port. Close Serial Monitor before starting FastAPI.')
    print('The model is experimental; hardware accuracy is not validated. Keep this local and do not use for public safety decisions.')
    print('Backups may include your .env secrets: keep them private and do not commit them.')

if __name__ == '__main__':
    main()
