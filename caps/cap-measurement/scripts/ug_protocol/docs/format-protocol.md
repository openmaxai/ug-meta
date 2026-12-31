# ug 合约协议：包与包怎么交接（Contract and Handoff Protocol）

版本：0.9.42（与仓库根 `VERSION` 相同；CI 守）

住在：协议仓库（本仓库，地址见 README 开头）。包用它的两种办法（装成 Python 包，或过渡期的 vendored 拷贝）见 README「包怎么用」；包里不改它。
本文件是 SSOT：和别的文档冲突时以本文件为准，或先改本文件。0.6.0 把它瘦到只剩合约和交接：流程怎么写、引擎怎么执行，以引擎仓
`agent-flow/engine` 的 `docs/bpmn-support.md` 为准；删掉的节（治理、迁移、历史、旧写法）去哪了见文末「0.6.0 删掉的节」，原文在 git（`git show v0.5.81:docs/format-protocol.md`）和 CHANGELOG 里。
节号沿用 0.5.x：合约、包和议题里引的「协议 12.2」「3.5」照旧有效。

## 0. 这份协议管什么，不管什么

**管：** ug 的岗位（`ug/roles/*`）和能力（`ug/capabilities/*`）之间交什么、怎么交、谁交谁收——合约（`contracts/`）、包的登记（`contracts/packs.yaml`）、
包的收/交清单、生意参数、调用方式和交换目录，以及守这些的检查（`tools/contract_check.py` 的 R1–R7、P1–P14、P30–P35，`tools/registry_check.py` 的 R8–R10）。

**不管：** 流程（BPMN）和决策表（DMN）怎么执行、哪些元素能用——那是引擎的事，见 `agent-flow/engine` 的 `docs/bpmn-support.md`；流程画法、泳道、
流程页、迁移卫生、评审流程也不在这里（0.6.0 删掉，见文末）。

**总原则：标准用来消除方言，不用来增加层次。** 任何新标准、新规则，先回答「它消除了哪一种今天正在发生的不一致」，答不上来就不加。

## 1. 标准与版本

| 层 | 标准 | 版本 | 谁守 |
| --- | --- | --- | --- |
| 合约、参数、包内文件格式 | JSON Schema | 2020-12（只用 12.2 的关键字） | `contract_check.py` R1–R5、P7、P12 |
| 受控词表 | W3C SKOS，写成 JSON-LD 1.1 | SKOS 2009-08-18；JSON-LD 1.1 2020-07-16 | `contract_check.py` R7 |
| 业务流程、决策表 | OMG BPMN 2.0.2、OMG DMN 1.4 | 执行的子集由引擎定 | 引擎的执行器和 `portability_check`（`docs/bpmn-support.md`） |
| 状态机（待定） | W3C SCXML | Recommendation 2015-09-01 | `correspondence_check.py` C1–C4（SCXML 机器层待定，见 CHANGELOG 0.6.0） |

### 1.1 共用词表（W3C SKOS，v0.5.0）

它消除的不一致：同一张类别表（素材需求的 38 类、广告宣称的 19 类）各包各抄一份，合约里也抄一份，抄的那份不跟着改。

- **住处**：`vocab/<名字>.jsonld`，一个文件一个 `skos:ConceptScheme`，和合约一起发。两个包以上用的词表才进这里；内容由 `maintainer` 那个包负责，改动走本仓库的 MR。
- **写法**：JSON-LD 1.1，全部文件同一个固定的 `@context`（键名短：`prefLabel`、`notation`、`definition`……），包的代码当普通 JSON 读。概念都挂在 `hasTopConcept` 下：
  `notation` 是文件和合约里写的代码（小写、下划线），`id` 是 `<表的 id>#<notation>`；`prefLabel`、`altLabel`、`definition`、`example` 是按语言的映射（`{"en": …, "zh": …}`），
  每个语言一个 `prefLabel`。表的 `id` 是 `https://git.coco.xyz/ug/ns/vocab/<文件名>`。合约字段只用一部分时，用 `skos:Collection`（`included` 里，`id` 是 `<表>#<集合名>`）。
- **SKOS 之外的属性**只有 Dublin Core 的 `source` 和 `vocab/skos-vocab-1.schema.json` 定义的 `ug:` 属性（`maintainer`、`readers`、`publish`、`blockLevel`、`usuallyOn`、`risk`）；别的键一律拒。
- **合约怎么引用**：`x-vocabulary` 写指针 `vocab/<名字>.jsonld` 或 `vocab/<名字>.jsonld#<集合名>`，不再抄清单（只属于这份合约的小词表仍可写清单）。
- **检查**（R7）：每个文件过 `skos-vocab-1.schema.json`；表 `id` 和文件名一致；概念 `id`、`notation` 不重复；集合成员是本表的概念；`maintainer`、`readers` 是 `packs.yaml` 里没退役的包；
  每个 `x-vocabulary` 指针解析得到。现有的表：`need-classes`（asset）、`claim-types`（adcopy）、`industry-materials`（video-creative）。

## 2. ug 扩展：只作标注，只放引用

流程和决策表的元素、语义、执行范围归引擎（`docs/bpmn-support.md`：BPMN、DMN 读哪些元素，FEEL 子集，拒绝什么；0.5.x 的 §2.2 白名单、§3.2、§6、12.14、12.21 删掉了，
以那份文档为准）。本协议只定 ug 自己的扩展：

- **一个命名空间**：`https://git.coco.xyz/ug/ns/ug/1`，前缀 `ug:`。BPMN 写在 `<extensionElements>` 里的 `<ug:*>` 子元素；DMN 直接放 `<ug:*>` 子元素；SCXML 用 `ug:` 属性和 `<ug:*>` 子元素。
  永不在标准自己的命名空间里自造属性或元素，也不用别的引擎私有命名空间（`camunda:`、`zeebe:`）。
- **只作标注**：执行器不读任何 `ug:`；去掉全部扩展，流程的行为不变。
- **只放引用**：`ug:` 的值只能是 id、合约 `<合约名>@<大版本>`、能力短名、裁决 id、议题号、本包 params schema 里的参数名；
  永不是数、时长、钱、百分比、条件表达式或说明文字（数值住参数的 JSON Schema，12.5；判断住 DMN、BPMN 的标准位置；文字写 `name` / `documentation` / XML 注释）。
- **允许哪些、值是什么语法，只登记在一处**：`ssot/ug_extensions.json`（形状 `ssot/ug_extensions-1.schema.json`）。引擎的可移植性检查按它查（引擎 v0.7.1 起先读装好的 `ug_protocol` 里的这份，
  读不到再读包里拷贝的 `protocol/ssot/ug_extensions.json`，两处都读不到判红；见引擎 `docs/bpmn-support.md`「ug 协议从哪读」）；不在表里的 ug 元素、属性失败。改这张表是本仓库的一次 MR。

## 3.5 合约层：合约住哪、文件交到哪

包与包之间交的数据叫合约。**两个包以上读写的合约只住本仓库的 `contracts/`**（D6：合约的 schema 留在底座），随协议到包里；只有一个包读写的放那个包自己的 `contracts/`。

| 是什么 | 在哪 | 谁写 |
| --- | --- | --- |
| 一个合约的形状 | `<kind>-<版本>.schema.json`（JSON Schema 2020-12，12.2 的关键字） | 本仓库（共享的）/ 本包（只有自己用的） |
| 谁交、谁收 | schema 的 `x-producer` / `x-consumers`；包的 `skill-pack.toml` `[contracts] provides` / `accepts` | 本仓库 / 本包；`contract_check.py` 守两边一致 |
| 一份合约文件 | 首行 `# <kind>/<版本>`，其后一个 JSON 文档（两份老合约是 TSV） | 交出方 |
| 文件放在哪 | `<hub>/exchange/<kind>/<大版本>/<交出方短名>[.<键值>][-rNN]/<日或 as_of>.json` | 交出方写，收入方读 |

一个合约 id 全体系只有一份 schema，不许手拷；第二个包开始读写时，先进本仓库。

**交付位置**。相对布局由协议定，根目录 `<hub>` 由运行时给：环境变量 `UG_HUB_DIR`。

- `<kind>/<大版本>` 就是首行标记里的名字（`# customer.value/1` → `exchange/customer.value/1/`）；`<交出方>` 是 `packs.yaml` 的短名；文件名是交出那天 `YYYY-MM-DD`
  （按 `as_of` 出的用 `as_of` 那天）；后缀随 `x-format`。
- **一份文件写一次**（12.2 第 4 条）：不改、不覆盖（删人除外，见 12.2）。
- **按键分区**：合约的 `x-rules` 声明了分区键的，每个键值一个目录 `<短名>.<键值>`（`shopify.sg`）；键值转小写，只用 `a-z`、`0-9`、`_`。没有分区键的合约，目录名里没有 `.`。
- **同日补写 `-rNN`**：同一天要再交一份时不动原文件，写进同级新目录 `<基础目录>-r02/<日>.json`，再补 `-r03`……（`02`–`99`）；`-rNN` 永远在最后（`shopify.sg-r02`）。
- **读者**：列出 `exchange/<kind>/<大版本>/` 下的目录，去掉末尾 `-rNN` 按基础目录分组（一组 = 一个交出方，分区合约是一个交出方的一个键值）；组内按（文件名的日期，目录全名）
  取最大的一份，首行或 schema 不过的退到下一份。不同的组互不顶替；几个交出方之间怎么取舍由该合约的 `x-rules` 说。
