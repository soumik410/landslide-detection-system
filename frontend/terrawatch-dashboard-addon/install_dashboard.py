"""Install the dashboard mount into a working V2 backend without replacing its code."""
from pathlib import Path
import ast
import shutil

base = Path(__file__).resolve().parent
main = base / 'main.py'
marker = '# TerraWatch dashboard: same-origin static assets; existing API routes are unchanged.'
block = '''\n\n# TerraWatch dashboard: same-origin static assets; existing API routes are unchanged.
from pathlib import Path
from fastapi.staticfiles import StaticFiles
app.mount('/dashboard', StaticFiles(directory=Path(__file__).resolve().parent / 'dashboard', html=True), name='dashboard')
'''
if not main.is_file() or not all((base / 'dashboard' / f).is_file() for f in ('index.html', 'style.css', 'app.js')):
    raise SystemExit('Extract the dashboard add-on directly into your existing backend folder, alongside main.py.')
source = main.read_text(encoding='utf-8-sig')
if marker in source:
    print('Dashboard already installed. Start the backend and open http://127.0.0.1:8000/dashboard/')
else:
    if '/dashboard' in source:
        raise SystemExit('A dashboard route may already exist. Review main.py before installing another mount.')
    ast.parse(source + block)
    backup = base / 'main.py.before-dashboard'
    if not backup.exists():
        shutil.copy2(main, backup)
    main.write_text(source + block, encoding='utf-8')
    print('Dashboard installed. Original main.py backed up to main.py.before-dashboard.')
    print('Restart the backend and open http://127.0.0.1:8000/dashboard/')
