# contracts/：包与包之间交换的文件（底座的唯一一份）

两个包以上读写的合约，在新架构（`ug/roles/*`、`ug/capabilities/*`）里只住这里（协议第 3.5、12 节；D6：合约的 schema 留在底座）。它随协议拷贝进包
（`<包>/<拷贝>/contracts/`），包用 `tools/contract_check.py --pack-root .` 对照自己的收/交清单（`skill-pack.toml` `[contracts]`，D7）。

| 文件 | 是什么 | 谁写 |
| --- | --- | --- |
| `<kind>-<版本>.schema.json` | 一个合约的形状（JSON Schema 2020-12 的一组关键字，第一个键是 `$schema`；协议 12.2） | 手写，本仓库 MR |
| `examples/<kind>-<版本>.example.json\|tsv` | 一份能过 schema 的样例文件（首行是标记；数据全是合成的 demo 值） | 手写 |
| `packs.yaml` | 新架构的包短名登记：短名（键）、类别（role / capability / base）、仓库、状态（planned / active / retired，v0.5.5：定义见协议 12.1；和 GitLab 对不对得上由 `tools/registry_check.py` 查，R8）、接手旧仓（`ug/channels|shared|core|sales/*`）的哪些包 | 手写，本仓库 MR；短名、类别、仓库、状态、`was`、`runs` 只住这里（#12）。引擎登记表（agent-flow/engine `registry/packs.json`）按短名引用，由引擎 CI 对照 vendored 的这份检查（agent-flow/engine#8） |
| `packs-1.schema.json` | `packs.yaml` 的定义（JSON Schema 2020-12）；R1 用它验 `packs.yaml`。不是合约 | 手写 |
| `INDEX.md` | 生成的视图：全部合约；每个岗位从哪个能力收什么、交什么；每个能力的收/交清单 | **生成，勿改**：`python3 tools/contract_check.py --write-index` |

## 规矩（继承旧仓 playbook `contracts/README.md` 的四条，不另立）

1. **首行写名字**：`# <kind>/<版本>`；读者见到别的首行、不认识的版本就拒。
2. **读者忽略不认识的键**：不写 `additionalProperties: false`；交出方随时可以加可选键。
3. **破坏性改动是新版本**（删键、改名、改含义或类型、加必填键）。`draft` 的合约在两边代码都按它读写之前可以直接改；之后升 `agreed`，再改就是新版本。
4. **一份文件只写一次**（同名不同字节拒绝）；读者把读到的原样存进自己的 raw。

状态 `agreed` 说的是**字段**两边已经对齐；今天还没写首行标记的交出方（旧仓里不少文件是裸 JSON，名字放在 `contract` / `schema` 键里），在该合约的 `x-rules` 里写明过渡办法（读者先接受两种写法，交出方再补标记）。

文件交到哪：客户 hub 的 `exchange/<kind>/<大版本>/<交出方短名>/<日或 as_of>.json`，根目录由环境变量 `UG_HUB_DIR` 给；`x-rules` 声明了分区键的合约目录写 `<短名>.<键值>`（`shopify.sg`），同日补写的目录在最后加 `-r02`、`-r03`……（`shopify.sg-r02`）。读者去掉 `-rNN` 按目录分组，组内按（日期，目录全名）取最新的一份；接受多个交出方目录，过渡期也认旧包的 CLI 短词目录（协议 3.5「交付位置」）。

**停掉的合约不删 schema**，状态改 `retired`：`x-producer`、`x-consumers` 都写空列表，`$comment` 写哪个提交停的；文件留着当记录，名字不再重用；
任何包的 `provides` / `accepts` 都不许再列它（P4）。`INDEX.md` 把它单列在「已退役」，不再列交出方和收入方。今天退役的：`account.evidence/1`；v0.5.4 起还有 `audience.lenses/1`、`messages/1`、`scene.brief/1`（唯一交出方 user-insight 归档，达太 12-08）。

