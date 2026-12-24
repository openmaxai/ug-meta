# Changelog

能力包 adcopy 的版本记录。版本号在 `VERSION`；每一版写一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.9.0] - 2026-12-24

Host action: 先装 cap-kb 0.6.0 或更新并开写开关；把 `ASSET_SHELF_DIR` 设成它同步下来的文件夹（和 cap-asset 用同一个），再登记 `operator` 收报警。没设时照旧，不多跑任务。库结构不变。

### Added

- 客户点过头的文案存在客户知识库里，每款商品一页「广告文案」，客户可以自己改；`products/_shared/` 那页给所有商品用。
- `export kb.writes/1 --page FILE`：改一页的写单。客户原文一字不改，只去掉开头的栏位名。
- `export adcopy.proposals/1 --agreed`：把各页读成一份整套，客户的在前；每小时跑一次。
- 市场词补了十几个国家的中文、英文名。

### Changed

- 协议 v0.9.24 → **v0.9.26**。

## [0.8.0] - 2026-12-24

Host action: 照常升级，不用改配置，库结构和命令都没变。升级后同一段广告文字可能多出几条 `advice`。

### Added

- 英、德、法、意短广告文字规则各加 4 行收益说法：保证或零风险回报（`_claim_return_guarantee`）、几个月回本（`_claim_payback`）、收入增长百分比（`_claim_revenue_growth`）、已证明的回报（`_claim_proven_return`）。不分品类，都是 `pending`，只出 `advice`，不拦，不是法律意见。只要一份回本测算表不算命中。
- 依据：CAP 守则第 3.7、20.7 条，UWG 第 5 条，指令 2006/114/EC 第 3 条，145/2007 号立法令第 3 条，Meta「Prohibited Commercial Practices」。

### Fixed

- 效率倍数（例如 “3 times more efficient”、“Dreifache Leistung”）现在由 `_claim_efficiency` 提醒。

## [0.7.2] - 2026-12-24

Host action: 照常升级，不用改配置，库结构不变。

### Changed

- 发出去的文件不再带内部地址，岗位打包本包时能过引擎新加的发布检查：参数 schema 的 `$id` 只写文件名，`[feedback] repo` 写本包的 GitHub 地址，去掉引擎不再读的 `inbox`。
- 引擎 v0.10.0 → **v0.12.0**，协议 v0.8.57 → **v0.9.24**。主机上的跑者组件仍是 0.10.0 起。

## [0.7.1] - 2026-12-23

Host action: 照常升级。

- 补 `[release].ship`，供 agent-flow/engine v0.12.0 组装岗位；不改运行时行为。

## [0.7.0] - 2026-12-22

Host action: 跑 `zylos upgrade cap-adcopy`。库结构和命令都没变。升级后 `export adcopy.findings/1 --text …` 也认 `--market DE --language de`、`--market FR --language fr`、`--market IT --language it`。

### Added

- 德国（德文）、法国（法文）、意大利（意大利文）的短广告文字规则，写在 `ssot/draft_rules.patterns.json`，每个市场 10 行，和英国同样几类；都是 `pending`（只出 `advice`，不拦，不是法律意见）。每行带读过的官方页面：
  - 德国：UWG 第 5、6 条，HWG 第 1、3 条（gesetze-im-internet.de）。
  - 法国：ANSM 关于医疗器械广告的一般规则和面向公众的规则（ansm.sante.fr）。
  - 意大利：145/2007 号立法令第 3、4 条（normattiva.it）。
  - 三国共用：医疗器械条例 (EU) 2017/745 第 7 条、指令 2006/114/EC 第 3、4 条（legislation.gov.uk 上的欧盟原文）、Meta 广告标准。
- 市场词：德国、法国、意大利的中文、英文和本国写法。

### Not written (no official text read)

- 法国消费法典（误导、比较广告）和公共卫生法典（医疗器械广告）的条文：官方网站不让程序读取。法国的能力宣称和比较只依据欧盟指令 2006/114/EC，医疗宣称依据 MDR 第 7 条和 ANSM 页面。
- 投放前要不要官方批准（例如意大利面向公众的医疗器械广告）不查：默认客户已经拿到相关批准，本包只看文字怎么写。
- 法国广告必须用法文（Toubon 法）没写成规则：法国投外文广告时结果是 `not_checked`，要人看。

## [0.6.0] - 2026-12-22

Host action: 跑 `zylos upgrade cap-adcopy`，主机要先升引擎主机层到 0.10.0（`host.json` 多了 `card`，旧版 `doctor` 会报提醒）。库结构没变。升级后：`export adcopy.proposals/1` 的 `unanswered` 多两种情况，调用方要认：原因码 `item_not_in_last_pull`（先 `pull storefront` 再 `export`）和 `category_unknown`（点名的 `category` 不是本包的品类编号）。英国短广告文字：用新命令 `export adcopy.findings/1 --text … --market GB --language en-GB --category …`（不用网店，见下）。

### Added

