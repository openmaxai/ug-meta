# Changelog

能力包 kb 的版本记录。版本号在 `VERSION`；每一版写一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.7.0] - 2026-12-25

Host action: 照常升级，不用改配置，库版本不变。

### Added

- `offering/1` 写出品牌主张 `brand` 和每条产品线的设计理由 `design_reasons`（#36）。`record brand company` 记品牌主张，设计理由写在 `record line` 里；资料里没写的整项不出。
- 产品线确认之后才读到的设计理由先不交出去，`gaps` 里报 `design_reasons_unconfirmed`，等客户下一次确认这条线。

### Changed

- 协议 v0.9.23 → **v0.9.29**。

## [0.6.1] - 2026-12-24

Host action: 照常升级，不用改配置，库版本不变。

### Changed

- 发出去的文件不再带内部地址，岗位打包本包时能过引擎新加的发布检查（#35）：参数 schema 的 `$id` 只写文件名，`[feedback] repo` 写本包的 GitHub 地址。
- `skill-pack.toml` 加 `[release] ship`：引擎固定会发的文件之外，再发 `README.md` 和 `params/`。
- 引擎 v0.10.0 → **v0.12.0**，kit v0.180.0 → **v0.181.0**。主机上的跑者组件仍是 0.10.0 起。

## [0.6.0] - 2026-12-24

Host action: 照常升级，不用改配置，库版本不变。设了 `ASSET_SHELF_DIR` 的主机，升级后第一次查变化会把登记文件夹里的页面正文同步到 `ASSET_SHELF_DIR/.pages/`（一次最多 200 页）。

### Added

- 页面的正文同步到本机 `ASSET_SHELF_DIR/.pages/<路径>.md`，`.pages/.index.json` 写每页的版本号和 `sha256`（#27）。
- 写单的页面步骤认 `base_revision_id`（#27）：页面还是写的人读到的那一版就更新，人先建好的页也能更新；版本变了或页面不在了报 `page_edited`。以前这个字段被悄悄忽略。
- 写单的页面步骤认 `page_id`（#27）：和 `base_revision_id` 一起写，更新登记文件夹里任何一张已经在的页，不管文件夹叫什么；只更新，不新建、不挪、不改名。页面不在了报 `gone`，不在登记的文件夹里报 `outside_root`。

### Changed

- 协议 v0.9.21 → **v0.9.23**。

### Fixed

- 被杀的那一轮留下的 `held`、`failed`，手工 `apply` 会重试；被杀的那一次调用写进回执的 `calls`（#25）。

## [0.5.0] - 2026-12-23

Host action: 照常升级，不用改配置，库版本不变。升级后让主机重新登记定时任务（多了每小时的 `facts`）。

### Added

- `export client.facts/1`（#31、#28）：把各岗位最新的一份合成一份（`producer: kb`），写到交换目录，给所有岗位读。同一个键、对象、市场留确认时间较晚的，同一时刻人优先于 Agent；每条带原来的确认人、时间、出处和市场，带市场的条目照样带出。只带合约登记过的键和字段；自己写的那份不收（`import` 回 `own_document`）。每小时交一次，`import client.facts/1` 之后立刻交一次，内容没变不重写。

### Changed

- `offering/1` 读的客户确认，除了 `import` 交来的，现在也读各岗位自己写进交换目录的 `client.facts/1`。读不了的文件（含日期不存在、非法数字这类）退回那个岗位前一份，并在 `gaps` 里说。`import` 收下后合并文件一时写不出，照样成功，`gaps` 里说，下一个小时补写。
- 协议 v0.8.57 → **v0.9.21**。

## [0.4.2] - 2026-12-22

Host action: 主机要先把跑者组件 `agent-flow` 升到 0.10.0，再升本包（`host.json` 加了 `card`，旧引擎的 `doctor` 会报提醒）。库版本不变。

### Added

- `host.json` 加能力卡的 `card.needs`、`card.not`（协议 12.25，#26）。

### Changed

- 引擎 v0.7.1 → **v0.10.0**：`pyproject.toml` 的 tag、`.gitlab-ci.yml` include 引擎模板的 `ref`、`host.json` 的 `engine` 一起改；生成的主机文件没变。
- 协议 v0.6.9 → **v0.8.57**：`pyproject.toml` 的 tag、评审门禁 include 的 `ref` 一起改。

