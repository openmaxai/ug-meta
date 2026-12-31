# Changelog

能力包 measurement 的版本记录。版本号在 `VERSION`；每一版写一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.8.1] - 2026-12-31

Host action: 无。

### Fixed

- 发出去的文件里不再有公司内部的 Git 网址：反馈仓改写成 GitHub 上的 `zylos-ug/cap-measurement`，参数 schema 的 `$id` 只写文件名。有这些网址，把本包打进自己包里的岗位会被发布检查拒发（#19）。

### Changed

- 引擎升到 v0.12.0：命令和参数不变。`scripts/host.py` 出了没预料到的错误时不再打堆栈，只打一个 JSON，堆栈在数据目录的 `logs/host-errors.log`；去掉 `feedback-token`，`feedback` 不再从主机发送，回 `flow_host_feedback_unavailable`。

## [0.8.0] - 2026-12-31

Host action: 无。

### Changed

- `export customer.value/1 --market 国家或 all --break-even … --out 文件`：手里还没有 `shop.cohorts/1` 也算保本 ROAS，备注 `no_cohorts`；`as_of` 是算的当天，币种为空。原来整条命令拒绝。别的写法没有分批订单照旧拒绝（#16，ug/roles/paid-media/meta#56）。
- 协议升到 v0.9.42：`customer.value/1` 写明没有分批订单时 `as_of` 怎么填。

## [0.7.0] - 2026-12-31

Host action: 要用购买数对账的主机：①把这台主机交给运维登记（模块 `measurement`，岗位 `meta`），拿到这台安装的钥匙；②升级后在本包的文件夹里存钥匙（粘贴后回车，屏幕不显示）：`read -rs K; [ -n "$K" ] && printf %s "$K" | python3 scripts/host.py connections set UG_MCP_KEY_MEASUREMENT --stdin; unset K`；③`openmax-measurement doctor --json` 的 `warnings` 里不再有 `core_key_missing`。没有钥匙时只有 `export tracking.orders_check/1` 被拒，别的照常。

### Added

- `export tracking.orders_check/1 --inputs FILE`：岗位交来广告平台报的购买数（`tracking.purchases/1`），和交换目录里最新的店铺订单（`shop.orders/1`）对同样几天，交出多报、少报、对得上、单太少看不出或没法比，带两边的单数（ug/roles/paid-media/meta#124）。差得多不多由核心服务的 `measurement_check_shop_orders` 判，包里没有阈值；服务没答就拒绝，不写文件。
- `doctor` 多一项 `core`；没有钥匙时是提醒 `core_key_missing`，不算没过。

### Changed

- 协议和核心服务的版本见 `pyproject.toml`；第一次依赖 ug/base/mcp-server（`ug-mcp-call`、`ug-mcp-decl-measurement`）。

## [0.5.0] - 2026-12-25

Host action: 无。

### Added

- `export customer.value/1 --break-even … --products`：每款商品各自卖一件剩多少、保本 ROAS，读交换目录里最新的 `catalog/1` 和 `shop.costs/1`；没写货本的商品没有行，备注写几款；一款里漏算的规格也写几个（#12）。
- 声明发版要带哪些文件（`skill-pack.toml` 的 `[release]`），岗位才能把本包打进自己的包里（#13）。

## [0.4.0] - 2026-12-25

Host action: 升级前，主机要先把引擎升到 0.10.0（`host.json` 多了 `card`，旧引擎的 `doctor` 会报 manifest 提醒）。

### Added

- `export unit.economics/1 --inputs FILE (--out FILE | --hub DIR)`：按一份 `unit.inputs/1` 算每款的单件成本、保本价、单件利润、不利情景利润、进货价上限、每件最多能花的推广费和首批资金；缺什么写缺什么，不当 0（#11）。不读库、不留存。
- `doctor` 的 `protocol` 检查多查 `unit.inputs/1`、`unit.economics/1` 两份合约。

### Changed

- 引擎升到 v0.10.0、协议升到 v0.9.28（带单件账的两份合约）；`host.json` 的 `engine` 为 0.10.0（#9、#10、#11）。
- `host.json` 加能力卡的 `card.needs`、`card.not`（协议 12.25）：用之前要先有什么、不做什么。代码没有变（#10）。

## [0.3.1] - 2026-12-13

Host action: 已装 0.3.0 的主机要升到这一版：0.3.0 的安装包里缺安装钩子和引擎，定时不会跑。

### Fixed

- 安装包里补齐发版时生成的文件（`hooks/`、`scripts/`）。发版工具提交时照 `.gitignore` 把它们漏掉了；现在发出去的树不带 `.gitignore`（#8）。代码没有变。

## [0.3.0] - 2026-12-11

Host action: 升级后让主机重新登记定时任务（多了每小时的 `customer-value`），主机要装着跑定时的 `agent-flow` 组件、给 `UG_HUB_DIR`。交换目录里还没有 `shop.cohorts/1` 时第一次会失败并通知一次，shopify 交出后自己恢复。

### Added

- 定时 `customer-value`（每小时第 50 分）：收交换目录里最新的 `shop.cohorts/1`，算完交 `customer.value/1`（#7）。
- `export customer.value/1 --latest`：上面这条任务跑的命令。同一份分批订单已经交过就不写新文件，结果里的 `cohorts_not_new` 说明原因；交换目录里没有读得过的就拒绝、不交。

## [0.2.0] - 2026-12-11

Host action: 照常升级即可。安装包里带引擎和协议（`scripts/`），数据不动。

### Changed

- 引擎 v0.7.0、协议 v0.6.4 改成按包依赖（`pyproject.toml` + `uv.lock`），删掉 vendor 的 `protocol/` 拷贝（#7）。
- 代码从 `scripts/` 挪到 `measurement_lib/`，命令入口是 `bin/openmax-measurement`：`scripts/` 留给发版时装进来的依赖。
- `host.json` 写上 `engine`（引擎 0.5.0 起必填，原来没写，主机层读不了）。
- `doctor` 的 `protocol_copy` 检查换成 `protocol`（协议包里本包收、交的两份合约都读得到）。
- CI 用引擎的 `.locked` 和 `host release` 模板；`reach_check.py` 随协议 v0.6.0 去掉。

## [0.1.0] - 2026-12-09

Host action: none（首次安装不用配连接；它读的客户分批订单来自 shopify 能力的 `export shop.cohorts/1`）。

第一个带版本号、可由引擎主机层安装的版本。

### Added

- `import shop.cohorts/1`（meta 流程 5 p5_E21）。
- `export customer.value/1`（meta p5_E22、p7_G11）：按市场的回购、新客价值、回本线，带区间和 `thin`。
- `export customer.value/1 --break-even 市场:…`：保本 ROAS，逐步列出算式；没有历史的新市场也能交，不借别的市场的复购。
- `doctor`、`db migrate`；自有库 `measurement.db`（版本 1），比代码新的库拒绝。
- 根目录 `host.json`（`agent-flow.host/1`，安装名 `cap-measurement`，命令 `openmax-measurement`）。
- 协议拷贝 v0.5.40（能力档）。
