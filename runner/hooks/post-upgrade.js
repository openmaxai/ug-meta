// The agent-flow runner's post-upgrade hook: registers the zylos scheduler script task
// agent-flow.watch (every 5 minutes, `python3 runner.py watch`; idempotent).
// Also at upgrade, so a host that installed agent-flow before this hook existed gets the task too.
// The work is `python3 runner.py watch --register` beside this folder (engines/runner/core.py watch_task), which calls the
// scheduler's own cli.js. A failure is printed and exits 1; zylos reports a hook's failure and goes on.
const { spawnSync } = require('child_process');
const path = require('path');

const r = spawnSync('python3', [path.join(__dirname, '..', 'runner.py'), 'watch', '--register'], { stdio: 'inherit' });
if (r.error) console.error(`agent-flow post-upgrade: python3 could not be run (${r.error.message})`);
process.exitCode = r.status === 0 ? 0 : 1;