- **过渡期**：旧包把交出方目录写成 CLI 短词（`meas`、`shop`、`mads`……），读者同时接受，直到旧包停写；新交出方只写短名。

**快照型和窗口型**。根上的 `x-file`：`snapshot`（默认）是交出那天的整份现状，读最新一份就够；`window` 是一段日子里的行，近处的行还会变。窗口型：

- 交换目录一天只放一份常备窗口（窗口起止写在文件里，长度是交出方的代码数据，不是参数）；`--from` / `--to` 的临时窗口只走 `--out` 或 `--json`，不进 `exchange/`。
- 根上写 `x-row-key`（唯一确定一行的字段，JSON 写 `<数组>[].<字段>`，TSV 写列名；字段在行里必填），`x-rules` 里有一句点名全部行键字段；快照型不写 `x-row-key`（R4 守）。
- 读者拼更长的历史：读多天的文件，按行键去重，以最新文件里的为准；`final: true` 的行以后不再变。

## 8. 明确不做

- 不引入 OSLC、SBVR；不把算式塞进 DMN 的 FEEL（算式留在代码，DMN 只引用）。
- 代码的数据（常数、消息码这类表）不转成 XML：用 YAML / JSON ＋ JSON Schema。
- **不引入第三方工作流引擎**（Camunda、Zeebe 等）：执行只由 `agent-flow/engine` 承担，包不自造推进器。

## 11. id 语法（合约和标记里用到的）

| 对象 | 语法 | 例 |
| --- | --- | --- |
| 合约 id | `<合约名>/<大版本>`：首行标记、`[contracts]` 清单、`export` / `import` 动词里都这样写 | `handoff.inputs/1` |
| 合约引用（BPMN 标记里） | `<合约名>@<大版本>` | `handoff.inputs@1` |
| 包短名 | `[a-z][a-z0-9-]*`，`contracts/packs.yaml` 的键；合约里 `<短名>:planned` 表示今天没有代码读写 | `asset`、`video-creative` |
| 流程 / 流程步骤 | `p<n>` / `p<n>_<步骤号>`（步骤号照抄，不重排） | `p6`、`p6_F5` |
| 能力调用 | `<ug:capability ref="<能力短名>" contract="<合约名>@<大版本>" [mode="read｜run｜apply"]/>`，放在 task 的 `extensionElements` 里；库依赖写 `mode="library"`、不写 `contract`（12.6） | `<ug:capability ref="asset" contract="handoff.inputs@1"/>` |
| 交给核心的工具 | `<ug:core tool="<工具名>"/>`，放在 task 的 `extensionElements` 里，一步可以有几个；工具名 `[a-z][a-z0-9_]*`，是 mcp-server 的 `tools.json` 里的名字（12.6、12.22） | `<ug:core tool="score_ads"/>` |
| 共用子流程调用 | `<callActivity id="p<n>_C<序号>" calledElement="<被调流程的 process id>"/>`（12.6） | `<callActivity id="p1_C1" calledElement="p7"/>` |
| 生意参数 | `[a-z][a-z0-9_]*`，`params/<短名>.params-1.schema.json` 的属性名；`x-contract` 是 `<短名>.params/1` | `stockout_days` |

## 12. 岗位与能力：包的类别、合约和收/交清单

检查器是 `tools/contract_check.py`（标准库加 PyYAML）：本仓库里跑 R1–R7，包里 `--pack-root` 跑 P1–P14、P30–P35；`--card` 打印能力卡（12.25）。
新加的结构化数据只用标准格式：数据用 YAML 或 JSON，定义用 JSON Schema 2020-12。

### 12.1 包的类别（D3）

一句话判据：**有业务目标、要做取舍、对应一个人的岗位 → 岗位（role）；按请求交出一件产物、不做业务取舍、可以给两个以上岗位用 → 能力（capability）。**

「可以给两个以上岗位用」看的是**会不会被复用**，不看现在有几个岗位在用：只有一个岗位在用也可以是能力（假设例：只有 `meta` 岗位在用的 Shopify 拉数代码，照样可以做成能力）。调外部系统 API 的**拉数据**默认归能力（「默认」容得下既有例外：`ads.results/2` 今天由 `meta`、`qianchuan`、`tencent` 岗位交出，属于现有例外）；**写**外部系统的归属不在这一段定，按本节后文「能力对外部系统只读，除非声明了 `[apply.<目标>]`」和 12.9 的 `apply`办。

| | 岗位 role | 能力 capability |
| --- | --- | --- |
| 有什么 | 流程 BPMN、决策表 DMN、合约 | 决策表 DMN、合约；**没有**流程和状态机（什么时候调它，写在岗位的流程里） |
| 做什么决定 | 生意判断：停不停、花多少、什么算赢、下一批测什么 | 只做手艺判断；生意判断做成带默认值的参数，岗位可覆盖（12.5） |
| 检查 | 至少一条 `processes/*.bpmn`（P6）；覆盖值 `params/<能力短名>.yaml`、自己的参数 schema（P7） | 不许有 `machine/*.scxml`、`processes/*.bpmn`；要有 `params/<短名>.params-1.schema.json`（P6、P7） |

包在 `skill-pack.toml` 声明自己（P1：`short` 是 `packs.yaml` 里的名字，类别一致，不是 retired；模板 `templates/skill-pack.contracts.toml.tmpl`）：

```toml
[contracts]
kind = "capability"                 # role | capability
short = "asset"                     # contracts/packs.yaml 的短名
provides = ["handoff.batch/1", "offering/1"]   # 本包交出的合约，排序、不重复
accepts = ["ads.demand/1", "handoff.needs/1"]  # 本包收入的合约
```

**`contracts/packs.yaml`** 是包短名、类别、仓库、状态、`was`、`runs` 的**唯一出处**，定义 `contracts/packs-1.schema.json`，R1 用它验；`kind` 和 `repo` 的组对得上
（role 在 `ug/roles/`，capability 在 `ug/capabilities/`，base 在 `ug/base/` 或 `ug/core/`）。`status`：

| 值 | 什么时候 |
| --- | --- |
| `planned` | GitLab 上还没有这个仓，或仓是空的，或默认分支没有 `skill-pack.toml` |
| `active` | 默认分支上有 `skill-pack.toml`，`[contracts] short` 就是这个键 |
| `retired` | 不再开发：仓已归档或不在了。这一行留着当记录，短名不再用；任何合约、词表、`runs` 都不写它（R1、R4、R7）；短名是 retired 的包 P1 失败 |

合约里的 `:planned` 说的是**代码**（12.2），不是 `status`。登记表和 GitLab 对不对得上，由本仓库的 `tools/registry_check.py`（不进包）每天对照：R8 失败（状态和仓库对不上、
有内容的活仓没登记），R8、R9 报黄（active 包流水线失败、空仓没登记，反馈收件仓除外，它缺失或归档才报；包没依赖 `ug-protocol`、依赖的版本落后、还提交着协议拷贝）。能力条目可以有 `runs`：`{合约: 岗位短名}`，见 12.6「让能力跑」。

**内容能力放哪**。做内容的能力分三层，开新仓之前先对这张表：

| 层 | 放什么 | 位置 | 例子 |
| --- | --- | --- | --- |
| 制作工具 | 拍片、剪片、做图、改图，不管用不用 AI 生成 | `ug/capabilities/video/`、`ug/capabilities/image/` | `video`、`image-edit` |
| 内容形式 | 一种内容怎么组织、怎么画；可以是视频、图文或别的 | 默认只写一份配方，不建仓；要建仓时放 `ug/capabilities/content-types/` | 现在没有（`white-board` 已退役） |
| 平台要求 | 画幅、时长等 | 只是设置，不建仓；由渠道岗位声明（12.4） | 抖音、小红书 |

新的内容形式，现有制作工具做得出来的，只写配方；要有自己的画法、现有工具做不出来的，才建仓。

**包里还可以有的目录**：`evals/<名>/`（Agent 行为评测，检查器不查）；`schemas/<名>-<版本>.schema.json`，包的**内部文件格式**（只有本包写、本包读）：JSON Schema 2020-12，
`$schema` 第一个键，12.2 的关键字，每个属性有 `description`，可以写 `additionalProperties: false`，不写 `x-producer` / `x-consumers`，顶层 `x-` 只许 `x-rules`，名字不和合约重名（P12）。

