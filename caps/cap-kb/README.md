# 客户知识库（能力包 `kb`）

系统 2 的**能力包**（协议第 12 节：按请求交出一件产物、只做手艺判断、给两个以上岗位用）。
要 Agent 判断的手艺在 `SKILL.md`。
旧仓 `ug/shared/asset-skill-pack`（项目 289，参考快照 main@`3c0559c2`）今天仍在客户主机上服务，只作参考，不往旧仓推任何东西。

只做有岗位流程步骤调用的东西（范围：本仓议题 #5）。

## 收/交清单

能力包对外只有两个口：**合约文件**和 **CLI 动词**。动词名就是合约名；输出文件首行 `# <合约名>/<版本>`，内容过协议仓库里的 schema。

<!-- 生成，勿改：python3 tests/test_readme_table.py --write -->
| 合约 | 方向 | 状态 | 对面 | 动词 |
| --- | --- | --- | --- | --- |
| `client.facts/1` | 交出 | draft | `amazon-consult`（planned）、`amazon-execute`、`asset`（planned）、`competitive-analyst`（planned）、`kb`、`measurement`（planned）、`seo`（planned）、`shopify`（planned）、`video-creative` | `export client.facts/1` |
| `kb.changes/1` | 交出 | draft | `meta`（planned）、`seo`、`video-creative` | `export kb.changes/1` |
| `kb.receipts/1` | 交出 | draft | `adcopy`（planned）、`image-creative`（planned）、`meta`（planned）、`video-creative` | `export kb.receipts/1` |
| `offering/1` | 交出 | agreed | `asset`、`catalog`、`competitive-analyst`、`competitor-research`（planned）、`creative-strategist`、`geo`、`outbound`（planned）、`seo`、`shopify`（planned）、`website` | `export offering/1` |
| `source.reads/1` | 交出 | draft | `catalog`、`geo`（planned）、`seo`（planned） | `export source.reads/1` |
| `client.facts/1` | 收入 | draft | `amazon-consult`（planned）、`amazon-execute`（planned）、`catalog`、`competitive-analyst`（planned）、`creative-strategist`（planned）、`douyin-video`（planned）、`geo`、`google`（planned）、`image-creative`（planned）、`inbound`（planned）、`kb`、`meta`（planned）、`metaleads`（planned）、`outbound`（planned）、`partnerships`（planned）、`product-selection`（planned）、`qianchuan`（planned）、`rednote`（planned）、`seo`、`shorts-video`（planned）、`support`（planned）、`tencent-video`（planned）、`tencent`（planned）、`tiktok-video`（planned）、`tiktok`（planned）、`userinsight`（planned）、`video-creative`、`website`（planned） | `import client.facts/1` |
| `kb.writes/1` | 收入 | draft | `adcopy`（planned）、`image-creative`（planned）、`meta`（planned）、`metaleads`（planned）、`product-selection`（planned）、`seo`、`video-creative` | `apply kb.writes/1` |
<!-- 生成部分结束 -->

## 命令

```sh
# 装好的主机上：数据目录和 hub 由安装给定，设了环境变量也会被覆盖
openmax-kb doctor
openmax-kb --help
openmax-kb export client.facts/1                            # 各岗位确认过的事实合成一份，给所有岗位读
openmax-kb setup root main <kbId> <文件夹节点号> --confirmed-by <人>   # 登记人确认过的客户文件夹（不写知识库）
openmax-kb setup root main <kbId> --whole-kb --confirmed-by <人>       # 整个知识库就是根（products/ 直接在最上层）；这时写单的 refile 能动整个库里的文件，不限于一个文件夹。最上层建文件夹还没在真知识库上验过
openmax-kb apply kb.writes/1 --request <单号> [--dry-run]   # 照岗位的写单写进登记过的文件夹
openmax-kb export kb.receipts/1 --request <单号>            # 每一步的结果和每次写
openmax-kb sync                                             # 每小时的任务：先照做等着的写单，再查变化
openmax-kb scan [--dry-run] [--export]                      # 查登记过的文件夹的变化（只读）；设了 ASSET_SHELF_DIR 就同步到本机
openmax-kb export kb.changes/1                              # 上一份之后的变化
openmax-kb record reads <请求号> reads.json                 # Agent 从产品资料读到的值（写法见 SKILL.md）
openmax-kb export source.reads/1 --request <请求号>         # 交出这个请求的读数

# 仓库检出里：同样的子命令，引擎和协议从 uv.lock 装，目录自己给
export KB_DATA_DIR=<本包数据目录>      # 本包自己的库
export UG_HUB_DIR=<客户 hub 根目录>    # export 写到 exchange/ 下；或每次给 --out
uv run python3 scripts/kb.py doctor
```