## [0.4.1] - 2026-12-21

Host action: 照常升级，不用改配置，库版本没变（4）。

### Fixed

- 产品线能带 `proofs`（有凭据、能对外说的话），`record line` 和 `client.facts/1` 的 `line.offering` 都收，照样写进 `offering/1`。以前合约里有这一项、这里不收，要靠凭据的卖点用不了。

## [0.4.0] - 2026-12-12

Host action: `zylos upgrade cap-kb`。跑者组件 `agent-flow` 升到 0.7.1（`host.json` 的 `engine` 现在是 0.7.1）。升级后让主机重新登记定时任务（多了每小时的 `sync`）。库版本 1 → 4，升级时自动备份后迁移。要用写知识库和查变化的功能：装机时 `openmax-kb setup root` 登记客户文件夹，配好收件人 `operator`；要写才设 `KB_ALLOW_WRITES=1`，要同步到本机才设 `ASSET_SHELF_DIR`。不登记文件夹的主机和以前一样。

### Added

- 往客户知识库写的底座（#23）：`setup root <别名> <kbId> <节点号> --confirmed-by <人>` 按节点号登记人确认过的客户文件夹（根目录在第 3 层或更浅，只能有一个；`--source-only` 登记只往外挪的旧文件夹）；调 openmax 的 `kb.js` 只走一处，每次先过 kit 的 `write_guard`（`KB_KILL`、数据目录里的 `STOP`、写要 `KB_ALLOW_WRITES=1`、只放白名单里的调用和字段，没有任何删除；知识库、节点、页面、组织的号只收一个普通 id 段，读写都查，形状像路径的一律拒，一次调用都不发）；目录和文件名的规矩（`kblib/layout.py`，`_shared` 只放在 `products/_shared`）；`doctor` 加开关状态和每个登记文件夹看不看得到、在不在默认知识库。
- `apply kb.writes/1 --request R [--dry-run]`（#23）：照岗位的写单建文件夹、放文件（先用临时名传，下载核对 sha256 和大小后才改正式名；旧的挪到 `archive/<日期>/`，从不删）、整理收件箱（挪加改名，不重传）、建和更新页面（人手改过就 `held`，单里写 `on_conflict: overwrite` 才盖，回执写盖掉哪一版；只有「建页发出去了、没回音」这个 `key` 从没有过页面记录、并且文件夹和标题就是那次建页的时，才把同名页面当成自己的接着写）。`on_same_name: skip` 只挡不是本包放的同名文件（或放了之后被换过内容的）。页面正文不是 UTF-8、`refile` 的 `node_id` 不是号的单子整张不收；某一步出了没料到的错记成这一步 `failed`（`kb_error`），回执照样完整。没开 `KB_ALLOW_WRITES=1` 只出计划。`export kb.receipts/1 --request R` 交回执。
- `scan [--dry-run] [--export]` 和 `export kb.changes/1`（#23）：登记过的文件夹里新增、改过、挪了、没了的文件和页面，每份只含上一份之后的变化。设了 `ASSET_SHELF_DIR` 就把文件夹同步到本机，布局和知识库一样，本机只挪不删；我们做的图和 `sources.json` 一起到。定时任务多了每小时第 7 分的 `sync`（主机要重新登记定时任务）：先照做七天内等着的写单并交回执，失败的步骤下一小时再试、被更晚单子写过的不再盖，再查变化；同一时刻只跑一个，没事安静退出，连续一天做不成告诉 `operator`、每天最多一次。本机某个文件写不了（`local_error`）、名字超过磁盘能放的字节数（`name_too_long`）、同名的文件和文件夹（`name_collision`，留文件夹）只记进 `held`，其余照常，变化照常交出；`scan` 和它的导出一次只跑一个；看过的每 20 个落一次库，被杀掉下次接着看。一个文件夹的第一份 `kb.changes/1` 要等首次扫描完整做完才交，空的也交；超过 200 MB 的文件和连续 24 小时读不到的不挡它（列在 `too_big`、`left_out`），进度看 `doctor` 的 `first_scan.<别名>`，超过 24 小时没做完报不通过。连续 24 小时读不到的文件，定时任务做完后退出非 0、告诉 `operator`，每天最多一次，恢复后重新计；`doctor` 加 `unreadable.<别名>`（超过 200 MB 的也列在这里）。
- `sync` 和写单的几处保证：重试只跑失败的步骤，已被更晚的步骤写过的目标不盖回去；`held` 的步骤等岗位交新的一份才再做；没交出去的回执以后补交；两个岗位可以用同一个请求号（手工命令 `--producer`）；一个目录里的东西一次全没了，连续两次才报 `gone`。
- `setup root … --whole-kb`（#25）：整个知识库可以当根（协议 12.23 的 Asset Library）。同步到本机时客户的文件名、目录名照搬（大写、空格、中文都行）；只有以 `.` 开头、带反斜杠的名字、超过磁盘上限（255 字节）的，以及只差大小写或 Unicode 写法的两个名字里的另一个（固定留节点号小的那个）不搬，列在 `mirror.held`。整库当根时 refile 能动整个库里的文件。
- 收 `kb.writes/1`、交 `kb.receipts/1` 和 `kb.changes/1`（`skill-pack.toml` 登记，`host.json` 同步）：三份都按协议的 schema 和跨字段规则查；写单里不认识的键忽略；知识库没说版本号的页面当这次没读到。\n- 库版本 1 → **4**（只加表，升级前备份）。
- 依赖：本包直接 import kit 了，`pyproject.toml` 写 `agent-flow-kit`（和引擎钉的同一个 v0.180.0）；`skill-pack.toml` 加 `[skill_pack]` 表给 kit 认本包。

