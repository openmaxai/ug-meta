// The agent-flow runner's pre-uninstall hook: removes the zylos scheduler script task
// agent-flow.watch (before zylos removes the component).
// The work is `python3 runner.py watch --unregister` beside this folder (engines/runner/core.py watch_task), which calls the
// scheduler's own cli.js. A failure is printed and exits 1; zylos reports a hook's failure and goes on.
const { spawnSync } = require('child_process');
const path = require('path');

const r = spawnSync('python3', [path.join(__dirname, '..', 'runner.py'), 'watch', '--unregister'], { stdio: 'inherit' });
if (r.error) console.error(`agent-flow pre-uninstall: python3 could not be run (${r.error.message})`);
process.exitCode = r.status === 0 ? 0 : 1;