**能力能留哪些数据**：(a) 能从输入重建的缓存（含从合约收进来的 `client.facts/1`）可以；(b) Agent 自己推出来、带出处、只追加的记录可以；(c) 人确认过的值和会随时间推进的状态**不可以**，
归岗位，岗位经 `client.facts/1` 交回。例外：`leads` 就是岗位 inbound 的数据库，线索的负责人、停在哪一步、销售填的结论由岗位给或读回，存在它里面。工具自己的人 id（如邮件工具的 `profile_id`）只留在客户主机的原始文件里、只用来连接，不进任何合约。
**能力对外部系统只读，除非声明了 `[apply.<目标>]`**：只有在 `skill-pack.toml` 里声明了 `[apply.<目标>]` 的能力才可以写外部系统，写法只有 `apply` 一个动词（12.9）；给终端客户发消息时，同意、退订、屏蔽一律以发送工具的名单为准；没有工具名单时「不要再联系」的记录归 outbound 岗位。

### 12.2 合约的写法

1. 首行写名字：`# <kind>/<版本>`；读者见到别的首行、不认识的版本就拒。
2. 读者忽略不认识的键：schema 不写 `additionalProperties: false`；交出方随时可以加可选键。
3. 破坏性改动是新版本（删键、改名、改含义或类型、加必填键）：新旧两版并写一个发布周期，再停旧的。合并基上已有的 schema 不改形状（`draft` 除外）。
4. 一份文件只写一次：同名不同字节拒绝。

删人是第 4 条的例外：一个包删一个人以后，它自己写的交换文件和它留下的原样拷贝里不许再有这个人的行。做法是原地改写；只有读者每份都读、按行里的时间定新旧的合约（`lead.verdict/1`），才可以整份删掉、其余行另写一份（按文件新旧取最新的合约这样做会让旧数据盖过新数据）。别人写的文件不动，由写它的包删：岗位对见过这个假名的每个包调 `forget`；包发现别人的文件里还有这个人时，在结果里列出来。

第一个键 `"$schema": "https://json-schema.org/draft/2020-12/schema"`（R1）；顶层 `type` 是 `object`，JSON 合约也可以是 `array`（R2）。关键字只许：`type`、`properties`、`required`、
`items`、`enum`、`const`、`pattern`、`minLength`、`maxLength`、`minItems`、`maxItems`、`minimum`、`maximum`、`exclusiveMinimum`、`minProperties`、`additionalProperties`（只作映射值的 schema 或 `true`）、
文件内 `$ref` / `$defs`、`anyOf`、`allOf`、`oneOf`、`if` / `then` / `else`；给人看的 `title`、`description`、`$id`、`$comment`、`format`、`examples`、`default`。
`x-` 键只在顶层：`x-contract`、`x-status`、`x-format`（`json` | `tsv`）、`x-producer`、`x-consumers`、`x-columns`（TSV）、`x-rules`（关键字说不出的跨字段规则）、`x-evidence`、
`x-file`、`x-row-key`（3.5）、`x-personal-data` / `x-personal-fields`、`x-label`（可选，一行中文短名，给人看，能力卡用，12.25）；`x-vocabulary` 哪层都可以。每个属性一句 `description`（R3）。每个合约带一个例子
`contracts/examples/<kind>-<版本>.example.json|tsv`，首行是标记，能过 schema（R5）。`x-rules` 里写得成代码的规则在 `tools/contract_rules.py`（包在运行时对自己写出的文件跑）。

**个人数据**。合约里最多只有「本装机内的假名」；能还原到人的东西（邮箱、电话、姓名、地址、工具自己的人 id）不进任何合约。根上必填 `x-personal-data`（R4）：
`none`（没有人，不写 `x-personal-fields`）或 `pseudonymous`（`x-personal-fields` 列出放假名的字段路径，排序；`x-rules` 有一句用反引号写出字段名并写到 installation）。
路径从根的 `properties` 起，`.` 连，`[]` 走进数组（`orders[].customer_key`）。任何一层都不许有 `email`、`phone`、`first_name`、`full_name`、`street_address`、`ip_address`、`customer_id`、
`user_id`、`profile_id` 这类名字的属性（封闭清单见 `contract_check.py` 的 `DIRECT_NAMES`）。明文例外：`handoff.batch/1` 的 `partner.handle`（达人公开的商业账号名）；`prospect.list/1` 和 `company.profile/1` 的 `ways_in[].value`（公司在自己官网上公布的公用邮箱和电话，如 info@、总机；看着像某个人的不算）。

状态 `x-status`：

| 值 | 意思 | 检查（R4） |
| --- | --- | --- |
| `in-use` | 两个包的代码已经在交换这个格式，schema 原样写下它 | 真实的交出方和收入方、`x-evidence` |
| `agreed` | 交出方的写法和至少一个收入方的读法逐字段对过 | 同上，`x-evidence` 写出对过的文件和行 |
| `draft` | 一边或两边还没有代码，或者对不上 | 可以不升版本直接改；收入方还没登记时 `x-consumers` 可以空 |
| `retired` | 没有任何包再读写它；schema 留着当记录，名字不再重用 | 两个列表都空；`$comment` 写哪个提交停的（`<仓>@<提交>`）；不许出现在任何清单里（P4） |

`x-producer` / `x-consumers` 写 `packs.yaml` 的短名，排序；不带后缀 = 这个包（或它接手的旧仓前身）的代码今天在读写；`<短名>:planned` = 今天没有代码读写。
能力那一方只有某个岗位流程的 `<ug:capability>` 调到它（12.6）才不带 `:planned`；例外是经 `pull` 读合约的能力（12.9）。交出方只剩归档能力的合约改 `retired`。
除 `retired` 外两个列表都不能空。停掉一个合约不删文件，改成 `retired`。

### 12.3 收/交清单（D7）

**一个能力被第二个岗位使用之前，它的收/交合约必须已经写在这里。** 检查（P2–P5）：清单里每个合约在协议的 `contracts/` 或本包 `contracts/` 里找得到（P2）；本包的合约只给本包用，
和共享的同名就是手拷（P3）；`provides` 的合约 `x-producer` 有本包，`accepts` 对 `x-consumers` 同理，`retired` 的不许列（P4）；反过来，schema 里不带 `:planned` 写着本包的，清单里必须有（P5）。
**岗位的 `uses`（P13，v0.8.0）**：岗位在 `[contracts]` 里写 `uses = [...]`，列出它流程里调用的能力短名：升序、每个一次、每个都是 `packs.yaml` 里的能力。这份清单和 `processes/*.bpmn` 里 `<ug:capability ref>` 的集合必须相同（12.6）：调了没列、列了没调都不过；不写等于空。宿主装这个岗位时据此一起装它用的能力。能力包不写 `uses`。
**岗位之间的配合是可选的。** 岗位不能把另一个岗位写成必需项。必需的只能是能力，`[requires]` 也遵循这条规则。

**岗位没有交接方时怎么做（P35）**。在收方的 `skill-pack.toml` 里按 `accepts` 的合约名写一条非空说明：

```toml
[contracts.without]
"buyer.insight/1" = "自己收集，结果标为未经证实"
```

交方是另一岗位时要写，规划中的交方也算。能力的 `runs` 登记了为这份合约跑流程的岗位时，该岗位也算交方。排除本岗位自身。`client.facts/1`、`spend.grant/1` 是多方共享的记录，不算岗位交接。收方自己交出一份由在役能力接收的在用请求合约，且结果是该能力交出的登记结果时，可省略该结果的说明。登记的请求及结果目前只有 `company.lookup/1` → `company.profile/1`。收方的 `uses` 已列出能独立交这份合约的在役能力时，也可省略。若能力依赖 `runs` 登记的另一岗位，仅列入 `uses` 仍须写说明。缺失或空白现在只报警告；改报错的版本另定：在役岗位都写好 `[contracts.without]` 之后。

`contracts/INDEX.md` 是生成的视图（`contract_check.py --write-index`，R6 守），列出每个岗位和能力以及其他岗位的交接。岗位之间的栏沿用上述交方归属和共享记录排除规则，每个方向超过 3 个对方岗位时只列数量。`retired` 的合约单列「已退役」。

### 12.4 平台规格归渠道（D5）

画幅、时长、文件大小、版位文字上限、AI 标识要求这类**平台规格**，以及平台的审核规则和广告政策，不住在能力里：由渠道岗位（meta、google……）用 `channels/1` 声明，能力收入它。
`policies` 每行一条规则：规则 id、市场、类目、宣称类型（`vocab/claim-types.jsonld` 的 notation）、原文、出处、日期、可信度；一种宣称类型最多拦到哪一层是词表的 `blockLevel`，规则行不重复写。

### 12.5 生意判断：能力包里带默认值的参数（D4）

停不停、花多少、什么算赢、多少转化算成熟——这些判断在能力包里做成带默认值的参数，岗位调用时可覆盖；停不停、加不加由岗位决定；动作经 `apply` 由声明了 `[apply.<目标>]` 的能力执行（12.9），底座不放生意阈值。岗位不替客户判内容对错。

- **定义**：每个能力包一份 `params/<短名>.params-1.schema.json`（模板 `templates/params.schema.json.tmpl`；能力包必有，`properties` 可以先空）。岗位自己的生意参数同样写在岗位仓 `params/<岗位短名>.params-1.schema.json`。