### Changed

- 引擎 v0.7.0 → **v0.7.1**（b93c8f73，#24）：`pyproject.toml` 的 tag 和 `.gitlab-ci.yml` include 引擎模板的 `ref` 一起改；kit 不变（v0.180.0）。`host.json` 的 `engine` → `0.7.1`（`tests/test_host_manifest.py` 要它等于装好的 `ENGINE`）。引擎公开接口、flow.db 不变；本包没有流程，不建 `engine portability` 作业。
- 协议 v0.6.2 → **v0.6.9**（09b612be）：三份 `kb.*` 合约在这一版进协议；评审门禁 include 的 `ref` 一起改。本包原来收 / 交的合约不变。\n- 协议 v0.6.1 → **v0.6.2**（773e80d6，#24）：只给 `creative.order/1`、`voice.catalog/1` 加了可选字段，本包收 / 交的合约不变。
- 接入 ug 开发规范（模板仓 v0.1.1，`docs/dev-standards.md` 第 15 节，#24）：加 `AGENTS.md`（共同段原样）、`CLAUDE.md`、`Makefile`（`make ci` 一个闸门；`make test` 照旧跑 unittest）、`tools/check.py` 和 `tools/standards/`（原样）、空的 `tools/allowlist.json`、`docs/dev-standards.md`、`docs/review-checklist.md`、MR 模板、`.gitattributes`（开发文件不进安装包）；`dev` 依赖组加 ruff、pytest、copier（钉模板仓的版本）。
- CI 的老 `release` 作业换成 `make verify-release`（进 `make ci`，同名作业，#24）：照旧在每条流水线上按本地 tag 建安装包、在干净 venv 里跑包里的 `doctor`，挡住运行时代码 import 只在 dev 组的包。
- CI：老作业 `title`、`contracts`、`tests`、`release` 换成规范作业 `lint`、`test`、`verify-standards`、`verify-protocol`、`mr-title`（每个只跑同名 make 目标），include 协议的评审门禁 `review-gate`；发版照旧由引擎模板的 `host release` 做。
- README 的版本说明和「检查」一节跟着改（`make install-tools`、`make ci`）。

## [0.3.0] - 2026-12-11

Host action: `zylos upgrade cap-kb`。主机的 `python3` 要 3.11 及以上（和以前一样；实测 3.11 到 3.15 通过，3.10 缺 `tomllib` 起不来）。跑者组件 `agent-flow` 升到 0.7.0（相对 0.6.0 带 0.6.1 的一处修复：用 pm2 跑 `agent-flow` 的主机上，包的任务不再被判成 `runner_scheduler_list_failed`；0.6.1 到 0.7.0 跑者代码没变）。库版本不变（还是 1），没有要手动跑的迁移，没有要填的新连接和收件人。

### Changed