`export source.reads/1` 默认写到 `exchange/source.reads/1/kb.<分区键>/<日>.json`，一个请求一个分区（协议 3.5）：请求号只含小写字母、数字、下划线
（不超过 64 个字符）时分区键就是请求号，否则是请求号 sha256 的前 12 位；文件里的 `request` 说它答的是哪个请求。状态没变不重写，
变了写进新的一天或 `kb.<分区键>-rNN`。这个请求没记过就拒（`reads_none`）。

## 往客户知识库写

写单 `kb.writes/1`、回执 `kb.receipts/1`、变化 `kb.changes/1` 按协议包里的 schema 和跨字段规则收和交；写单里本包不认识的键忽略。写单比 schema 多收两条本包的规矩：目录和文件名照本包的布局（`_shared` 只在 `products/_shared`），`refile.node_id` 是一个普通 id 段。

| 设置 | 作用 |
| --- | --- |
| `KB_ALLOW_WRITES=1` | 不设就只出计划，一次写都不发 |
| `ASSET_SHELF_DIR` | 客户文件夹在本机的同步目录；设了，查变化时一起同步（本机的文件只挪不删）；页面正文在里面的 `.pages/` |
| `KB_KILL=1` 或数据目录里的 `STOP` 文件 | 读和写全停 |
| `KB_OPENMAX_CLI` | openmax `kb.js` 的调用命令，默认 `node ~/zylos/.claude/skills/openmax/src/cli/kb.js` |

每次调用先过 kit 的 `write_guard`：白名单只有建文件夹、上传、挪、改名、建页面、改页面正文，没有任何删除。单个文件超过 100 MB、页面正文超过 100 000 字节不写（客户端程序一次传完、正文走命令行参数）。

每小时第 7 分跑者跑一次 `sync`（`host.json` 的 `tasks`）：先照做等着的写单并交回执，再查变化——同一条命令里先后做，查的时候看不到写到一半的东西；同一时刻只有一个在跑，撞上的安静退出。

- 哪些写单算「等着」：七天内、每个岗位的每个请求号最新的一份里，还没有做成、跳过或 `held` 的步骤（`held` 等岗位定，岗位交新的一份才再做；太大做不了的不再试）。`failed` 的每小时再试，只跑失败的步骤。同一目标（页面、文件位置、挪的文件）已经被更晚的单子或同一单里靠后的步骤写过的，这一步记 `skipped`，不盖新的。只有从头跑到尾的那一轮出回执，之前被打断的几轮做成的步骤和发过的调用算在这一份里；回执没交出去的（目录写不了、交之前被打断、手工 `apply` 没导出），以后的运行补上。两个岗位用了同一个请求号时，手工命令加 `--producer <岗位>`；两份回执在同一个分区文件夹里，读的一方按 `writer` 认。
- 被中途杀掉的那一次调用也在回执的 `calls` 里，`outcome` 是 `no answer: …`。上一轮没跑完时留下的 `held`、`failed`，手工 `apply` 会重试，每小时的任务照上一条。
- 页面步骤带 `base_revision_id`（写的人读到的版本号）时：页面现在还是这一版就更新，不管这一版是谁写的；不是这一版，或者页面不在了，报 `page_edited`，不写也不新建（`on_conflict: overwrite` 照旧盖掉改过的页）。不带的和以前一样，只更新本包写过之后没人动过的页。
- 页面步骤也可以写 `page_id` 加 `base_revision_id`，代替 `path`、`key`、`title`：更新一张已经在的页，文件夹叫什么都行，只要在登记的文件夹里面。只更新，不新建、不挪、不改名。页面不在了（或在回收站）报 `gone`，不在登记的文件夹里报 `outside_root`，不是读到的那一版报 `page_edited`。
- 没开 `KB_ALLOW_WRITES=1` 只查变化；设了 `KB_KILL` 或放了 `STOP` 整个安静退出。
- 写单或查变化连续 24 小时做不成、或有文件连续 24 小时读不到：做完之后退出非 0，跑者告诉 `operator`，最多一天一次。

文件节点的标记（`artifact_id@updated_at`）变了才下载，字节变了才算改过。`kb.changes/1` 每份只含上一份之后的变化，读的一方按 `seq` 全读。一个目录里原有的文件和页面一次全不见、这次什么也列不出时（也可能是看不到、答了空），先不报 `gone`，下一次还没有才报。一个文件夹的第一份要等首次扫描完整做完才写出，里面没东西也写（`files`、`pages` 都空），这样「空的」和「还没扫完」分得开：中途被打断或有读不到的，下一小时接着扫，进度看 `doctor` 的 `first_scan.<别名>`（超过 24 小时还没做完报不通过）。连续 24 小时读不到的文件不再挡第一份，读到了在后面的份里算新增。超过 200 MB 读不了的文件也不挡，列在 `scan` 输出的 `too_big` 和 `doctor` 的 `unreadable.<别名>` 里。一个文件连续 24 小时读不到，定时任务（`sync`）在照常做完之后退出非 0，跑者把名字告诉 `operator`，之后最多一天一次；全都读得到了重新计。