| 写在哪 | 写什么（P7） |
| --- | --- |
| 顶层 | `$schema` 2020-12；`$id` 以文件名结尾；`x-contract` 为 `<短名>.params/1`；`type: object`；`additionalProperties: false`（岗位把参数名写错就拒） |
| 属性名 | 参数名，`[a-z][a-z0-9_]*`；岗位覆盖时用这个名字 |
| `description`、`type`、`minimum` 等 | 这个判断是什么；值的类型和**这个量本身**的范围（12.2 的关键字），不写围着默认值划的「合理区间」 |
| `x-unit` / `kind` | 单位（UCUM：`d`、`%`、`[USD]`）；`kind: duration` 只标等待和期限（数值加时间单位，或 `type: string` 加 `format: duration`） |
| `x-default` | 只有一个值 `"core"`：默认值在 mcp-server 的模块里，只说有、不说是多少。依赖里要有 `ug-mcp-decl-*`；不在 `required` 里，不用写 `x-issue`，不同时写 `default` |
| `x-roles` / `x-where` / `x-issue` | 可以覆盖它的岗位短名（排序）；出处 `<仓>@<提交>:<文件>:<行>` 或 `new`；没有默认值时，岗位仓里要这个值的议题 URL |

- **默认值不公开**：公开的 params 文件随包装到客户主机上，所以默认值写在 `server/data/params.defaults.json`（参数名 → 值，12.22），不写在 `default` 里。
  核心搬到 mcp-server 的包，默认值在模块自己的 `params.defaults.json`，公开文件里写 `x-default: "core"`。
  例外是时长（BPMN 计时指的参数、`kind: duration` 的参数）：等待从行为上就看得出来，默认值可以留在公开文件。哪里都没有默认值 = 岗位必须给值：放进 `required`，写 `x-issue`。
  旧文件里还写着 `default` 的照旧认（P7）。
- **岗位的覆盖值**：岗位仓 `params/<能力短名>.yaml`，「参数名 → 值」的映射，用能力的 params schema 验（P7 查文件名是 `packs.yaml` 里的能力）。
  核心在 mcp-server 模块里的岗位（`skill-pack.toml` 有 `[core] modules`），要改模块默认值时写在 `params/<本岗位短名>.yaml`，同样是「参数名 → 值」。模块的 schema 不在包里，P7 只查形状；参数名和值由模块在调用时用自己的 `params.schema.json` 验，写错就拒。
- **回显**：能力交出按参数算出的结论时，合约里写明所用值和来源：`"params": {"stockout_days": {"value": 5, "source": "meta"}}`。来源是 `default` 时只写来源、不写值
  （`{"source": "default"}`），默认值就不会进交换文件。等所有调用方的引擎都支持只写来源的回显后，包才能移除合约里公开的默认值。
- **params 和代码数据的分界**：params 只放岗位可覆盖的生意判断（证据门槛也算）；岗位不许改的方法常数是能力仓的代码数据（YAML / JSON ＋ JSON Schema），核心算法用的放 `server/data/`。

### 12.6 流程里的能力调用与共用子流程（BPMN）

**能力调用**：岗位流程里读一个能力交出的合约、或把要货单交给它的步骤，在 task 的 `extensionElements` 里写一个标记（只作标注，§2）：

```xml
<serviceTask id="p6_F3" name="读素材架交来的商品卖点">
  <extensionElements>
    <ug:capability ref="asset" contract="handoff.inputs@1"/>
  </extensionElements>
</serviceTask>
```

- `ref` 是能力短名，`contract` 是 `<合约名>@<大版本>`。P8：合约在协议或本包的 `contracts/` 里；`ref` 是 `packs.yaml` 里的能力；能力在合约一侧、本包在另一侧（例外：别的岗位交给本岗位的合约，本岗位原样交给能力时，两者同在收方一侧，标记照挂，例如线索库收 `inquiries/1`）；标记只在 task / userTask / serviceTask 上。
- **能力交给能力**：同一步挂两个标记、同一份合约，先写交出的能力，再写收入的能力；这一步由用到结果的岗位调度，岗位自己可以不在合约的任何一侧（P8 算过）。只挂一半、分在两步、两个能力在同一侧，都不算。
- **让能力跑**：标记的可选属性 `mode`：`read`（默认）读能力已经交出的那份；`run` 这一步让能力跑、交出这份合约。一份常备产物只由一个岗位让它跑（一份文件只写一次），
  谁跑写在 `packs.yaml` 这个能力下的 `runs`：`{合约: 岗位短名}`（R1：合约的 `x-producer` 有这个能力，值是没退役的岗位）。P8：`run` 的 `ref` 是交出方，本包是 `runs` 登记的那个岗位。
- **让能力写**（`apply`，12.9）：`mode="apply"` 这一步，岗位把一份**它批准过的改动单**交给能力去写外部系统。P8：`ref` 是收入方（合约的 `x-consumers` 有这个能力），本包是这份合约的 `x-producer`（岗位交出、能力收入）。写外部系统的钱和风险判断仍在岗位（12.5 的判断仍在岗位，执行经 `apply`；12.4 不变）。
- **按库依赖的能力**：岗位在 `pyproject.toml` 里依赖能力的代码包、在自己进程里跑它的代码时，用到它的步骤标 `<ug:capability ref="crawler" mode="library"/>`，不写 `contract`，也不列进 `uses`（`uses` 是主机要另装的能力，库随岗位一起装）。
  P32 报黄：`[tool.uv.sources]` 里来源仓是 `packs.yaml` 某个能力的依赖，没有一步标到它。
- **交给核心的步骤**（`<ug:core>`，P33）：岗位包公开时，核心算法只在 `ug/base/mcp-server`（12.22）。流程里这一步把决定交给核心的哪支工具，用标记写出来：

  ```xml
  <serviceTask id="p3_F4" name="定下周预算">
    <extensionElements>
      <ug:core tool="budget_decide"/>
    </extensionElements>
  </serviceTask>
  ```

  - 只有一个属性 `tool`，值是工具名，匹配 `[a-z][a-z0-9_]*`；一步可以挂几个，同一个工具名不写两次；只在 task / userTask / serviceTask 上。**只写工具名，不写数字、公式、阈值或做法**——公开的流程只说「这一步交给核心的哪支工具」，做法和数字在 mcp-server 该模块的私有中文逻辑说明里。
  - P33 只查写法。工具名是不是真在 mcp-server 的 `tools.json` 里，检查器不核（核心不是协议的依赖，不为它联网或跨仓读），**由评审核对**：改流程的 MR 对着 mcp-server 的 `tools.json` 看一眼；改工具名的 mcp-server MR 搜一遍岗位仓里的标记。
- **自动开始的流程要有东西开它**（P31）：起点是定时（`timerEventDefinition`）或条件（`conditionalEventDefinition`）的流程，在 `host.json` 里要有自己的 `schedule` 触发，或者包里有定时任务（`tasks`，例如每十分钟醒一次的 `wake`）；两样都没有就报错。
  有定时任务时，它开不开这一条由包的代码决定，P31 看不到，由包的测试守。`host.json` 没列的流程还没有代码，不查。
- **编号不重复**（P34）：同一个 `.bpmn` 里每个 `id` 只出现一次，图形部分也算；重复就失败。重复的连线编号会让流程走错地方，画图时看不出来。
- **P9**：岗位 `accepts` 里由能力交出的每个合约，至少有一步带这个标记（`read`、`run` 都算，但只在能力把它交给本岗位时）——**岗位读别的包的东西，必须经过流程里看得见的一步**。
  例外：合约的 `x-producer` 里还有一个别的现役（不带 `:planned`、不是本岗位）岗位时，本岗位照岗位之间的交接读它，不要求标记，`uses` 也不用为它列出那些能力（v0.8.8：meta 只读 image-creative 写的 `shelf.delivery/1` 回执，不该因此装 image、video）。

**共用子流程**：几条流程共用的一段只画一次，自己一个 `<process>`，调用处用 BPMN 的 `callActivity`。P10：`calledElement` 是本包另一个 `<process id>`，不许调自己；跨包共用走合约，不用 `callActivity`。
`callActivity` 怎么执行（被调流程要可执行、数据怎么进出）以引擎的 `docs/bpmn-support.md` 为准。

### 12.7 依赖方向

代码：岗位 → 能力 → 底座，反过来不行；能力不读任何岗位或渠道的私有输出，只读登记过的合约。数据可以双向流动，但只走合约。合约文件只在一个客户主机的 hub 里流动。

**能力用另一个能力的库**：在 `skill-pack.toml` 的 `[deps.<短名>]` 声明 `dir`（拷贝目录，里面有 `VENDORED`）和 `commit`（40 位来源提交）；只 import 代码，不读对方的数据目录和交换文件；
拷贝原样不改；不许成环。P11：每个带 `VENDORED` 的目录都在 `[deps]` 里，`commit:` 一致，短名是 `packs.yaml` 里的能力、不是本包。协议拷贝 `protocol/` 不算这种拷贝。