- 协议不再提交拷贝（#22）：删掉 `protocol/`（0.5.78），改按 tag 依赖包 `ug-protocol` **v0.6.1**（a3e90661）；发版安装包里在 `scripts/ug_protocol/`。运行时依赖不带 `[check]`（PyYAML 是编译轮子，发版会拒），开发依赖组带。
- 引擎 v0.6.0 → **v0.7.0**（27b38ed4，#22）：kit 不变（v0.180.0）。`.gitlab-ci.yml` 两个 include 的 `ref`、`host.json` 的 `engine` 一起改成 0.7.0。引擎公开接口和 flow.db 都不变。安装包里现在带按 `uv.lock` 装的全部运行时（`scripts/engines/`、`scripts/kit/`、`scripts/ug_protocol/`），比 0.2.0 大。
- `source.reads/1` 的 `doc_kind` 多两类（协议 0.5.80）：`test_report`（检测报告）、`declaration`（符合性声明），以前记 `other` 的这两种现在各记各的（`SKILL.md`）。
- `doctor` 里 `protocol_copy`（核对拷贝）改成 `protocol`：确认装着协议包、本包用到的三个合约 schema 能读出来。
- CI：删掉 `protocol-drift` 和 `reach`（协议 0.6.0 去掉了 `reach_check.py`）；`contracts` 跑装好的协议包里的 `contract_check.py`；`release` 作业改成按引擎的发版工具打出真实安装包，在干净的 venv 里跑里面的 `doctor`。
- 加 `.gitleaks.toml`（扩展引擎的 `engines/release/gitleaks.toml`）。
- 删掉 `skill-pack.toml` 的 `[effects]`：协议 0.6.0 删了这项检查（P21），已经没有读它的地方。

## [0.2.0] - 2026-12-11

Host action: `zylos upgrade cap-kb`。库版本不变（还是 1），没有要手动跑的迁移，没有要填的新连接和收件人。安装包里的主机层由发版作业从引擎 v0.6.0 拷入。

### Added

- 交出 `source.reads/1`（#16，ug/base/protocol#69，catalog 岗位的 `p2_B4`）：Agent 读厂家或客户给的产品资料，`record reads <请求号> <file.json>` 记下每个值和它的文件、页码、语言、文件种类（缺一样整份拒收，同一请求号再记整份替换），`export source.reads/1 --request <请求号>` 按合约交出，一个请求一个分区 `kb.<分区键>`。没记过的请求拒绝（`reads_none`）。读数和知识库草稿存在同一张只追加的表里，旧版本的库直接能用。
- SKILL.md 写明读数怎么记：照印的抄，不翻译、不换算、不改正，读不清就整条不写。

### Changed

- 引擎 v0.5.2 → **v0.6.0**（tag `v0.6.0`，#20）：`uv.lock` 里引擎 cd5b62fc → 12091c9b，kit v0.179.1 → **v0.180.0**（ec5bf58b，kit 瘦身，删掉了没人用的模块；本包代码不 import kit，不受影响）。`.gitlab-ci.yml` include 引擎模板的 `ref` 一起改成 `v0.6.0`；`host.json` 的 `engine` → `0.6.0`（`tests/test_host_manifest.py` 要它等于装好的 `ENGINE`）。引擎公开接口和 flow.db 都不变（引擎 `docs/versioning.md`「0.5.3 → 0.6.0」）。
- 文档写明「客户的知识库」就是本 Agent 所在 OpenMax Workspace 的知识库，用 openmax 技能的 kb 命令只读；`--source` 写库名加库里的路径（`kb.page_get` 返回的 `path`；读命令拿不到 `read_url`）；它和本包的 `openmax-kb` 不是一回事（`SKILL.md`、`README.md`，#19）。只改文档，代码和行为不变。

## [0.1.4] - 2026-12-11

Host action: 没有要做的；装过的照旧 `zylos upgrade cap-kb`。安装包里的主机层由发版作业从引擎 v0.5.2 拷入（0.4.0 → 0.4.2，`ENGINE` 0.5.2），不再带 `scripts/kit/`（本包代码和主机层都不 import kit）；主机上不用 uv，也不用联网取依赖。跑者组件 `agent-flow` 照旧要装（0.5.0 起都行，本包不要求跟着升到 0.5.2）。

### Changed

