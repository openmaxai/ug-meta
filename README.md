# Meta 投放专员（meta）

替一家 Shopify 店在 Facebook 和 Instagram 上投广告：一个国家一个广告系列，一款商品一个广告组，一份素材一条广告；哪款商品、哪个国家、每天花多少、哪条广告该停，每小时对一遍。客户每天早上收到一页控制台，看得出哪款好卖、哪个创意好、接下来该定什么。花费不过客户给的每月上限，新广告建好都先暂停，客户点头才打开。

## 安装

本包只发布在 GitHub `openmaxai/ug-meta`。

新主机直接安装 `ug-meta`。已经装着 `meta` 的主机先别装 `ug-meta`，否则两个组件会各自运行。换装另行安排。

在新主机上先装下面「依赖的能力」里要主机另装的能力，再用同一版的离线包装本包：

```
zylos add ./ug-meta-<版本>.tar.gz --upstream-config direct --yes
```

装完验一下：`openmax-meta doctor --json`，每项都过、`ok` 为 true。

要配的设置：

- `META_ACCESS_TOKEN`：能读写这个广告账户的 Meta 令牌，配在主机的环境里。
- `UG_MCP_KEY_META`：算预算的服务给这台安装的钥匙（`ugmk_live_` 开头，向给你装包的人要）。在本包的文件夹里跑 `python3 scripts/host.py connections set UG_MCP_KEY_META --stdin`。没有它，每天的预算停在原来的数，控制台写「没判」，每月上限和停广告照常。
- 客户的投放设置（广告账户、主页、国家、每月的钱、最低回报等）：用 `openmax-meta setup --file FILE` 存，字段见 [SKILL.md](SKILL.md)。
- 数据目录由环境变量 `META_DATA_DIR` 指定，和别的包交换文件的目录由 `UG_HUB_DIR` 指定。

## 依赖的能力

本包只有流程、裁决和业务规则；读写平台、做图、画页面的代码在能力包。「随包带」的不用另装，版本见源仓 `pyproject.toml` 的 `[tool.uv.sources]`（该文件只在源仓提供）。