### 12.8 文本匹配词表（正则）：代码数据，JSON＋JSON Schema

正则词表不进 DMN（FEEL 的 `matches()` 没有 `\b` 和前看）：是包里的代码数据，JSON 文件，形状 `schemas/pattern-list-1.schema.json`，`tools/pattern_check.py` 查。它不是合约。

- 文件：建议名 `<名>.patterns.json`，`$schema` 以 `pattern-list-1.schema.json` 结尾（检查器靠它找文件）；`description`；可选 `fields`（行自带的键各一句说明）；`patterns`：按代码试的顺序，
  每行 `id`（文件内唯一）、`pattern`、`flags`（`""` 或 `"i"`）、`examples`（至少一条，都要命中）、可选 `non_examples`（都不许命中）、`note`。
- 方言：ECMA-262 正则（`u` 标志）里 Python `re` 执行结果也一样的那部分；两边写法相同意思不同的（`\d`、`\w`、`\b`、`\s`、`.`、`$`、命名组、`i` 下的 İ ı），由 `pattern_check.to_python()` 加载时改写；
  不许后看、反向引用、行内标志、原子组、占有量词等（完整清单在 `pattern_check.py` 的文件头）。
- 检查（`pattern_check.py --pack-root .`）：L1 过 schema、L2 `id` 不重复且多出的键在 `fields`、L3 在方言里、L4 能编译、L5 例句命中、反例不命中。
- 代码怎么读：`pattern_check.load(路径)`（每行带编译好的 `rx`）或 `compile_pattern(pattern, flags)`；不直接 `re.compile(row["pattern"])`。

### 12.9 包的调用方式：五个公共动词和 `--json` 的输出

它消除的不一致：旧包每包一套动词名和输出形状，调用方只能照 README 猜。包的命令名不管，动词和输出管：

| 动词 | 做什么 | 成功时输出里必有 |
| --- | --- | --- |
| `export <合约>` | 交出一份合约文件，写到交换目录（3.5）或 `--out`；写之前按 schema 验 | `contract`、`files` |
| `import <合约> <文件>` | 收入一份合约文件：先按 schema 验，再存进本包的数据目录 | `contract`、`file` |
| `pull <来源>` | 从外部来源**只读地**拉数据，存进本包的数据目录 | `source`、`fetched` |
| `apply <改动单>` | 把岗位批准的改动单**写进**外部系统（只有声明了 `[apply.<目标>]` 的能力才有这个动词） | `target`、`plan_id`、`plan_sha256`、`dry_run`、`replayed`、`changes` |
| `doctor` | 自检，逐条列出 | `checks` |

- **输出**：加 `--json` 时 stdout 上只有一份 JSON 文档，失败也是；定义 `invocation/result-1.schema.json`，例子在 `invocation/examples/`。共有 `ok`、`verb`、`pack`；`ok: false` 时必有
  `code`（消息码，snake_case）、`error`（一句话）、`next`（能修好它的命令），可以有 `params`。读者忽略不认识的键。
  被拒的 `pull`（`ok: false`）不要求 `source`：调用方给了来源且符合 `^[a-z][a-z0-9_-]*$` 就原样带回；没给、或不符合格式（如命令行词 `--shop-url`），就不写 `source`，原值放进 `params`；不要填占位值（`unknown` 之类）；`source` 只在 `ok: true` 时必有。
- **退出码**：0 = `ok: true`；2 = 包认得的拒绝（`ok: false`，有 `code`）；1 = 别的。`doctor` 有一条没过就是 `code: doctor_failed`、退出码 2。
- **`pull` 的规矩**：只读；凭据只从本包自己的环境变量来，在 `skill-pack.toml` 的 `[pull.<来源>] env = [...]` 声明，不进命令行、输出、合约、日志，缺了就拒；`fetched` 列出每个文件的路径和 sha256；
  别的包要读拉来的数据走本包 `export` 的合约；关键值读不到就拒，不拿默认值顶替，给人看的地方写「没读到」不写 0；分页读到最后一页，读不完就拒。
- **`apply` 的规矩**：见 12.9.1。
- 经 `pull` 直接读别的包放下的合约文件的一方，照样在 `x-consumers` 里登记成正式收入方，`accepts` 里列它。
- **本包自己的动词**（P14）：五个之外、别的包或流程要调的动作（如拆配方的 `dissect`），包可以自己加，列进 `skill-pack.toml` 的 `[contracts] verbs = [...]`：升序、每个一次、只用小写字母、数字和 `-`，不许和公共动词重名。输出、退出码照本节；各自多带的键写在包的 README。
  公共动词能说清的事不另起名字：交合约仍只走 `export`，写外部系统仍只走 `apply`。
- **不算接口的**：给 Agent 用的只读查询（`compute …`、`show …`）包可以随时改；别的包要稳定地读，走 `export` 合约。

#### 12.9.1 `apply`：照批准过的改动单写外部系统

**改动单是动手之前先列好的一张清单**：改哪个对象、现在是多少、要改成多少。

1. 岗位列好改动单，先批准再动手：一般由人点卡片，不用等人点的几种见 12.9.2。批准的是这一份文件，改一个字就要重新批准。
2. 能力照单一条一条写，不加不减；没有批准就只演练，只说会改什么。
3. 每写一条就从外部系统读回来核对，最后报告哪几条写成了、哪几条没有。

改动单写的是还没做的事；广告平台上已经发生过的改动是历史记录，不是改动单。细则：

- 改动单是岗位交的一份合约文件，按 `plan_id` 和文件的 `sha256` 绑定：改过一个字就是另一份，要重新批准；能力不自己加、不自己改改动单里的任何一条。
- **默认只演练**（`dry_run: true`），只读外部系统、列出会改什么；要真写必须带 `--approved <sha256>`，名字统一不自己起：不带就是演练；带的值和改动单文件的 sha256 对不上就拒（`code: plan_not_approved`），不写。**能力只认 sha256，不认卡 id**：岗位用卡片批准时，卡归引擎（12.14），引擎在卡上记下这份文件的 sha256，调用能力时把它作为 `--approved` 的值传入；流程里 `mode="apply"` 的步骤从批准这份改动单的那张卡取 sha256，卡上没有就不调；例外只有 12.9.2 的几种。
- **同一个 `plan_id` 只写一次**：再来一次、sha256 也相同，不重写，输出 `replayed: true` 和第一次的结果；sha256 不同就拒（`code: plan_changed`），既不写也不当重放。
- **改动单最少字段**：顶层 `plan_id`（`replayed` 靠它）和 `target`（写到哪个外部系统；不是本包声明的 `[apply.<目标>]` 就拒，`code: unknown_target`）；`changes[]` 每条有 `id`、改的是哪个对象、`before`（写入时的前值，`stale` 靠它）以及要改成什么；字段名各合约自定，这几样必有。
- **写之前先查是否过期**：改动单里每条带写入时的前值，外部系统现在的值对不上就不写这一条，`status: stale`。
- **按顺序写，遇到第一条没写成的（`stale`、`failed` 或 `unverified`）就停**，后面的全标 `skipped`，不跳过去接着写。三份合约例外，见 12.9.3。
- **部分成功要列出来**：`changes[]` 每条有 `id`、`status`（演练时 `would_apply`、`stale`；真写时 `applied`、`stale`、`failed`、`unverified`、`skipped`）；`failed` 一定是没写成，写了但读回来对不上是 `unverified`（外部系统可能已经改了，按已写算，人去核）；演练遇到 `stale` 照样标出，演练整体 `ok: false`、`code: apply_partial` 不写；真写时 `stale`、`failed`、`unverified` 都算没写成功、触发后面全标 `skipped`；不是全部写成就是 `ok: false`、`code: apply_partial`，`next` 写怎么办；已写的不回滚、不悄悄重试。`media.placement/1` 例外，见 12.9.3。
- **写完回读**：`applied` 的每条要读回来核对，`after` 是读回来的值，不是发出去的值。发邮件和提交官网表单读不回来，见 12.9.3。
- **凭据两条路，二选一**：一是本包环境变量，在 `skill-pack.toml` 的 `[apply.<目标>] env = [...]` 声明，不进命令行、输出、合约、日志；二是平台连接器，令牌留在平台，本包拿不到。设了环境变量就直连，没设就走连接器；走的那条不通就拒，不换到另一条。连接器缺哪些写动作，README 写明，用前核对，缺了就拒、不发。两条都没有才算缺凭据，拒。
- **花钱的改动单要过包的金额检查**：钱的检查在包里，不在调用方；没过就拒，不写。
- 12.5 的判断仍在岗位（执行经 `apply`），12.4（平台规格归渠道）不变：能力只执行，不替岗位决定改什么。

#### 12.9.2 哪些改动单不用等人点卡片

只有下面三个岗位的，各有一条裁决：`meta`（R43）、`geo`（R40）、`amazon-execute`（R41）。别的岗位、别的外部系统要用，先另有裁决。做法都一样：岗位的程序把自己这份改动单的 sha256 作为 `--approved` 的值传入。能力那边不变：照样只认 sha256，过期、停下、回读、钱的检查一条不少。

