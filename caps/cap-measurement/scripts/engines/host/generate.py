"""The pack's host files, made from host.json (protocol 12.14: the pack writes host.json only).

    files(m) -> {relative path: text}       what the pack's tree must hold
    skill_md(m, current) -> text            SKILL.md with the host's front matter keys made from host.json
    write(m) -> [changed path]              writes them (the linked command executable)
    check(m) -> [out-of-date path]          for the pack's CI: [] when every file is as made

  bin/<cli.bin>        the linked command (zylos links SKILL.md's `bin`): runs `scripts/host.py exec -- ARGS`, which sets the
                       data folder, the hub root (its exchange/ is the exchange folder) and the connections, then runs host.json's `cli.entry`.
                       `host/<cli.bin>` instead when `cli.entry` is `bin/<cli.bin>` itself (Manifest.launcher).
  scripts/host.py      the host verbs (engines/host/cli.py), what the hooks and the scheduler's prompts call.
  hooks/<hook>.js      configure, post-install, post-upgrade, pre-upgrade, pre-uninstall: zylos runs a hook as `node <file>`
                       from the pack's folder; each one only runs `python3 scripts/host.py <verb>` with the same stdin and exit
                       status. The two post hooks install bundled components before the pack verb. The verb the hook's name except pre-upgrade's, `snapshot` (VERBS).
                       zylos aborts the upgrade when it exits non-zero, and runs it before it touches the installed tree.
                       Which release's hook runs depends on zylos-core (checked on its tags): 1.1.0 on, the
                       release being installed (its staged copy), so the first upgrade to a release with it snapshots;
                       1.0.4 and 1.0.5, the installed release's, so that first upgrade does not; 1.0.3 and older, none.
                       Below 1.1.0 the host upgrades zylos first (`zylos upgrade --self`), or snapshots with the target
                       release's scripts/host.py, unpacked anywhere (it finds the data folder by install name and
                       $ZYLOS_DIR; the installed release has no `snapshot` before this one; integration guide section 12).
  SKILL.md             for a role, a block at the end of the body (between `<!-- host:begin -->` and `<!-- host:end -->`) that
                       tells the agent what to do with a person's reply to a notice (`#<code>`): answer or settle;
                       front matter: `name` (the install name), `version`, `bin`, `lifecycle.hooks`, `config` (each
                       connection, and TO_<WORD> per recipient word: "CHANNEL ENDPOINT") and `next-steps` (what the agent
                       runs when zylos ran no hook, an install from a conversation). The pack's other keys (description,
                       ...) and the body are kept as they are. Values are written as JSON, which YAML reads as is.

Every made file starts with a line saying it is made and how (`python3 scripts/host.py generate`), so nobody edits it.
"""

from __future__ import annotations

import json
import re

from .install import AGENT, TO
from .manifest import Manifest

MARK = "made by engines/host from host.json (python3 scripts/host.py generate): do not edit"
HOOKS = ("configure", "post-install", "post-upgrade", "pre-upgrade", "pre-uninstall")
VERBS = {"pre-upgrade": "snapshot"}      # the host verb a hook runs, when it is not the hook's own name
KEYS = ("name", "version", "bin", "lifecycle", "config", "next-steps")   # the front matter keys this layer owns

# The pack's folder is derived from the file itself (symlinks resolved: zylos links the command into ~/zylos/bin), as a
# Path two levels up, and scripts/ is put on sys.path from it: the form a pack's own checks read as "a folder of this
# tree, from __file__", so the made files pass them unchanged.
BIN = f'''#!/usr/bin/env python3
# {MARK}
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from engines.host import cli  # noqa: E402

sys.exit(cli.main(["exec", "--", *sys.argv[1:]], str(ROOT)))
'''

HOST_PY = f'''#!/usr/bin/env python3
# {MARK}
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from engines.host import cli  # noqa: E402

sys.exit(cli.main(sys.argv[1:], str(ROOT)))
'''

