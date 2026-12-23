// made by engines/host from host.json (python3 scripts/host.py generate): do not edit
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const r = spawnSync('python3', [path.join(__dirname, '..', 'scripts', 'host.py'), 'pre-uninstall'], { stdio: 'inherit' });
process.exit(r.status === null ? 1 : r.status);