- **Meta 广告的三种**（只给 `meta` 岗位的 `meta.changes/1`，依据裁决 R43）：改动单的 `basis.kind` 写是哪一种，一张单只有一种。能不能批由岗位的程序判断，不由模型说了算。下面说的「客户本人」，客户那边的人都算，不只一个人；谁能定哪件事，照岗位自己的裁决（例如提高每月上限只认超管）。
  - **客户点了编号，或自己说了要改什么**（`picked`）：客户本人在自己的对话里说的，就是批准那几条，不另外点卡片。程序从收到的原话里核对说话的人、时间和说的是哪几条，不靠 Agent 转述；对不上就不写。回编号的，只写给他看过的那几条，值照给他看的，不替他改；自己说的，只写他说到的，没说清的先问。给他看过以后账户变了、超过每月花费上限的不写，告诉客户为什么。同一条不写第二次。
  - **按客户事先同意的规则**（`rules`）：岗位自己定时跑的每一轮都能用（每小时那轮、大促期间那几次、早上那次）。要同时做到：
    - 客户先同意过规则：在一张卡上点，或本人在对话里说，包括「以后都这样」。记下规则文件的 sha256 和同意的时间，卡上点的记那张卡，对话里说的留下原话，核对办法同上一种。规则写明能改什么、每次和每天最多改多少、花费上限（写明按天还是按月、算哪些系列）。每次真写之前都重看一遍：读不到、没有同意的记录、规则文件的 sha256 和记下的对不上、或客户收回了，就不自批。
    - 规则改过一个字，要客户重新同意。改动是客户自己说的，那句话就是同意改的那一条，别的条不因此算同意过；岗位自己要改的，先问客户。
    - 改动单写明依据：顶层写规则文件的 sha256 和同意的时间（用到的几条规则不是同一时间同意的，写最晚的那个），`changes[]` 每条写按哪条规则改。
    - 整张单每一条都在规则内才自批。**按累计算**：本单全部条目，加上当天已经写成的和 `unverified` 的改动，自批的、人批的都算；花费上限看改完以后的总数，不看单条。读不到这些记录就不自批。超出规则的另写一张单，等客户批；互相依赖的几条（如从一个系列挪钱到另一个）不拆开，一起等。
    - 同一个广告账户同一时间只跑一轮，上一轮没结束就跳过这一轮。上次是 `unverified`、还没有人核过的对象不自批。
    - 自批的每一轮都给人看得到：改了什么、按哪条规则、结果如何；人能停掉后面的轮次。
  - **没答复的老客户照旧**（`kept`）：只给有两档可选之前就在投、到现在没选过的店，新客户不能用。规则文件只照现在的做法写，不多加一样，发给客户请他同意；没答复之前沿用上岗时点过的头，顶层写规则文件的 sha256；上岗点头是哪天，有记录才写，没有就不写，不许猜。除了「客户先同意过规则」这一点，上一种的几条全部照做。客户同意了改用 `rules`；说不同意，或选了档，就不再用 `kept`。他只改了其中一样，那句话只算同意那一样，其余仍是 `kept`。
- **不花钱的跟单动作自批**（只给 `geo` 岗位的 `media.order_action/1`，依据裁决 R40）：客户批准过的发稿单，之后的催稿（`urge`）和撤单（`withdraw`）由岗位的程序自批，不再等人点卡片。条件：整张单只有这两种动作；撤单只在客户叫停、或到期还没发出来时做；每一条都能对上一张客户批准过的 `media.placement/1`；一张订单一种动作只自批一次；每一次都记下来给人看得到。改稿（`correct`）、删稿（`remove`）和下单都要客户点过的卡。
- **亚马逊广告的两种自批**（只给 `amazon-execute` 岗位的 `amazon.changes/1`，依据裁决 R41）：改动都来自顾问岗位给客户看过的那份 `amazon.advice/1`，改动单的 `basis` 写它的 sha256，每条写它在那份单子上的 `line`。两种不写在同一张单里。
  - **按客户同意过的设置**（`basis.kind` 是 `rules`）：上面 Meta 广告「按客户事先同意的规则」的几条照做，有三处不同：只能在卡上同意，对话里说的不算，改了设置也要重新点卡；顶层写那张卡和规则文件的 sha256，不写同意的时间；触发是顾问交来新单子，不是定时跑。能力查钱时，卡上金额就是那张同意规则的卡上的花费上限。规则文件就是客户在卡上同意的那页设置，写明哪几类改动不用问、一天最多改多少、每月花费上限；每条写 `rule`。没打开的那几类、超出上限的，留给客户点。
  - **客户点了编号**（`basis.kind` 是 `picked`）：客户本人在自己的对话里写下单子的日期和编号（客户有多个站点时还有站点），就是批准那几条，不再发第二张卡。程序从收到的原话里核对说话的人、站点、日期和编号，不靠 Agent 转述；原话没写站点、而对得上的单子不止一份，就不写，请客户写明站点；客户点的是哪份单子，只写那份单子里那几条，值照单子，不替客户改；单子过期、账户现值变了、超过每月花费上限的不写，告诉客户为什么。同一条不写第二次。

#### 12.9.3 几份合约的例外

12.9.1 里写着「见 12.9.3」的三处，具体在这里。

- **一条没写成，照样写下一条**：`form.sends/1` 每条是另一家公司的网站，互不依赖，一条没写成照样写下一条。`site.edits/1` 的行也互不依赖，照此办；它还可以分几次写完同一张批准过的表：带 `--limit <n>` 只写还没试过的头 n 行，回话写上 `limit`，其余标 `skipped`、不算没写成；同一个 sha256 再来一次接着往下写，试过的行不重写、照旧报上次的结果，没有剩下的行才是 `replayed`。`media.order_action/1` 每条是一张互不依赖的订单，也照此写下一条（不带 `--limit`）。
- **结果没核对上，可以再提交一次**：`media.placement/1` 下单结果是 `unverified` 时，之后完整读到的订单列表里没有这篇稿在这家媒体的单，才可以用同一个 `plan_id`、同一个 sha256 再提交；列表读不完整、或分不清是不是这一单，就不提交，人去核。
- **写完读不回来**：发邮件没有可回读的对象（`mail.sends/1`）：服务器收下即 `applied`、`after` 是 `sent`；没回话或回话不明是 `unverified`。提交官网表单也一样（`form.sends/1`）：网站显示收到才算 `applied`，留下那一页作凭证。

### 12.14 岗位怎么被引擎跑 → 引擎文档

0.6.0 起本节只是指向：运行时只有 `agent-flow/engine`。哪些机制归引擎（人工门禁、卡片、写闸、调度、数据库、消息、doctor、反馈）、流程怎么标可执行、
步骤怎么注册、条件和计时怎么写、开始事件读哪些，都以引擎仓的 `docs/bpmn-support.md` 和 `docs/integration-guide.md` 为准。协议这边只剩一条：**花钱检查归业务包**，
会花钱的写入步骤，包写自己的写前闸。

### 12.15 问过的事实不再问

**Agent 只问没有确认记录的事实。** 确认记录就是 `client.facts/1` 的一条 entry（key、value、confirmed_by、confirmed_at、basis），人确认过的值归岗位（12.1 的 (c)）。

- **事实表**：岗位仓根目录的 `facts.yaml`（`schemas/facts-1.schema.json`）：每个事实的 key、一句话意思、值的形状、问它的 userTask（`asked_by`），
  或 `volunteered: true`（没有步骤去问、客户主动说了才记的）。引擎按它核对回答的形状。
- **一个 key 只有一个意思**：`client.facts/1` 登记过的 key，意思和形状只写在合约里，`facts.yaml` 不再写；要别的意思就换一个 key。没登记的 key 只能一个岗位用，两个岗位都要问就去登记，或者其中一个改名。
  `tools/registry_check.py` 每天比对各岗位的 `facts.yaml`（R10，先报黄）。意思相同、名字不同的查不出，评审时看。
- **谁问客户**：由各岗位经批准的流程定（步骤上的 `<ug:fact>` 和 `facts.yaml`）。先读 kb 合并好的那份，没有的才问；谁先走到那一步谁问。
- **意思和形状不许原地改**：变了就换新 key。改名或删 key 在 `migrations/<4 位序号>-<说明>.yaml`（`schemas/migration-1.schema.json`，引擎的 `facts migrate` 按它读）写 `from` / `to` / `why`；
  迁移只往前走，发过版的不改不删。