页面的正文同步到 `ASSET_SHELF_DIR/.pages/<路径>.md`，布局和知识库一样；放在隐藏目录里，是因为读素材的包会收同步目录里所有不隐藏的文件。`.pages/.index.json` 写每页的 `page_id`、`revision_id` 和 `sha256`，最后写：正文和它的 `sha256` 对不上时不要用，等下一次。版本号没变的页不重读；一次最多读 200 页，剩下的下一次接着读。

## 安装

安装名 `cap-kb`，装出来的命令是 `openmax-kb`；装机清单是根目录的 `host.json`（格式 `agent-flow.host/1`，见引擎仓文档），版本记录在 `CHANGELOG.md`。

主机的 `python3` 要 **3.11 及以上**，不用装依赖：发版时运行要用的东西全装进安装包的 `scripts/`（引擎的 `engines/`、`kit/`、协议包 `ug_protocol/`），主机上不用 uv、不用联网取依赖。
实测（macOS、v0.3.0 的安装包）：3.11 到 3.15 通过；3.10 和 3.9 起不来（缺标准库 `tomllib`）。引擎仓的 `requires-python` 是 `>=3.12`，那是它自己开发和测试的版本，3.11 只由本包实测，新装主机用 3.12 更稳。

引擎和协议都按 git tag 引用（#17、#22），本仓不放拷贝：`pyproject.toml` 钉引擎 `v0.12.0`（`agent-flow-engine`）、kit `v0.181.0`（`agent-flow-kit`，写护栏用，和引擎钉的同一个 tag）和协议 `v0.9.29`（`ug-protocol`），`uv.lock` 钉住 commit，做法见引擎仓 `docs/consuming-as-package.md`。
升级引擎：改 `pyproject.toml` 里的 tag 和 `.gitlab-ci.yml` 里 include 引擎模板的 `ref`（同一个 tag）；升级协议：改 `pyproject.toml` 里的 tag；然后 `uv lock`。运行时依赖只能是纯 Python（发版时拒绝编译出来的轮子），所以 `ug-protocol[check]`（带 PyYAML）只在开发依赖组里。
CI 的依赖安装（`.locked`）和 tag 发版作业（`host release`）用引擎仓的包 CI 模板（`ci/pack-locked.gitlab-ci.yml`、`ci/pack-host-release.gitlab-ci.yml`，按引擎 tag include）。密钥扫描的规则在 `.gitleaks.toml`（扩展引擎带的基础规则）。
`host.json` 的 `engine` 是 `0.10.0`：主机上要先装引擎的跑者组件 `agent-flow`（0.10.0；SKILL.md 的 `dependencies`）。
跑者每天 05:17（主机时区）跑一次 `export offering/1`（`host.json` 的 `tasks`，声明产出 `offering/1`，读它的岗位的 doctor 据此找到产出方）；
每小时第 37 分另跑一次 `export client.facts/1`。
装机和升级时主机层先备份本包的库，再跑 `db migrate`（`migrations.database`），失败就放回备份。

## 现在还没有的

| 缺什么 | 卡在哪 |
| --- | --- |
| 收客户资料、改旧条目的入口 | 本仓 #6 |
| `proofs[]`（证书、检测报告算哪条线的证明） | 要读文件、判证件是否还有效的那套还没有哪个能力步骤调用 |
| 「卖的是同一种东西」的判定 | 没有读者步骤（本仓 #5） |

## 数据归谁

- 本能力**自己的库**（本包数据目录里的 SQLite）：表结构和迁移只由本包写，只加不删，升级前备份。里面有：岗位用 `client.facts/1` 交回的值（缓存，可重收）、Agent 读到的东西（知识库里的草稿、产品资料里的读数；带出处），和往知识库写的账（登记的文件夹、每步结果、每次写）；都只追加。
- 岗位和别的能力**不读本库**，只读本包 `export` 出来的合约文件；本包也不读任何岗位的库或私有输出，只 `import` 登记过的合约（协议 12.7）。
- 客户的知识库就是本 Agent 所在 OpenMax Workspace 的知识库，是客户的：读用 openmax 技能的 kb 命令（读法在 `SKILL.md`）；写只走 `apply`，只写进人登记过的文件夹，不删。
- 生意判断不住在本包：做成带默认值的参数，写进 `params/kb.params-1.schema.json`（现在没有参数）。

## 检查

```sh
make install-tools     # uv sync --locked；git 要能读 agent-flow/engine、agent-flow/kit、ug/base/protocol
make ci                # 全部检查（ug 开发规范：lint、test、verify-*、verify-protocol），CI 每个作业跑同名 make 目标
make help              # 列全部目标
```

规范和本仓的约定在 `AGENTS.md`。

合约、登记表和检查器来自装好的 `ug-protocol`，不在本仓改：改协议仓库、打 tag，本仓改 `pyproject.toml` 里的 tag 再 `uv lock`。
