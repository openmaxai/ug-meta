// made by engines/host from host.json (python3 scripts/host.py generate): do not edit
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');

function versionOf(source) {
  // The release writes a top-level version into every bundled SKILL.md.
  const skill = fs.readFileSync(path.join(source, 'SKILL.md'), 'utf8');
  const front = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(skill);
  const version = front && /^version:[ \t]*["']?(v?\d+\.\d+\.\d+(?:[-+][\w.+-]+)?)["']?[ \t]*(?:#.*)?$/m.exec(front[1]);
  if (!version) throw new Error('缺少可识别的 SKILL.md version');
  return version[1].replace(/^v/, '');
}

function checked(result, detail) {
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(detail || result.stderr?.trim() || result.stdout?.trim() ||
      (result.signal ? `signal ${result.signal}` : `exit ${result.status}`));
  }
}

function install(name, source) {
  const version = versionOf(source);
  const info = spawnSync('zylos', ['info', name, '--json'], { encoding: 'utf8' });
  if (info.status === 1 && info.stderr.trim() === `Error: Component "${name}" is not installed.`) {
    checked(spawnSync('zylos', ['add', source, '--yes'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }));
    console.log(`${name} ${version}：已安装`);
    return;
  }
  checked(info);
  const installed = JSON.parse(info.stdout);
  if (installed.name !== name || typeof installed.version !== 'string' || !installed.version.trim()) {
    throw new Error('zylos info 未返回组件版本');
  }
  const current = installed.version.trim();
  if (current.replace(/^v/, '') === version) {
    console.log(`${name}：已是 ${current}，跳过`);
    return;
  }

  const upgrade = spawnSync('zylos', ['upgrade', source, '--yes', '--skip-eval', '--json'], { encoding: 'utf8' });
  let receipt;
  try {
    receipt = JSON.parse(upgrade.stdout);
  } catch (error) {
    checked(upgrade);
    throw new Error('zylos upgrade 未返回有效 JSON');
  }
  if (upgrade.status === 1 && receipt?.error === 'downgrade_refused') {
    console.log(`${name}：主机上是更高版本 ${current}，跳过`);
    return;
  }
  checked(upgrade, receipt?.message || receipt?.error);
  if (receipt?.success !== true || receipt.pending || receipt.cancelled) {
    throw new Error(receipt?.message || receipt?.error || 'zylos upgrade 未完成');
  }
  console.log(receipt.hasUpdate === false ? `${name}：已是 ${receipt.current || version}，跳过` : `${name} ${version}：已升级`);
}

let component = 'agent-flow';
function directory(folder) {
  try {
    return fs.lstatSync(folder).isDirectory();
  } catch (error) {
    if (error.code === 'ENOENT') return false;
    throw error;
  }
}
try {
  const runner = path.join(root, 'runner');
  const hasRunner = directory(runner);
  const caps = path.join(root, 'caps');
  const names = directory(caps) ? fs.readdirSync(caps, { withFileTypes: true })
    .filter(entry => entry.isDirectory()).map(entry => entry.name).sort() : [];
  if (hasRunner || names.length) {
    const core = spawnSync('zylos', ['--version'], { encoding: 'utf8' });
    checked(core);
    const version = /^v?(\d+)\.(\d+)\.(\d+)(-[\w.-]+)?(?:\+[\w.-]+)?$/.exec(core.stdout.trim());
    if (!version) throw new Error('无法识别 zylos-core 版本');
    if (Number(version[1]) === 0 || (version[1] === '1' && version[2] === '0' && version[3] === '0' && version[4])) {
      console.error('安装未生效：zylos-core 需 ≥1.0.0，先跑 zylos upgrade --self');
      process.exit(1);
    }
  }
  if (hasRunner) install(component, runner);
  for (const name of names) {
    component = name;
    install(name, path.join(caps, name));
  }
} catch (error) {
  const detail = error.message.replace(/\s+/g, ' ').trim();
  console.error(`安装未生效：${component}，${detail}；修好后在 ${root} 跑 node hooks/post-install.js`);
  process.exit(1);
}

const r = spawnSync('python3', [path.join(root, 'scripts', 'host.py'), 'post-upgrade'], { stdio: 'inherit' });
process.exit(r.status === null ? 1 : r.status);
