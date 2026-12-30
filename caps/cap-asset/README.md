# 素材架与交接（能力包 `asset`）

系统 2 的**能力包**（协议第 12 节：按请求交出一件产物、只做手艺判断、给两个以上岗位用）。
要 Agent 判断的手艺在 `SKILL.md`。
旧仓 `ug/shared/asset-skill-pack`（项目 289，参考快照 main@`3c0559c2`）今天仍在客户主机上服务，只作参考，不往旧仓推任何东西。
客户知识库部分去了能力包 `kb`（`ug/capabilities/kb`）；本包只管素材架与交接。

只做有岗位流程步骤调用的东西（范围：本仓议题 #4）。

## 收/交清单

能力包对外只有两个口：**合约文件**和 **CLI 动词**。动词名就是合约名；输出文件首行 `# <合约名>/<版本>`，内容过协议仓库里的 schema。

<!-- 生成，勿改：python3 tests/test_readme_table.py --write -->
| 合约 | 方向 | 状态 | 对面 | 动词 |
| --- | --- | --- | --- | --- |
| `handoff.batch/1` | 交出 | agreed | `adcopy`、`amazon`（planned）、`creative-strategist`、`google`（planned）、`meta`（planned）、`metaleads`（planned）、`qianchuan`（planned）、`tencent`（planned） | `export handoff.batch/1` |
| `handoff.coverage/1` | 交出 | agreed | `catalog`、`meta`（planned）、`outbound`（planned）、`seo`、`website`（planned） | `export handoff.coverage/1` |
| `handoff.ideas/1` | 交出 | draft | `image`（planned） | `export handoff.ideas/1` |
| `handoff.inputs/1` | 交出 | draft | `adcopy`（planned）、`image-creative`（planned）、`image`（planned）、`meta`（planned）、`video-creative`（planned）、`video`（planned） | `export handoff.inputs/1` |
| `handoff.originals/1` | 交出 | agreed | `amazon`（planned）、`catalog`、`google`（planned）、`image-creative`（planned）、`image`（planned）、`meta`（planned）、`qianchuan`（planned）、`shopify`（planned）、`tencent`（planned）、`video-creative`（planned）、`video`（planned） | `export handoff.originals/1` |
| `ads.demand/1` | 收入 | agreed | `amazon`（planned）、`google`（planned）、`meta`（planned）、`metaleads`（planned）、`qianchuan`、`tencent` | `import ads.demand/1` |
| `channels/1` | 收入 | agreed | `amazon`（planned）、`google`（planned）、`meta`、`qianchuan`（planned）、`tencent`（planned） | `import channels/1` |
| `handoff.needs/1` | 收入 | agreed | `catalog`、`geo`（planned）、`kb`（planned）、`seo`、`video-creative`（planned）、`video`（planned） | `import handoff.needs/1` |
| `offering/1` | 收入 | agreed | `kb` | `import offering/1` |
| `shelf.delivery/1` | 收入 | agreed | `image`、`image-creative`、`image-edit`、`video`、`video-creative` | `pull shelf` |
<!-- 生成部分结束 -->

## 命令

```sh
uv sync                                    # 仓库检出里：引擎和协议按 uv.lock 装进 .venv/
export ASSET_DATA_DIR=<本包数据目录>      # 本包自己的库
export UG_HUB_DIR=<客户 hub 根目录>       # export 写到 exchange/ 下；或每次给 --out
uv run python3 scripts/asset.py doctor
uv run python3 scripts/asset.py --help
```

## 素材架怎么认

文件放在哪决定它是什么（全文在 `scripts/assetlib/shelf.py` 开头）。两种布局一起读：