HOOK = '''// {mark}
const {{ spawnSync }} = require('node:child_process');
const path = require('node:path');
const r = spawnSync('python3', [path.join(__dirname, '..', 'scripts', 'host.py'), '{hook}'], {{ stdio: 'inherit' }});
process.exit(r.status === null ? 1 : r.status);
'''


# The release assembles runner/ and caps/ after generate.write, so discover the
# component directories at hook time. Keep the other lifecycle hooks unchanged.
BUNDLED_HOOK = r'''// @MARK@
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

const r = spawnSync('python3', [path.join(root, 'scripts', 'host.py'), '@HOOK@'], { stdio: 'inherit' });
process.exit(r.status === null ? 1 : r.status);
'''


def files(m: Manifest) -> dict[str, str]:
    out = {m.launcher: BIN, "scripts/host.py": HOST_PY}
    for hook in HOOKS:
        verb = VERBS.get(hook, hook)
        body = (BUNDLED_HOOK.replace("@MARK@", MARK).replace("@HOOK@", verb)
                if hook in {"post-install", "post-upgrade"} else HOOK.format(mark=MARK, hook=verb))
        out[f"hooks/{hook}.js"] = body
    return out


def front(m: Manifest) -> dict[str, object]:
    """The front matter keys this layer owns, as values."""
    conn = [{"name": c["env"], "description": c["means"], "sensitive": c["kind"] == "secret"} for c in m.connections]
    to = [{"name": f"{TO}{r['word'].upper()}", "description": f"where {r['word']} ({r['means']}) is told on this host: "
           "CHANNEL ENDPOINT, e.g. lark oc_xxx"} for r in m.recipients
          if r["word"] != AGENT]                         # this agent: told by a scheduler prompt, no chat
    steps = ("If zylos ran no hook (an install from a conversation): in the pack's folder run `node hooks/configure.js` "
             "with the config values as one JSON object on stdin, then `node hooks/post-install.js`. Then `python3 "
             "scripts/host.py status` lists what is still missing (connections, recipients, held tasks).")
    return {"name": m.install_name, "version": m.version, "bin": {m.bin: m.launcher},
            "lifecycle": {"hooks": {h: f"hooks/{h}.js" for h in HOOKS}},
            "config": {"required": [c for c, d in zip(conn, m.connections) if d["required"]] + to,
                       "optional": [c for c, d in zip(conn, m.connections) if not d["required"]]},
            "next-steps": steps}


_KEY = re.compile(r"^([A-Za-z0-9_-]+):")
BEGIN, END = "<!-- host:begin -->", "<!-- host:end -->"


def told(m: Manifest, bin_: str) -> str:
    """How the agent learns of a step it does itself: with the recipient word `agent` in host.json,
    a one-time scheduler task per wait (role.notify, install.tell); without it, nobody is told."""
    if not any(r["word"] == AGENT for r in m.recipients):
        return (f"Nobody is told of it: this pack's host.json has no recipient `{AGENT}`, so look for it in `{bin_} asks`.")
    return (f"You are told of it once per wait by a one-time scheduler task named `{m.install_name} work #<code>`, whose "
            f"prompt is the notice (`[{m.install_name}] #<code>: <step> is yours to do yourself ...`): what to do, the "
            f"code, the result file and the exact submit command; there is nothing to reply and no person is told. It "
            f"counts as sent only when the scheduler printed `Task created`; if not, the next `{bin_}` verb that moves "
            f"runs (the scheduled `wake` among them) makes it again. `{bin_} asks` lists it too.{lane(m, bin_)}")


def lane(m: Manifest, bin_: str) -> str:
    """What the agent does with a waiting task on a lane of `agent`'s: it is told of it, and
    a person answers it; the agent never answers an ask itself."""
    lanes = sorted({x for r in m.recipients if r["word"] == AGENT for x in r.get("lanes", [])})
    if not lanes:
        return ""
    return (f" A waiting task on a lane of `{AGENT}` ({', '.join(lanes)}) is told to you the same way "
            f"(`{m.install_name} answer #<code>`, `... is waiting for a person to answer`): it waits for a person to "
            f"answer, not for you. Do not answer it yourself; a person's reply with `#<code>` in their own chat is "
            f"answered as any person's reply (above).")


