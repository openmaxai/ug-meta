// The agent-flow runner's one pm2 app. zylos starts it with `pm2 start <this file>`, so the app
// name is the one written here and must stay `zylos-agent-flow`: the same as SKILL.md's lifecycle.service.name, which
// zylos stops and deletes at uninstall. treekill is off: a run the runner started holds its trigger's lock and is its own
// session, so a `pm2 restart` does not kill it and the new runner adopts it.
const path = require('path');
const os = require('os');

const data = path.join(process.env.ZYLOS_DIR || path.join(os.homedir(), 'zylos'), 'components', 'agent-flow');

module.exports = {
  apps: [{
    name: 'zylos-agent-flow',
    script: 'runner.py',
    args: 'serve',
    interpreter: 'python3',
    cwd: __dirname,
    autorestart: true,
    treekill: false,
    kill_timeout: 10000,
    restart_delay: 5000,
    error_file: path.join(data, 'logs', 'error.log'),
    out_file: path.join(data, 'logs', 'out.log'),
    log_date_format: 'YYYY-MM-DD HH:mm:ss'
  }]
};