- 能力卡（协议 12.25）：`host.json` 加 `card.needs` 和 `card.not`（#17）。
- `export adcopy.proposals/1` 的 `unanswered` 新增原因码 `item_not_in_last_pull`：商品不在最近一次店铺拉取里、也没有写好的文案；带 `last_pull`（最近一次拉取的日期，从没拉过是 `null`）。商品在拉取里仍是 `no_accepted_text`。`export` 不联网。SKILL.md 写明看到它先 `pull storefront` 再 `export`（#19）。
- 英国（GB）规则，写在 `ssot/draft_rules.patterns.json`（`market: gb`、`language: en`），共 11 行，每行带 `law_ref` 和官方页面 `url`，都是 `pending`（只出 `advice`，不拦，不是法律意见）（#21）：
  - 医疗宣称：`gb_medical_restore_function`（让人重新走路、恢复行动能力）、`gb_medical_treat_claim`（治疗、预防、缓解病痛）。依据 CAP 守则 12.1、12.6、12.7（asa.org.uk）和医疗器械条例 2002 第 2 条「预期用途」（宣传材料也算）（legislation.gov.uk）。
  - Meta 健康政策：`gb_meta_health_implied`（问或暗示看广告的人行动不便、有某种病）。依据 Meta 广告标准「Privacy Violations and Personal Attributes」；问句不减轻。
  - 禁用词：`gb_banned_medical_cure`（cure，CAP 12.7）、`gb_banned_assured_effect`（一定有效、绝对安全、无副作用，CAP 12.9，只管助行设备）。
  - 要证据的宣称：`gb_claim_efficiency`（效率几成）、`gb_claim_zero_incidents`（零事故、百分之百）、`gb_claim_autonomy`（全自动、无人值守）、`gb_claim_superlative`（最高级）、`gb_claim_comparison_unnamed`（和没点名的对手比）、`gb_claim_clinical_approval`（临床证明、MHRA 批准、NHS 推荐）。依据 CAP 3.7、3.11、3.37 和第 3 节「比较」原则。
- 新动词用法 `export adcopy.findings/1 (--text TEXT | --text-file FILE) --market GB --language en-GB [--category C] [--draft ID]`：直接查一段短广告文字，不用网店、不 `import`、不碰库（#21）。结果里多 `findings`、`category`；没给品类时每行都读，带警告 `category_not_given`；没规则的市场或语言是 `not_checked`（`checked: false`），不是通过。
- 品类 `mobility_aid`（助行设备）、`industrial_equipment`（机器人 / 工业设备）；市场词 `GB`、`UK`、`United Kingdom`、`Great Britain`、`Britain`、`England` 都认作 `gb`。
- 规则行可选键 `category`（这行只管哪些品类）和 `question: "counts"`（问句不减轻）；`not_checked` 的说明里加了英国。

### Changed

- 引擎 v0.8.0 → v0.10.0，协议 v0.6.1 → v0.8.57；`host.json` 的 `engine` 写 0.10.0（#17）。生成的主机文件不变。
- `export adcopy.proposals/1` 读 `adcopy.request/1` 每条 ask 的 `category`，按它查违禁词行；不认识的编号只让这一条 ask 不答，原因码 `category_unknown`（#9，协议 v0.5.29）。
- 能力卡（协议 12.25）补了短广告文字和英国规则「等人确认」两条（#21）。

### Not written (no official text read)

- MHRA 自己关于医疗器械广告用语的指引：没找到页面，医疗宣称只依据 CAP 12 和医疗器械条例第 2 条。
- Meta 线索表单里问健康信息的规则：没读到原文，表单题目由 meta-leads 处理。
- 反不公平商业行为的法条（DMCC 法 2024 第 4 部分第 1 章）和 B2B 误导广告条例 2008：只读到 CAP 守则对它们的引述，没读法条原文。
- 机器人、自动化设备「自主」「零事故」这类说法的行业指引：没找到官方页面，这几行只依据 CAP 3.7、3.11 的一般要求。

## [0.5.0] - 2026-12-18

Host action: 跑 `zylos upgrade cap-adcopy`。库结构升到版本 3，升级前自动备份。升级后跑一次 `pull storefront`，商品才带类目。

### Added

- 类目资料 `ssot/category_profiles.json`（Shopify 一级类目）和 `ssot/category_claims.patterns.json`：卖点指什么、默认和不适用的角度、要依据的话、绝对不说的话。
- `pull storefront` 读商品类目（Storefront API，不用凭据）；`--category` 认类目代号和官方名；结果带 `categories`。

### Changed

- 九个公式分三组（说商品本身、说为什么需要、说为什么信和为什么现在），写法不再限于服装。
- `fabric`（面料触感）改为 `selling_point`（卖点），输入 `material`→`what`、`feel`→`quality`；旧 id 照样认，提案写新 id。

## [0.4.0] - 2026-12-17

Host action: 跑 `zylos upgrade cap-adcopy`。库结构升到版本 2，升级前自动备份。以前交过的候选文案没有公式，不再出提案，要用就按公式重新交。