| 放在哪 | 认成 |
| --- | --- |
| `originals/<商品>/…`、`products/<商品>/photos|videos/…`、`products/<商品>/raw/…`（`raw/image/…`、`raw/video/…`，下面几层文件夹都行） | 原材料（待做创意） |
| 上面两处下的 `creators/<博主>/…`（知识库布局是 `products/<商品>/creators/<博主>/…`） | 创作者交来的原材料 |
| `finished/<商品>/<创意>/…` | 做图方交的成品 |
| `client/<商品>/<创意>/…` | 客户自己做的成品 |
| `products/<商品>/ads/<创意>/…` | 成品：带 `sources.json` 的按做图方算，不带的按客户自己做的算 |
| `products/<商品>/finished/image/<创意>/…`、`finished/video/<创意>/…` | 成品，规矩同上一行：带 `sources.json` 的按做图方算，不带的是人工做的 |
| `products/<商品>/finished/image/<文件>`、`finished/video/<文件>`（人直接放，没建文件夹） | 人工做的成品：文件名去掉尺寸（`_4x5`、`_9x16`、`_1x1`、`_1.91x1`、`_16x9` 写在哪里都认，末尾的像素数也去掉）就是创意，`a-1_4x5.jpg` 和 `a-1_9x16.jpg` 是同一个创意；只有 9:16 的那个，并给名字只差 `feed`、`story`、`reels` 或像素数的另一个（`a_feed_4x5` 和 `a_story_9x16` 是 `a_feed`）；只有尺寸的名字、图和视频放反了的，说不清 |
| `inbox/`、`products/_shared/`、别处的图和视频 | 说不清：列进 `handoff.batch/1` 的 `findings`，不归到任何商品 |
| `点子/<点子>/…`（或 `ideas/`） | 客户自己的点子，见下面「客户的点子」；不归商品，也不是成品 |
| `archive/`、`brand/`、`campaigns/`、`competitors/`、`data/` | 不读 |

交付单里的话照做：新的一条写 `replaces`，旧的那条不再往下交（`show files` 里写 `replaced`；内部样片的 `replaces` 不算）；`verbatim_of`（和 `request_id` 一起）原样带到 `handoff.batch/1`；`no_shelf_source: true` 代替 `sources`（两样都写的不算声明）。`stop` 由投放方自己读交付单做，本包不处理。

同名不合并：`finished/image` 和 `finished/video` 里的同名、`ads/` 和 `finished/` 里的同名，各是一个创意，但创意号相同，所以 `handoff.batch/1` 里这个号只列一条，标 `blocked`（`name_collision`，列出各处文件夹），`pull shelf` 也报 `shelf_creative_twice`；改名或删掉一边才放行。

谁做的，收货方看 `handoff.batch/1` 每个创意的 `source`：`client_made` 是人工做的，`maker` 是做图方交的，`maker` 一栏写着是哪个岗位。两种都收，规矩不同：人工做的有一个能投的尺寸就行，不用写 `sources.json`。做图方的图片要齐 `required_sizes`，但交付单 `variant` 里写明某个尺寸不做（`4x5` / `9x16` 为 `how: none`，`reason` 是 `client_declined`、`source_too_small`、`share_too_small`、`refused_at_check` 之一）的，这个尺寸不算缺。

岗位从两份合约读结果：`handoff.batch/1` 里 `status: ready` 的是「可直接投」，`handoff.originals/1` 里列出的是「待做创意」；`show files` 给 Agent 逐个文件看同样的结论。

## 客户的点子

`pull shelf` 读完素材架，把「点子」文件夹记成 `handoff.ideas/1`（写法在 `scripts/assetlib/ideas.py` 开头）：

- 一个子文件夹是一个点子，文件夹名就是它的名字。`.md`、`.txt` 是客户原话，一字不改；JPEG、PNG 是参考图，只交 `sha256` 和位置。别的文件不收，`warnings` 报 `idea_file_skipped`。
- 直接放在「点子」下的一个文字文件，是一个只有话的点子。直接放的图没有名字，报 `idea_file_skipped`（`no_idea_folder`）。
- 客户在知识库里写的页面同样算：kb 把正文放在 `.pages/点子/…`，正文的 `sha256` 和 `.pages/.index.json` 对得上才用。对不上的点子保持上次读到的样子，报 `idea_not_ready`。
- 原话里单独一行 `items: a, b` 说明给哪几个商品（`handoff.originals/1` 的 `item`），不算原话；没写就是所有商品。
- 文件夹或页面拿掉，状态变 `withdrawn`；放回来又是 `new`。说不准是不是真拿掉的，点子保持上次的样子，也报 `idea_not_ready`：整个素材架一个文件都没有时，放过文件的点子；`.pages/.index.json` 没有或读不出时，写过页面的点子。
- 读过而没有点子，交一份空清单；素材架是空的也一样。