关键字、`x-` 键、状态（`in-use` / `agreed` / `draft` / `retired`）的定义见协议 12.2；`contract_check.py` 的 R1–R7 守它们（R7，v0.5.0：`x-vocabulary` 指向的 `vocab/` 词表）。

个人数据：每份合约根上写 `x-personal-data`，`none`（没有人）或 `pseudonymous`（只有本装机内的假名，`x-personal-fields` 列出字段，如 `orders[].customer_key`）；
直接能认出人的东西（邮箱、电话、姓名、地址、工具自己的人 id）不进任何合约（协议 12.2，R4 守）。

## 名字从旧仓怎么换过来

`x-producer` / `x-consumers` 写新架构的短名（`packs.yaml` 里 `packs` 下的键）。不带后缀 = 这个包接手的旧仓前身包今天在 main 上的代码读写它（迁过来时带上）；
`:planned` = 今天任何代码都没有。旧仓的 video-creatives 一分为二（D3）：**接单、读投放结果定下一批**是岗位 `video-creative`
（收 `ads.demand/1`、`ads.results/2`、`creative.learnings/1`，`remake.brief/1` 计划中），**渲染、配方、拆片、素材和交出成品**（`ads.creatives/1`、`shelf.delivery/1`）是能力 `video`；
image-creatives 同样一分为二：岗位 `image-creative`（收前三份），能力 `image`。人点「交片」是岗位决定什么时候交，交出方仍是能力（12.1）。v0.4.0 的岗位 `creative` 在 v0.5.0 改名 `video-creative`，不留别名。能力 `copy` 在 v0.5.4 改名 `adcopy`（达太 12-08；仓库本来就是 `ug/capabilities/adcopy`），不留别名；它的三份合约跟着改名 `adcopy.request/1`、`adcopy.proposals/1`、`adcopy.review/1`，字段不变，过渡期读者也认旧名（见各自 `x-rules`）。
lifecycle 并入 measurement；video-recipes 并入 video；image-recipes 并入 image；social-library、search-intel 并入 ad-library。

每个 schema 的 `$comment` 写它从旧仓哪个文件来（`<仓>@<提交>:<路径>`）、这里改了什么、为什么；多份走样的副本合成一份时，逐条写出每份的差别和怎么合的。

**`shared` 是能力（v0.5.5）。** 旧仓 meta-ads ↔ ads-hub 的 6 份合约（#18）当初按「岗位 meta ↔ 岗位 shared」进来。#35 C 把 `shared` 改成能力（只交产物、不做取舍；
接客户、选市场、分预算、自动化级别归渠道岗位，现在是 meta），它还没建仓，所以这 6 份里它那一方都写 `shared:planned`；`markets/1` 的交出方改为 `meta:planned`
（选市场归渠道岗位；能力不留人确认过的取舍，协议 12.1 (c)）。没有真实的交出方或收入方，这 6 份都回到 `draft`，`x-evidence` 留着。
`markets.map/1` 是 meta（和计划中的 shopify）交给 `shared:planned`，照旧 `draft`。

## 不在这里的

- 岗位 ↔ 岗位的合约（`ads.ops/1`、`inquiries/1` 等）：
  第 3.5 节不分岗位还是能力，两个包读写就进来；其余在协议仓库议题里排。旧仓 meta-ads ↔ ads-hub 的 6 个（#18）已在这里，v0.5.5 起是岗位 ↔ 能力，见上一段。
- 只有一个包写、也只有它读的内部文件格式（如 meta 内部的 `structure.verdict/1`、`smartly.op/1`，seo 内部的 `relevant.market/1`，video 内部约 50 种 `vrec.*`）：
  v0.5.0 起放本包的 `schemas/<名>-<版本>.schema.json`，不放 `contracts/`（协议 12.1，P12 查）；本包的 `contracts/` 只放收/交用、今天只有本包代码的合约（12.3）。