### Added

- 九个文案公式 `ssot/formulas.json`，每个写明必须给的输入、可以从哪里来、怎么写、不许写什么。候选文案每条必填 `formula` 和 `facts`，缺输入就不出提案，`refused` 的 `why` 写明缺什么。
- 来自店铺页的输入逐字核对；文案里的数字、优惠、包邮退换必须在输入里；评价照原话引用；过了截止日不出。
- 词表 `ssot/backed_words.patterns.json`：内部词一律拦；「真实顾客」一类身份说法只有顾客评价能用。
- 提案带 `angle`（公式）、`source.facts`、`source.until`。

### Changed

- 客户给过的优惠写进 `offer` 公式的输入后，文案可以提案（等人批），不再一律拦。

## [0.3.0] - 2026-12-11

Host action: 跑 `zylos upgrade cap-adcopy`（装了 v0.2.x 的主机）；输出里没有 post-upgrade 的结果时，在安装目录里跑 `node hooks/post-upgrade.js`。主机最低 Python 3.11（引擎和协议声明的是 3.12，有 3.12 就用 3.12）。库结构没变（仍是版本 1）。

### Changed

- 引擎 v0.7.0（kit 0.180.0）和协议 v0.6.1 改按包依赖取（#14）：`pyproject.toml` + `uv.lock`，删掉 `scripts/kit/`、`scripts/engines/`、`protocol/` 三处拷贝。安装包仍带齐运行时（`scripts/kit/`、`scripts/engines/`、`scripts/ug_protocol/`），主机不用装任何包。
- `doctor` 的检查项 `protocol_copy` 改名 `protocol`：不再核拷贝指纹，只报协议版本。
- CI 用引擎 v0.7.0 的 `pack-locked`、`pack-host-release` 模板；协议 0.6.0 删掉了 `reach_check.py`，不再跑「每个文件都被岗位调到」这项检查。`release` 任务改为从当前提交构建发布物后在空环境里跑。
- `skill-pack.toml` 的 `[feedback]` 加 `inbox`，去掉 `[kit]`。

## [0.2.1] - 2026-12-11

Host action: 装了 v0.2.0 的主机跑 `zylos upgrade cap-adcopy`；输出里没有 post-upgrade 的结果时，在安装目录里跑 `node hooks/post-upgrade.js`。库结构没变（仍是版本 1）。

### Fixed

- 发布包带上 `bin/openmax-adcopy`、`hooks/`、`scripts/host.py`（#13）：`.gitignore` 不再忽略它们，发版工具原来按它丢掉了（agent-flow/kit#5）。

### Changed

- `scripts/kit/`、`scripts/engines/host/` 按引擎 v0.6.0 重新 vendor（kit 0.180.0）。
- `SKILL.md` 写 `dependencies: agent-flow`（引擎集成指南第 3 节）。

## [0.2.0] - 2026-12-10

Host action: 升级即可，库结构没变（仍是版本 1，主机层照旧跑 `db migrate`）。这一版起可以用 `zylos add zylos-ug/cap-adcopy` 装；装机清单要引擎主机层 0.5.0 以上。

### Added

- 长稿红线检查（#7，geo p4_D5、p7_G5）：`import adcopy.check/1`、`export adcopy.findings/1 --draft ID`。五条规则在 `ssot/draft_rules.patterns.json`（从 `geo-skill-pack@066d886f:ssot/draft_rules.tsv` 迁来，p09 四行按 geo 裁决 R5 不迁）。只查市场 CN 的中文稿；别的稿交出一条 `not_checked`，不当作没问题。
- 主机层（agent-flow/engine v0.5.0）：`scripts/kit/`、`scripts/engines/host/`，版本标签的流水线发到 `zylos-ug/cap-adcopy`；`host.json` 写 `engine`。

### Changed

- 协议拷贝换到 v0.5.78。`channels/1` 的新计数法 `utf8_bytes` 按 UTF-8 字节算。

## [0.1.0] - 2026-12-08

Host action: 首次安装：Python 3.11 以上，不用装依赖；把 `ADCOPY_DATA_DIR`（本包的库）和 `UG_HUB_DIR`（hub 根，合约文件在它下面的 `exchange/`）设进环境。以后每次升级后跑 `python3 scripts/adcopy.py db migrate --json`。

第一个带版本号、可安装的版本（#8）。

### Added

- `export adcopy.proposals/1`；`import adcopy.request/1`、`channels/1`、`handoff.batch/1`、`ads.results/2`；`pull storefront`。
- 违禁词和无依据宣称检查。
- `doctor --json`：在空的数据目录上返回 `ok: true`。
- 自有库（`adcopy.db`，库版本 1）和 `db migrate`：只加不删；结构升级前整库备份；重跑无副作用；比代码新的库拒绝（`db_newer`）。
- 根目录 `host.json`（`agent-flow.host/1`，安装名 `cap-adcopy`）。
- 协议拷贝 v0.5.39。