- **记录存在哪**：岗位数据目录里单独的 `facts.db`，和引擎的运行记录分开；表结构、写入和迁移归引擎；每次确认后导出一份 `client.facts/1` 到交换目录，能力从那里读。
- **能力要用的客户值**：过了这一次还算数的，从 `client.facts/1` 读；只管这一次的选择走动词参数，不记成确认过的值。
- **换包**：旧包自己写一次性导出，把同义的值写成一份 `client.facts/1` 文件（`producer` 写新岗位），直接交给新岗位的收件命令，不放交换目录；新岗位按合约收。导入器和旧名字只在旧包里。
- **按单个对象记的事实**：没登记的 key 可以带 `entity`（例如一条链接的阶段），`entity` 是什么写在 `facts.yaml` 的 `means` 里；登记过的 key 仍照合约，只有 `promo_window` 带。带 `entity` 的只管那一个对象，读的一方不能当成整个客户的值。

### 12.17 Agent 往回报 → 引擎

Agent 怎么往回报（`skill-pack.toml` 的 `[feedback]`：`repo` 写本包的 GitHub 发布地址，引擎不再读 `inbox`）归引擎管。kit 0.180.0 删了原来的 `feedback` 动词，目前由人或 Agent 按反馈模板开议题。自动上报见 agent-flow/engine#184。
议题模板 `templates/agent-feedback.md`，`vendor.py` 在包里没有时写一份；在引擎给出新的提交办法之前，由人或 Agent 照这份模板手开议题。
0.6.0 起协议不再检查这一段，规矩以引擎文档为准。

### 12.22 核心算法 `server/` 和调用口

**什么进 `server/`**：算分数、算预算、做决定的代码和存阈值的地方，连同它们的决策表、阈值和参数默认值（12.5）。读写、搬数据、拼消息的粘合不进。
提示词、配方和流程里写的做法也算要保护的内容。`server/` 里的代码不联网，要藏住生成用的提示词得由服务端自己调模型，那一步怎么做由 `ug/base/mcp-server` 定。

- **一个入口**：包里的代码只经适配器调核心：`core = server_call.connect(<包根>)`，`core.call("<工具名>", 参数)`；`server/` 以外不 import `server/` 里的东西、不写指进它的路径。
  本地还是远程只写在 `skill-pack.toml` 的 `[core]`：`mode = "local"`（默认）或 `"remote"` 加 `endpoint = "https://…"`。换成服务端只改这一处，调用方一行不改。
- **两种模式一样**：调用写法、结果形状、出错都一样；参数和结果本地也过一遍 JSON，并按 `tools.json` 的 `inputSchema` / `outputSchema` 验。出错一律抛 `CoreError`，`code` 是
  `config`（`[core]` 或 `tools.json` 不对、本地没有 `server/`）、`no_tool`、`bad_args`、`bad_result`、`failed`（工具自己出错，`detail` 是 `server_internal` 或服务端的码）、`transport`（只有远程：连不上、超时、HTTP 和 JSON-RPC 层的错）。
- **`tools.json`**（包根；`schemas/server-tools-1.schema.json`，形状是 MCP 的 Tool 加 `entry`）：`tools[].name`（`[a-z][a-z0-9_]*`，文件内唯一）、`title`、`description`（不写阈值、权重、规则名）、
  `inputSchema` / `outputSchema`（JSON Schema 2020-12，根 `type: object`，12.2 的关键字）、`annotations`（四个 MCP 提示：只读、不破坏、幂等、不联外）、`entry`（`server/` 下那支工具的文件）。
- **工具的形状**（应该）：粗粒度，一个决定、一个预算、一个分数一支工具；结果给决定、档位、动作，不给精确分数、权重和所用的阈值。业务上的「拒绝」「数据不够」是结果里的档位，不是错误。
- **`server/` 里的代码**：只用标准库和 `server/` 自己的模块（相对 import），不读环境变量、不连库、不联网、不起进程，JSON 进 JSON 出；有状态的写成「旧状态进、新状态出」，状态存在 `server/` 外面。

**适配器 `tools/server_call.py` 是过渡件**：新的调用口在 `ug/base/mcp-server`（包经 `ug-mcp-call`，`from ug_mcp_server import call as server_call`，做法见它的 `docs/migrating-a-pack.md`）。包改经它调核心时换 import；
搬完以后的某一版协议删掉它（CHANGELOG 会写）。在那之前它在这里照旧能用，接口不变。0.5.62–0.5.81 的 S1–S5 检查（`server_check.py`）0.6.0 删掉，各条规矩靠评审。

### 12.23 素材怎么走：客户知识库的 Asset Library 是中枢

原料和成品都从一个地方出发：客户知识库里的 **Asset Library**（一个独立的知识库，或知识库里的一个文件夹，都叫这个名字）。渠道岗位和创意岗位都不另存一份素材当出处；平台自己的素材库（Meta 的、Google 的）只是那个渠道的一份拷贝。

| 步 | 谁 | 做什么 | 走哪份合约 |
| --- | --- | --- | --- |
| 1 | 客户或客户的 Agent | 原图、原视频、自己做好的成品放进 Asset Library，按素材架的目录放（原料 `products/<商品>/raw/image`、`raw/video`，人工做的成品 `products/<商品>/finished/image|video/<创意>/`；全文在能力 `asset` 的 README「素材架怎么认」） | — |
| 2 | 能力 `kb` | 把 Asset Library 登记成根 `main`，每小时同步到本机的 `ASSET_SHELF_DIR`；往里写也只经过它 | 本机目录，布局一样 |
| 3 | 能力 `asset` | 读 `ASSET_SHELF_DIR`，认出原料和成品，分别交出去 | 原料 `handoff.originals/1`，成品 `handoff.batch/1` |
| 4 | 渠道岗位（meta，以后 google） | 缺创意就下单：哪个商品、几张、什么版位、什么时候要、给谁看（可选） | `ads.demand/1` |
| 5 | 创意岗位（`image-creative`） | 用第 3 步的原料照单做，成品写回 Asset Library 的 `products/<商品>/ads/<创意>/`，旁边的 `sources.json` 写用了哪张原料、答哪条需求（`request_id`） | 写 `kb.writes/1`，读回执 `kb.receipts/1`；`sources.json` 按 `shelf.delivery/1` |
| 6 | 创意岗位 | 少做了或一张没做出来：给下单方写一张没有 `creative` 的交付单，写少几张和原因；做齐了不用写 | `shelf.delivery/1`（交换目录） |
| 7 | 渠道岗位 | 取 `ready` 的成品投放；带 `request_id` 的就是自己下的单 | `handoff.batch/1` |

- **一个编号到底**：Asset Library 里的文件夹名就是创意编号（小写字母、数字、连字符，`kb` 只收这种），`handoff.batch/1` 里是同一个。
- **文件只有一条路**：成品只从 `handoff.batch/1` 拿，交付单不送文件。
- **店铺的商品图不算例外**：知识库的原图不够时 `asset` 会交店铺图（`origin: shop`）；要用它做创意，先经 `kb` 存进 Asset Library 的 `products/<商品>/raw/image/`，再照单做。
- **谁都能下单，做法不变**：创意岗位不认平台，尺寸和格式看需求单的 `slot`、`format` 和 `channels/1`。加一个渠道只是多一个写 `ads.demand/1` 的岗位，创意岗位和素材库不用改。
- **人工做的创意一样收，和创意岗位做的分得开**：人做的放 `finished/`，走第 1、2、3、7 步就能投，不用下单，也不用写 `sources.json`；创意岗位的写进 `ads/`，一定带 `sources.json`。程序只看有没有 `sources.json`（客户的库里早先由程序做的成品也在 `finished/`，都带着它）：`handoff.batch/1` 的 `source` 写 `client_made`（人工）或 `maker`（创意岗位，`maker` 一栏写是哪个）。创意岗位不改人工做的文件。

### 12.24 包不写死目录：位置由主机定

程序放在哪个目录、数据放在哪个目录，**由主机层定，协议不定**。协议只定一条规矩：**包不写死程序目录和数据目录**。

- **数据目录**：读 `host.json` 的 `data.env` 指定的环境变量，不写 `~/zylos/...` 这类路径。
- **自己的文件**（模板、词表、合约等随包带的）：从 `__file__` 推，不写绝对路径，也不写 `.claude/skills/<名>`。
- **zylos 主机上具体是哪两个目录**：程序 `~/zylos/.claude/skills/<安装名>/`，数据 `~/zylos/components/<安装名>/`。这两个由 zylos-core 定（`SKILLS_DIR`、`COMPONENTS_DIR`），协议不抄一份，以引擎接入指南第 12 节为准；zylos 改了，只改那里。
- 做法和 XDG、systemd 的 `StateDirectory=`、FHS 一致：平台定位置，用环境变量或约定交给程序。
- 检查器暂不加这一项（要加再开议题：包代码里出现写死的 `~/zylos/` 或 `.claude/skills` 就报）。

### 12.25 能力卡

它消除的不一致：每个能力「能做什么、要什么、交什么、谁在用」分散在清单、合约、README 和岗位流程里，负责人看不到一张能对照、能挑毛病的总表。

**卡是生成的，不手写、不提交**：`contract_check.py --card <能力仓>... --role <岗位仓>...` 打印 Markdown。要改卡上的话，改它的来源，再生成一次。在协议仓里照抄能跑：`python3 -I tools/contract_check.py --card <能力仓> --role <岗位仓>...`（要 PyYAML）；`--role` 给的每个文件夹必须是岗位仓本身（有 `processes/`），装着几个岗位仓的上级文件夹读不到步骤，工具会在 stderr 提醒。
每张卡六栏：