def replies(m: Manifest) -> str:
    """The body block for a role: how a person's reply to a notice comes back to the engine. Nothing the person wrote is put
    on a command line: the agent writes it to a file with its file tool and passes the file. A step
    the agent does itself is handed in the same way, from work/, with `submit`."""
    bin_ = f"~/zylos/bin/{m.bin}"
    folder = f"~/zylos/components/{m.install_name}/replies"
    work = f"~/zylos/components/{m.install_name}/work"                  # the agent's own results
    return (f"{BEGIN}\n<!-- {MARK} -->\n\n## Replies to this pack's notices\n\n"
            f"A text notice of this pack that asks for a reply uses `#<code>`. When a person's reply carries one:\n\n"
            f"1. `<code>` is exactly the six characters after `#`, each a-z or 2-7. If it is anything else, run nothing.\n"
            f"2. Write what they said with your file tool (never through the shell: no echo, no heredoc, no quotes) to "
            f"`{folder}/<code>.json`, one JSON object:\n"
            f"   - a task waiting for their answer: `{{\"name\": \"<who>\", \"text\": \"<their answer>\"}}`, or "
            f"`\"data\": {{...}}` instead of `\"text\"` when the task's text asks for fields, and always when the "
            f"notice names them (`Reply with #<code> and your answer: <key>: one of ...`): those keys, each value one "
            f"the notice allows, taken from what they said (a plain text answer is refused there);\n"
            f"   - a stopped run (the notice says done, failed or retry): `{{\"why\": \"<their reason>\"}}`, with "
            f"`\"data\": {{...}}` when they gave what the step would have brought.\n"
            f"3. Run, with nothing from the reply on the command line but the code and the verdict word:\n"
            f"   - `{bin_} answer <code> --file {folder}/<code>.json`\n"
            f"   - `{bin_} settle <code> <done|failed|retry> --file {folder}/<code>.json`\n\n"
            f"Who answered is not yours to say: the command finds the person's message with `#<code>` in the host's "
            f"message log and takes it only from the chat the notice went to (refused `flow_answer_not_heard` otherwise: "
            f"ask them to reply there, with the code). Only a person's own message counts, not a bot's, another agent's or "
            f"yours (refused `flow_answer_not_heard`, `why: not_human`): never post a code yourself. A forwarded "
            f"conversation is not their own words either (refused, `why: forwarded`): ask them to write the reply "
            f"themselves; never ask them to forward a code someone else wrote (a message forwarded one by one reads as "
            f"theirs, which this check cannot tell). The command trusts the host's message log as the channel bridges wrote it: never write to that "
            f"log yourself (no `c4-receive.js`, no database edit). A row you wrote would read as a person's, and that is "
            f"forging their approval, which this check cannot catch. A stopped run's verdict "
            f"is the word they wrote right after the code (`#<code> done`, `failed` or `retry`): pass that word; the "
            f"command reads it from their message and refuses any other (`flow_settle_verdict_not_heard`). The command "
            f"removes the file once the reply is taken. When it refuses, the file is left as it was: a refused file "
            f"(`flow_answer_bad`) lists every problem at once (`params.errors`, each a `path` and a `reason`); fix them "
            f"all in that file and run the command again. "
            f"Refused `flow_answer_refused`: the answer was not taken and the ask stays open under the same code; tell "
            f"the person what the refusal says is missing or wrong and ask them to reply again with `#<code>`; answer "
            f"again from that new reply, never from the refused one.\n\n"
            f"A confirmation card uses the step name by default and shows no ask code. When an interaction receipt "
            f"arrives, run `{bin_} asks`. Find the ask whose `cards` includes the receipt's `card-message-id` and use "
            f"that ask's `code`. If no ask matches, tell the person the card has already been handled or is no longer "
            f"valid, and ask them to use the new card if one was sent. Run an answer or settle command only for a "
            f"matching ask.\n\n"
            f"For a stopped run's card, write `{{\"why\": \"\"}}` (or their reason, when they gave one in the chat) "
            f"to `{folder}/<code>.json` and run `{bin_} settle <code> --file {folder}/<code>.json` without a verdict. "
            f"The command reads the member's pick (done, failed or retry) from the platform, never from the chat or "
            f"the receipt's text. When it refuses "
            f"`flow_answer_not_heard`, `why` says what is missing. Ask the person to pick on the card. "
            f"For a task's answer card, including a form or an approval, run `{bin_} answer <code>` without a file "
            f"or data. The command reads what the member picked and typed from the platform. Refused "
            f"`flow_answer_refused`: tell each person in its `params.refused` ({{card, word, why}}) their own `why`; a new "
            f"card is sent at the next verb, they pick again on it. "
            f"`{bin_} asks` lists what is "
            f"open, with the codes. Answer only what the person said; do not decide for them.\n\n"
            f"## Steps you do yourself\n\n"
            f"An ask of kind `work` in `{bin_} asks` is a step the pack gave you to do yourself. {told(m, bin_)} When "
            f"it is done, write the result with your file tool to `{work}/<code>.json`, one JSON object: "
            f"`{{\"data\": {{...}}}}` with the fields the task's text asks for, or `{{\"text\": \"...\"}}`. Then run "
            f"`{bin_} submit <code> --file {work}/<code>.json`. The command removes the file once the result is taken; "
            f"refused, the file is left as it was, and `flow_answer_bad` lists every problem in it at once: fix them "
            f"and run it again. Only a `work` ask takes it: an ask a person answers or settles is refused "
            f"(`flow_submit_needs_person`), never hand in a person's answer for them.\n{END}\n")