| 能力 | 用它做什么 | 哪几条流程用 | 怎么来 |
| --- | --- | --- | --- |
| [meta-api](https://github.com/zylos-ug/cap-meta-api) | 连 Meta：读、写、上传、广告的写法、素材尺寸检查 | 凡是读写 Meta 的 | 随包带 |
| [shared](https://github.com/zylos-ug/cap-shared) | 画客户控制台 | 3 | 随包带 |
| [shopify](https://github.com/zylos-ug/cap-shopify) | 交来商品、库存和订单；按缺货规则判断 | 2、7 | 主机另装 `cap-shopify` |
| [adcopy](https://github.com/zylos-ug/cap-adcopy) | 知识库里的文案页：存客户原话和客户点过头的；按公式写文案，核对依据、字数和不许说的话 | 6、11 | 主机另装 `cap-adcopy` |
| [asset](https://github.com/zylos-ug/cap-asset) | 素材库：收客户的素材，交出能投的 | 2、9 | 主机另装 `cap-asset` |
| [kb](https://github.com/zylos-ug/cap-kb) | 客户的知识库：存素材、文案页和最新一份控制台 | 3、9、11 | 主机另装 `cap-kb` |
| [image-edit](https://github.com/zylos-ug/cap-image-edit)、[video](https://github.com/zylos-ug/cap-video) | 给缺的 4:5 和 9:16 出结论（图、视频） | 2（video）、10、12 | 主机另装 `cap-image-edit`、`cap-video`；不装就向客户要缺的尺寸 |
| [image](https://github.com/zylos-ug/cap-image) | 读它做好的图 | 2 | 主机另装 `cap-image` |

每个星期几多给还是少给、每天的数、今天该加还是该减，由核心服务的 `meta` 模块算，每轮联网去问，要 `UG_MCP_KEY_META`。

## 怎么用

装好、设置存好、客户点头之后，主机每小时（9 点到 21 点）自己跑一轮，每天早上自己更新控制台、发一条带链接的短消息；平时只需要对 Agent 说客户的话（停某个国家、改每月的钱、某款商品不投、看看尺寸够不够……）。命令和每种情形的做法在 [SKILL.md](SKILL.md)；每版改了什么、装机要做什么在 [CHANGELOG.md](CHANGELOG.md)。

## 开发

- 开发在源仓里做，先读源仓的 `AGENTS.md`（它不随包发出去）。`make install-tools` 装好环境，`make ci` 跑全部检查。
- 发版：`VERSION`、`host.json`、`CHANGELOG.md` 写好新版本，合进 main 后打 tag `vX.Y.Z`，流水线把包只发到 GitHub `openmaxai/ug-meta`，同一份离线包（`<安装名>-<版本>.tar.gz`）留在发版作业的产物里。发出去的只有基础文件、`scripts/` 和 `skill-pack.toml` 里 `[release] ship` 列的路径；新加了运行时要读的文件，就写进 `ship`。
- CI 里不在 `make ci` 的作业：`mr-title`（只在 MR 流水线跑，要读 MR 的标题）、发版作业（只在 tag 流水线跑）、`engine portability`（引擎带来的流程可移植性检查，只提示、黄了不拦）。
- 改 `scripts/adrun/round.py` 之前先跑 `tests/test_drills.py`（每一次写入处断掉、每一次存盘处杀掉，后面的轮次都不能重复建）。

## 文件地图

| 路径 | 是什么 | 谁写 |
| --- | --- | --- |
| `skill-pack.toml` | 包的声明：名字、收 / 交的合约 | 手写 |
| `host.json` | 装机清单：命令、动词、定时任务、数据目录 | 手写 |
| `SKILL.md` | 主机 Agent 读的说明 | `description`、`dependencies` 和正文手写；其余主机键（`name` 是占位）和文末的 host 块（`host.json` 声明了流程时）发版时由 `host.json` 生成，勿手写 |
| `scripts/meta.py`、`scripts/adrun/`、`scripts/creative_order/`、`scripts/promotion/` | 命令入口和动词；每小时一轮、钱的算法、每周分钱、控制台的数据、广告的写法、下创意单、大促等 | 手写 |
| `processes/*.bpmn` | 流程（下表）；细节以图为准；只在源仓，不随包发 | 手写 |
| `uv.lock` | 锁住的依赖（只在源仓，不随包发） | `uv lock` 生成，勿手改 |

流程一览（流程图在源仓的 `processes/`，是源头，细节以图为准）：

| 流程 | 什么时候 | 做成什么 |
| --- | --- | --- |
| 1 上岗 | 新客户给了权限 | 问清国家、钱和商品，对齐现有素材的尺寸，客户点头后第一批广告建好，等人打开 |
| 2 每小时核对并调整广告 | 9 点到 21 点每小时 | 能卖又有素材的都在投，不能卖的不花钱；逐个调流程 5、6、7 |
| 3 每天出控制台 | 每天早上 | 更新控制台，发一条带链接的短消息 |
| 4 客户指令 | 客户说话 | 停开、改预算、加国家、改商品规则；点名改某几条广告；开关创意下单、点名要新图 |
| 5 国家广告系列 | 流程 2 调它 | 每月上限和每天的钱；停掉白花钱的广告 |
| 6 商品广告组 | 流程 2 调它 | 每款商品一组，有素材就建广告，缺货就停 |
| 7 商品目录同步与目录广告 | 流程 2、4 调它 | 目录里只有有货的商品进目录广告 |
| 8 每天调预算 | 每天早上，出控制台之前 | 每个国家按自己的成绩把今天的钱加一步、减一步或不动；每月的钱只有客户点头才动 |
| 9 素材接收与版位校验 | 客户发来图片或视频，或要把现有素材盘一遍 | 能投的进素材库，投不了的当场说差在哪 |
| 10 对齐素材尺寸 | 流程 9 调它 | 建广告前客户就知道每份素材能投哪些版位、缺什么尺寸，并定好缺的怎么办；Agent 补的由客户验收 |
| 11 写广告文案 | 流程 1、4、9 调它 | 客户给的原文一字不改存进知识库的文案页，不够 5 条再按公式写、客户点头后补上；新广告都从这里取 |
| 12 裁或补出一个尺寸 | 流程 10 调它 | 做出一份没切坏的草稿，或说清为什么做不了 |
| 13 开关创意下单 | 流程 4 调它 | 客户定要不要让本岗位下单做图，默认关 |
| 14 下创意单 | 流程 4 调它 | 客户点名要新图，做图岗位直接收到单子 |
| 15 跟进创意单 | 每天早上，有在等的单时 | 客户知道做好几张、少几张、为什么 |
| 16 准备大促 | 有快到的大促时 | 日期、花费、目标、素材都和客户定好，大促广告建好暂停着等 |
| 17 大促期间盯花费 | 从开始前一天起每 3 小时 | 加的钱和起止时间提前排好，由 Meta 投放；每天早上按成绩重新预测；总数不超，结束后回到平常 |