## 定时

`host.json` 登记一个任务 `shelf-hourly`：每小时第 20 分跑 `pull shelf --export handoff.batch/1 --export handoff.originals/1 --export handoff.ideas/1`，用默认参数，排在 kb 第 7 分的同步之后、投放岗位第 35 分那一轮之前。
kb 的同步是一个文件一个文件换上去的（每个文件完整），拖过第 20 分时这一次读到的是同步到一半的文件夹，下一小时补齐。
要设 `ASSET_SHELF_DIR`，没设就不登记。没有新东西不写文件，结果说原因；读不到目录、交不出合约时告诉装包的人。

`export handoff.coverage/1` 用 `--for` 说给谁读（`seo` 默认、`website`、`outbound`、`catalog`、`ads`），`--campaign` 说读哪份要料清单（默认最近收的那份）。
读者之间按需求类的读者词表过滤。`catalog` 例外：必须给 `--campaign`，读的是它自己记的那份清单（`catalog-<图册名>`），不过滤（词表里没有它，protocol#69）。
价格条款这类永不发布的类，除了 `outbound` 谁都只看得到状态，看不到文件。

## 安装

安装名 `cap-asset`，装出来的命令是 `openmax-asset`；装机清单是根目录的 `host.json`（协议 12.18），版本记录在 `CHANGELOG.md`。
引擎和协议按 git tag 做包依赖，仓里没有拷贝（#22）：`pyproject.toml` 钉引擎 `v0.12.0`（`agent-flow-engine`，kit 随它装上）和协议 `v0.9.24`（`ug-protocol`），`uv.lock` 钉住 commit。升级引擎改 `pyproject.toml` 的 tag 和 `.gitlab-ci.yml` 里两个 include 的 `ref`（同一个 tag），升级协议改它的 tag，然后 `uv lock`。
发版时运行要用的东西装进安装包的 `scripts/`，主机上不用 uv。主机上要先装引擎的跑者组件 `agent-flow`（SKILL.md 的 `dependencies`）。
装机和升级时主机层先备份本包的库，再跑 `db migrate`（`migrations.database`），失败就放回备份。
命令、钩子和 SKILL.md 的主机头在发版时从 `host.json` 生成，不进仓库。参数文件用 YAML 写时主机的 Python 要有 PyYAML，用 JSON 写不用装。

## 现在还没有的

| 缺什么 | 卡在哪 |
| --- | --- |
| coverage 读 kb 的 `offering/1` | 现在只收下（`import offering/1`，按合约核对后记下），还没有哪个 export 读它：ug/roles/organic/seo#39 |
| 直接读客户知识库：现在读的是本机目录 `ASSET_SHELF_DIR`，由 kb 能力同步下来 | 本仓 #6 |
| 客户成品压缩包归档、4:5 和 9:16 小图比对认同一设计；聊天收图自动归位 | 本仓 #6 |
| 素材架布局的规则页和同步计划 | meta p3_C1 还没有 asset 的能力标记 |

## 数据归谁

- 本能力**自己的库**（本包数据目录里的 SQLite）：表结构和迁移只由本包写，只加不删，升级前整库备份到数据目录的 `backups/`；比代码新的库拒绝。
- 版本号在 `VERSION`，每版在 `CHANGELOG.md` 写 `Host action:`；打 `vX.Y.Z` 标签时流水线核对标签、`VERSION`、`CHANGELOG.md` 和 `host.json` 的版本一致。
- 装机清单是根目录的 `host.json`（安装名 `cap-asset`），由引擎主机层读（协议 12.18）。
- 岗位和别的能力**不读本库**，只读本包 `export` 出来的合约文件；本包也不读任何岗位的库或私有输出，只 `import` 登记过的合约（协议 12.7）。
- 生意判断（花多少、停不停、什么算赢）不住在本包：做成带默认值的参数，写进 `params/asset.params-1.schema.json`，岗位可在自己仓的 `params/asset.yaml` 覆盖（协议 12.5）。

## 检查

```sh
uv sync --locked
uv run python3 "$(uv run python3 -c 'import ug_protocol; print(ug_protocol.TOOLS)')/contract_check.py" --pack-root .
uv run python3 -m unittest discover -s tests
```