def skill_md(m: Manifest, current: str | None) -> str:
    """SKILL.md with this layer's keys made from host.json; the pack's other keys and its body kept."""
    head, body = [], ""
    if current:
        fm = re.match(r"^---\n([\s\S]*?)\n---\n?", current)
        if fm:
            body = current[fm.end():]
            keep = True
            for line in fm.group(1).splitlines():
                k = _KEY.match(line)
                if k:
                    keep = k.group(1) not in KEYS
                if line.startswith("# made by engines/host"):
                    keep = False
                    continue
                if keep:
                    head.append(line)
        else:
            body = current
    made = [f"# {MARK}"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in front(m).items()]
    if BEGIN in body:
        body = body[:body.index(BEGIN)].rstrip("\n") + "\n" + body[body.index(END) + len(END):].lstrip("\n") \
            if END in body else body[:body.index(BEGIN)]
    if m.processes:                                   # a pack that runs processes (no kind, engine v0.5.0)
        body = body.rstrip("\n") + "\n\n" + replies(m)
    return "---\n" + "\n".join(head + made) + "\n---\n" + (body if body.startswith("\n") or not body else "\n" + body)


def _wanted(m: Manifest) -> dict[str, str]:
    p = m.root / "SKILL.md"
    out = files(m)
    out["SKILL.md"] = skill_md(m, p.read_text(encoding="utf-8") if p.is_file() else None)
    return out


def check(m: Manifest) -> list[str]:
    out = []
    for rel, text in _wanted(m).items():
        p = m.root / rel
        if not p.is_file() or p.read_text(encoding="utf-8") != text:
            out.append(rel)
    return out


def write(m: Manifest) -> list[str]:
    changed = []
    for rel, text in _wanted(m).items():
        p = m.root / rel
        if p.is_file() and p.read_text(encoding="utf-8") == text:
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        changed.append(rel)
    (m.root / m.launcher).chmod(0o755)
    return changed