- 引擎不再拷进本仓，改按包引用（引擎 v0.5.1 起可以，`docs/consuming-as-package.md`，#17）：删掉 `scripts/engines/`（主机层 0.4.0）和 `scripts/kit/`（kit 0.178.0，145 个文件）；加 `pyproject.toml`（只依赖 `agent-flow-engine`，`[tool.uv.sources]` 钉引擎仓的 tag；kit v0.179.1 是引擎的依赖，随它装上，本包代码不 import kit 所以不单写）、`uv.lock`、`.python-version`（3.12）。升级引擎改这个 tag 和 `.gitlab-ci.yml` 里 include 引擎模板的 `ref` 两处（同一个 tag），再 `uv lock`。
- 引擎 v0.5.1 → **v0.5.2**（tag `v0.5.2`，#18）：`uv.lock` 里引擎 9d25135b → cd5b62fc，kit 不变（v0.179.1，d0de24b3）。`host.json` 的 `engine` 0.5.0 → **0.5.2**（`tests/test_host_manifest.py` 要它等于装好的主机层的 `ENGINE`）。v0.5.2 改了文字的地方（开始事件上的定义、回复文件被拒时留着、调用活动上的步骤按原因拒绝，engine #81、#35、#86）本包没有流程、没有岗位动词，测试和夹具都不读这些文字。
- CI 改用引擎 v0.5.2 起提供的包 CI 模板（`include` 引擎仓 `ci/pack-locked.gitlab-ci.yml` 和 `ci/pack-host-release.gitlab-ci.yml`，`ref: v0.5.2`，#18），不再自己写：
  - `tests` 继承模板的 `.locked`：`uv sync --locked`（git 用 runner 的 CA 文件和本流水线的 `CI_JOB_TOKEN`，只在继承它的作业里；不加新密钥），激活 `.venv` 后直接 `python3 -m unittest`；不再装用不到的 PyYAML。
  - 发版作业 `host release` 用模板的：0.1.3 及以前 include 自 kit 拷贝里的 `ci/host-release.gitlab-ci.yml`（拷贝已删，#17）；现在按 `uv.lock` 里 kit 的 commit 装 `agent-flow-kit-dev`，跑装好的 kit 的 `kit/tools/host_release.py publish`，主机层从装好的引擎拷进安装包。镜像、stage（`.post`）、rules（`vX.Y.Z` tag 且有 `host.json`）、retry 和发布设置（`skill-pack.toml` 的 `[publish]`）不变。
  - 本包自己的作业（title、protocol-drift、contracts、reach、release）不变。
- `skill-pack.toml` 的 `[kit] packs = []` 留着（只给 vendor.py 用，退回拷贝时起作用）；`.gitignore` 挡掉 `.venv/`；README 的安装和检查两节随之改。

## [0.1.3] - 2026-12-10

Host action: 先在终端装引擎的跑者组件 `agent-flow` 0.5.0（`zylos add`，不加 `--json`；SKILL.md 的 `dependencies` 写了它，没装时 doctor 报 `flow_host_dependency_missing`，每天的 export 没有人跑）。装过 cap-kb 的 `zylos upgrade cap-kb`：升级钩子先把库整份备份到数据目录的 `host-backups/`，再跑 `db migrate`。没装过的 `zylos add zylos-ug/cap-kb`。没有要填的连接和收件人。在对话里装（`--json`）时 zylos 不跑钩子，按 SKILL.md 的 `next-steps` 手动跑。

### Added

- 每天 05:17（主机时区）由跑者 `agent-flow` 跑一次 `export offering/1 --json`（`host.json` 的 `tasks`，`data.produces: ["offering/1"]`，超时 5 分钟），读 `offering/1` 的岗位的 doctor 由此找到产出方（引擎 v0.5.0 定稿 §6、§9，#14）。
- `host.json` 加回 `migrations.database`（`kb.sqlite3`，`db migrate --json`）：引擎 v0.5.0 的主机层在装机和升级时先备份、再迁移本包的库，失败放回（agent-flow/engine#76）；0.1.2 按 agent-flow/engine#37 删掉过。
- `tests/test_host_manifest.py`：用本包拷贝的主机层读 `host.json`（`engine` 不比拷贝新、没有主机层不认识的字段，即引擎 `registry/host.py check --strict` 在能力包上查的那部分；它要引擎仓，CI 里跑不了），任务跑声明过的动词、只产出 `provides` 里的合约，任务的命令在空数据目录上打出 `ok: true` 的 JSON（跑者的调用约定 `agent-flow.runner-cli/1`）。