| 栏 | 从哪里来 |
| --- | --- |
| 能做什么 | `host.json` 的 `verbs`（`means` 一行一个动词，写中文）；库类能力另加 README 里首列叫「模块」或「名字」的两列表 |
| 输入 | `skill-pack.toml` 的 `accepts`（合约的 `x-label`、`x-producer`）、`[pull.<来源>]`、`params/` 的参数 |
| 必须先有什么 | `host.json` 的 `connections`、`[pull]` / `[apply]` 的 `env`、`card.needs` |
| 交出什么 | `skill-pack.toml` 的 `provides`（`x-label`、`x-consumers`） |
| 不做什么 | `card.not`；清单里没有 `tasks` 时另加一行「没有定时任务」。「写不写外部系统」推不准（有的包没声明 `[apply]` 也写），要写在 `card.not` 里 |
| 哪条岗位流程的哪一步在用 | `--role` 给的岗位仓里 `<ug:capability ref>` 的步骤；只在 `pyproject.toml` 里作库依赖、没有标记的，列一行说明看不出步骤 |

**`card`**（`host.json` 顶层，可选；定义 `schemas/host-card-1.schema.json`，P30 查；只有能力包能写）：

```json
"card": {"needs": ["店铺网址能公开访问 products.json"], "not": ["不决定哪条文案上广告"]}
```

两栏没写时，卡上写「还没写」，不留空。`host.json` 的其余字段归引擎。

**协议拥有的 `host.json` 字段怎么定义**：顶层字段 `<字段>` 只由 `schemas/host-<字段>-<大版本>.schema.json` 定义，随包装进 `ug_protocol/schemas/`，引擎从包锁定的 `ug-protocol` 里找到它来校验，`card` 就是这样。

- 文件名合 `host-([a-z][a-z0-9_]*)-([1-9][0-9]*)\.schema\.json`；不合的引擎不认，也不报错。
- 只用 12.2 的关键字；不用引擎 `agent-flow.host/1` 已有的字段名，也不和别的依赖包抢同一个字段。
- 不兼容的变更出新的大版本文件，引擎取锁定版本里最大的那个。

### 12.26 功能清单 `features.yml`

它消除的不一致：一个岗位「对客户做到了什么」，负责人想到的列在议题里（有的没落地），代码里有的散在 `host.json`、流程和测试里（没有客户视角），讲故事和做规划时只能每次手翻。两头对不上，也没人查。

**每个岗位仓根目录放一份 `features.yml`**（定义 `schemas/features-1.schema.json`，模板 `templates/features.yml.tmpl`；只在源仓，不随包发，主机 Agent 不读）。一条一个功能：

| 字段 | 谁写 | 是什么 |
| --- | --- | --- |
| `id` | 开发 Agent | `F` 加数字，本仓不重复，删了不再用；故事、议题引它 |
| `outcome` | 负责人写或认可 | 客户得到什么，一句客户的话，≤80 字，不写技术词 |
| `name` | 开发 Agent 起，负责人可改 | 几个字的短名，README 功能表用，≤16 字；可选 |
| `no_go` | 负责人 | 明确不做、容易被以为会做的，可选 |
| `group` | 负责人定类名，开发 Agent 填 | 归哪一类，类名本仓自己定、整份统一，人按类读；可选，P36 不查类名。按**客户关心什么**分（如「上岗」「管钱」「看成绩」「客户一句话」），不按什么时候跑分（那是 `steps` 的事）；一类至少 3 条，每条只放一类；不另加里程碑、优先级这类字段（看 `issues`） |
| `status` | 开发 Agent | `planned` 没做；`built` 主干上有、没发版；`shipped` 已发版 |
| `since`、`verbs`、`steps`、`tests`、`issues` | 开发 Agent | 证据：哪一版发的、哪个动词、哪条流程或哪一步、哪个测试、哪条议题 |
| `caps`、`core` | 开发 Agent | `caps` 列这条用到的能力短名；核心服务不是能力，要问它的写 `core: true`。可选，各写一行，不加说明文字 |
| `ran` | 开发 Agent | 真客户那里跑过没有：`{shops: 1, last: "2026-12-26", version: v0.26.2, record: "#1"}`，依次是几家店、最近哪天、当时的版本、记录在哪条议题或 MR。写版本是为了看得出跑过的是不是旧版。不写就是没有记录；只写有记录的，不推断，不写客户名。可选，写一行 |

顶层 `plumbing` 列 `host.json` 里不算功能的动词（自检、导出这类）；协议的公共动词（12.9）和引擎自带的动词不用列。

**P36 查（只查有没有、对不对得上，不查话说得准不准）**：
- 格式合 schema；`id` 不重复。
- 写到的动词在 `host.json`，步骤是 `processes/*.bpmn` 里的 process 或元素 id，测试文件在、写了函数名的函数在。
- `built`、`shipped` 至少一个动词或步骤、至少一个测试；`shipped` 的 `since` 在 `CHANGELOG.md` 里有那一版；`planned` 挂至少一条议题。
- 反过来：`host.json` 里本岗位自己的每个动词、每条流程，都有一条功能认领。
- 写了 `caps`：名字是本包声明了的（`skill-pack.toml` 的 `uses`，或 `pyproject.toml` 里当库用的能力）；`steps` 写到具体一步的，那一步标的 `<ug:capability>` 要在 `caps` 里。清单里只要有一条写了 `caps`，本包声明的每个能力都要有一条 `built` 或 `shipped` 的功能认领。
- `steps` 写到具体一步、那一步标了 `<ug:core>` 的，要写 `core: true`，写没写 `caps` 都查。写了 `core: true`：本包有 `[core]` 段。
- `steps` 只写到整条流程的，不知道是哪一步，只提醒：流程里标了某个能力，点到这条流程的功能却没有一条写它。这一项以后也不改报错。
- 写了 `ran`：`version` 在 `CHANGELOG.md` 里有、不早于 `since`，`last` 是日历上有的日子；没有 `since` 的不能写 `ran`。
- **查不出的**：代码用了某个能力，流程图没标、清单也没写，P36 不知道；`ran` 的记录里写没写这条功能，也不查。这两样靠评审对着代码和记录看。
- P36 现在只报警告。改报错的版本另定：发那一版之前先核一遍，还没有 `features.yml` 的岗位仓都补上了，再定。能力包不写（它有能力卡，12.25）。

**谁用它**：故事（ug/story）里的事实和「到哪了」只引功能编号、读这里的 `status`；对外的功能列表（应用商店、官网）只从 `shipped` 生成；README 的功能表可以由它生成。

## 0.6.0 删掉的节

原文在 `git show v0.5.81:docs/format-protocol.md`，每一版的理由在 CHANGELOG。

| 0.5.x 的节 | 内容 | 现在 |
| --- | --- | --- |
| 开头的版本记录 v0 → v0.2.0 | 历史 | CHANGELOG、git |
| §1 的 MADR、42010 行，`ssot/format_standards.tsv` | 标准登记 | 删；本文 §1 |
| §2.1、§2.4、§3–§3.4、§4、§5、§7、§9、§10、§11 的机器和平表行 | 唯一写者、平表、绑定表、C1–C9、迁移顺序、模板清单 | 删（旧写法）；SCXML 那一半随 `correspondence_check.py` 待定 |
| §2.2 元素白名单、`ssot/format_profile.tsv`、`ssot/profile.sch`、`ssot/xsd/`、§6 无网关分叉 | 流程和决策表的元素 | 引擎 `docs/bpmn-support.md` |
| §2.5 C9 的细则 | ug 只放引用的检查 | 本文 §2 的原则；引擎的可移植性检查按 `ssot/ug_extensions.json` 查 |
| 12.7 的 W1–W4 | 依赖方向的黄线 | 删；规则本身留在 12.7 |
| 12.10、12.11、12.12、12.13 | 能力仓文件可达（P13、P14）、文件挂步骤（P15、P16）、跨仓覆盖、不带历史债（L1–L10） | 删（治理、迁移） |
| 12.14 | 岗位怎么被引擎跑 | 引擎 `docs/bpmn-support.md`、`docs/integration-guide.md` |
| 12.15 的 L11–L13 | 事实表的检查 | 删；语义留在 12.15 |
| 12.16、12.20、12.21 | 泳道（P17、P19、P22）、流程图画法、流程地图（P25–P29） | 删（画法；流程页的生成器一起删了） |
| 12.17 的 P18 | 反馈的检查 | 引擎 |
| 12.18、12.19 | 包怎么装（P20）、流程外调用能力（P21，已搁置） | 引擎、kit 的文档；12.19 删 |
| 12.22 的 S1–S5、迁移步骤 | `server/` 的检查和各包怎么迁 | 删；规矩留在 12.22，适配器搬去 `ug/base/mcp-server` |