### Changed

- kit 和主机层从引擎 v0.4.0 换到 **v0.5.0**（tag `v0.5.0`，351fa349；`kit/tools/vendor.py --skill-pack . --kit --host`，#14）：`scripts/kit/` 0.177.0 → 0.178.0，`scripts/engines/host/` 0.3.0 → 0.4.0（`ENGINE` 0.5.0）。kit 0.178.0 删掉的业务模块（`facts`、`market`、`queue`、`twin` 等）本包代码没有 import。
- `skill-pack.toml` 加 `[kit] packs = []`，kit 只拷 base 和 testkit（#15）：`scripts/` 里少 51 个 kit 文件（剩 145 个）。本包代码不 import kit，行为不变。
- SKILL.md 写明装好的主机上命令是 `openmax-kb`（自己设数据目录和 hub），仓库检出里才用 `python3 scripts/kb.py`。
- `.gitignore` 挡掉发版时才生成的 `bin/`、`hooks/`、`scripts/host.py`。
- `host.json` 加 `engine: "0.5.0"`（引擎 v0.5.0 起每个包必填，不写新主机层拒收）；SKILL.md 的 front matter 加 `dependencies: [agent-flow]`。
- 协议拷贝 v0.5.47 → v0.5.62（#13），再到 **v0.5.72**（#14）、**v0.5.78**（#15）。README 的契约表随之重新生成：`offering/1` 的收入方 asset 不再是 planned（0.5.63），`client.facts/1` 多了写方 inbound（planned），seo 不再是 planned。

## [0.1.2] - 2026-12-09

Host action: 从 GitHub 装：`zylos add zylos-ug/cap-kb`，以后 `zylos upgrade cap-kb`。库不再要升级后手动跑 `db migrate`：每个动词打开库时先迁移（迁移前整库备份到数据目录的 `backups/`，失败时库保持原样）。

### Added

- 发版：`vX.Y.Z` 标签的流水线在全部检查通过后，把这一版发到 GitHub 的 `zylos-ug/cap-kb`（引擎 kit 的 `ci/host-release.gitlab-ci.yml`，ug/base/protocol#91）；`skill-pack.toml` 加 `[publish]`。
- 带上引擎的 kit（`scripts/kit/`）和主机层（`scripts/engines/host/`），从引擎 v0.4.0 拷贝；装机用的命令、钩子和 SKILL.md 头由发版时从 `host.json` 生成，不进仓库。

### Changed

- `host.json` 去掉 `migrations.database`：主机层还不做包的库迁移，写了会拒装（agent-flow/engine#37）。
- `tests/test_layering.py` 不查拷贝进来的 kit 和主机层（它们是引擎的代码），本包自己的代码照查。
- 协议拷贝 v0.5.43 → v0.5.47（能力档）；README 的合约表照新拷贝重生成（`sdr` 改名 `outbound`）。

## [0.1.1] - 2026-12-09

Host action: none

### Added

- `skill-pack.toml` 的 `[effects]`（协议 12.19，#10）：`export offering/1`、`record` 标 `read`，Agent 可以在流程外直接调；`import client.facts/1` 标 `write`，流程外要一张卡、人批了才做，做完用 `export offering/1` 读回。

### Changed

- 协议拷贝升到 v0.5.43。

## [0.1.0] - 2026-12-09

Host action: 首次安装：Python 3.11 以上，不用装依赖；把 `KB_DATA_DIR`（本包的库）和 `UG_HUB_DIR`（hub 根，合约文件在它下面的 `exchange/`）设进环境。以后每次升级后跑 `python3 scripts/kb.py db migrate --json`。

第一个带版本号、可安装的版本（#9）。

### Added

- `export offering/1`（交出前按合约和跨字段规则检查）；`import client.facts/1`（只读卖什么的几个 key）。
- `record line` / `record exclusion`：Agent 从客户知识库读到的草稿，带出处。
- `doctor --json`：在空的数据目录上返回 `ok: true`。
- 自有库（`kb.sqlite3`，库版本 1）和 `db migrate`：只加不删；结构升级前整库备份到数据目录的 `backups/`；重跑无副作用；比代码新的库拒绝（`schema_too_new`）。
- 根目录 `host.json`（`agent-flow.host/1`，安装名 `cap-kb`，命令 `openmax-kb`）。
- 协议拷贝 v0.5.40。
