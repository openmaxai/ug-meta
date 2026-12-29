# Changelog

能力包 shopify 的版本记录。版本号在 `VERSION`；每一版写一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.7.5] - 2026-12-24

Host action: 想不再依赖旧店铺包的主机：用 `python3 scripts/host.py connections set SHOPIFY_READ_CMD ""`（或从环境里删掉它）清掉 `SHOPIFY_READ_CMD`；连接的应用名不是 `shopify-oauth` 时（例如旧包设过别的 `SHOP_CONN_APP`）设 `SHOPIFY_CONN_APP`；连接器命令不在 openmax 技能默认位置时设 `SHOPIFY_OPENMAX_CLI`；然后跑 `openmax-shopify doctor`，`read_command` 应是 `the pack's own connector`，再跑一次 `openmax-shopify pull shop` 确认读得到，之后才卸旧包。不做这一步的主机照旧，不用改。

### Added

- 本包自带连接程序：没设 `SHOPIFY_READ_CMD` 时直接调主机 openmax 技能的连接器，不再需要别的包里的文件（#13）。
- `pull --scheduled`（`host.json` 的定时任务带它）：从没读过店铺、也没设过连接命令的主机以警告结束；读到过店铺的主机后来找不到连接器，或者命令写错，照旧报错。

### Changed

- `SHOPIFY_READ_CMD` 改为可选；定时任务不再 `requires` 它。

## [0.7.4] - 2026-12-24

Host action: 主机要先把引擎的跑者组件 `agent-flow` 升到 0.10.0 或更新（`host.json` 多了 `card`，旧引擎的 `doctor` 会报 manifest 提醒），再升本包。命令和数据都不变，不用重新 generate。

### Changed

- 发出去的文件不再带内部地址，岗位打包本包时能过引擎新加的发布检查（#17）：参数 schema 的 `$id` 只写文件名，`[feedback] repo` 写本包的 GitHub 地址。
- 引擎升到 v0.12.0，协议升到 v0.9.25（#14、#15、#17）；`host.json` 的 `engine` 改 0.10.0。

### Added

- `host.json` 加 `card`（`needs`、`not`），补齐能力卡（协议 12.25）里别处推不出来的两栏（#15）。

### Fixed

- 主机的连接器没有读漏斗的动作时，`pull funnel` 带警告 `funnel_unread` 正常结束，`pull-funnel` 不再每晚报一次错（#11）。读到过漏斗的主机再读不到，照旧报错。

## [0.7.3] - 2026-12-23

Host action: 照常升级。

- 补 `[release].ship`，供 agent-flow/engine v0.12.0 组装岗位；不改运行时行为。

## [0.7.2] - 2026-12-13

Host action: 照常升级。店铺有几个发货地点、连接器又读不到配送范围的（`stock-hourly` 报 `locations_needed`），升级后在主机上设一次 `SHOPIFY_SERVE`，例如 `SG=地点ID+地点ID;AU=地点ID`；地点 ID 在报错的 `known` 里。其他店铺不用设。

### Fixed

- 定时任务能知道各国从哪些地点发货（#10）：请求里没给 `--serve` 时用 `SHOPIFY_SERVE`。以前这类店铺每小时都停在 `locations_needed`。没给 `--locations` 时，网店的发货地点就是它写到的那些。

## [0.7.1] - 2026-12-13

Host action: 已装 0.7.0 的主机要升到这一版：0.7.0 的安装包里缺命令和安装钩子，装上也用不了。

### Fixed

- 安装包里补齐发版时生成的命令和钩子（`host/`、`hooks/`、`scripts/host.py`）。发版工具提交时照 `.gitignore` 把它们漏掉了；现在发出去的树不带 `.gitignore`。代码没有变。

## [0.7.0] - 2026-12-12

Host action: 照常升级即可。缓存库自己重建；升级前读到的订单没有这一项，每天的读数重读最近 60 天后补上，更早的要 `pull shop --all`。

### Added

- `shop.orders/1` 每单带 `entry_product_id`（#7）：进店落地页对应商品的店内 id；不是商品页写空串；读不到落地页、或页上的商品现在店里没有（删了、改过 handle）就不写。

### Changed

- 缓存库结构 5。

## [0.6.0] - 2026-12-12

Host action: 照常升级即可；每天的 `pull-shop` 任务多交一份 `shop.costs/1`，让主机重新登记定时任务。缓存库不用动。

### Added

- 交出 `shop.costs/1`（#6，ug/base/protocol#164）：每个 SKU 的单件进货成本，和 `catalog/1` 同名对接；店里没填的不写行。店铺内部数，不进 `catalog/1`。

### Changed

- 协议 v0.6.3 → v0.6.8。

## [0.5.0] - 2026-12-12

Host action: 升级后让主机重新登记定时任务（多了每天的 `pull-connection`）。主机连接器要放行 `shopify-access-scopes/list`（`GET /admin/oauth/access_scopes.json`）；放行之前 `shop.connection/1` 的权限一项写 `unread`。缓存库自己重建。

### Added

- 交出 `shop.connection/1`（#6）：`pull connection` 只读应用权限；像素、转化接口、结账页事件没找到可读的接口，写 `unread` 和原因。定时 `pull-connection` 每天 01:50。
- 参数 `stock_unavailable_share_max`（0.5）、`stock_unavailable_share_resume`（0.3）、`stock_pause_on_key_out`（true），默认值照旧线（#6）。

### Changed

- `stock.verdict/1` 每个商品多 `state`、`reason`，`rules` 写明用的阈值和来源（`default`，请求里给过的是 `shop`）；`summary` 多四个计数。覆盖成 resume 大于 max 会拒绝（`param_invalid`）。
- 缓存库结构 3（多一张连接表）。

## [0.4.0] - 2026-12-11

Host action: 升级后让主机重新登记定时任务（多了每小时的 `stock-hourly`）；主机要给 `UG_HUB_DIR`。从没跑过 `openmax-shopify pull shop --all` 的安装跑一次，否则每天的任务交不出 `shop.cohorts/1`。

### Added

- 定时 `stock-hourly`（每小时第 20 分）：只读商品和库存、不读订单，读完交 `catalog/1`、`stock.verdict/1`（#8）。
- `pull shop --no-orders`；`pull shop` / `pull funnel` 的 `--export <合约>`：读成功才交，一份拒绝不挡别的。
- 每天的两条定时读完交出其余五份合约。

### Changed

- 交换目录里同一天内容没变（只有读取、写出时刻不同）就不再写 `-rNN`；新的一天照写一份。
- 只读商品库存的读数放在数据目录的 `now.json`，下一次覆盖，不进 `raw/`。

## [0.3.0] - 2026-12-11

Host action: 照常升级即可。安装包里带引擎和协议（`scripts/`），数据不动。

### Changed

- 引擎 v0.7.0、协议 v0.6.3 改成按包依赖（`pyproject.toml` + `uv.lock`），删掉 vendor 的 `protocol/` 拷贝（#8）。
- `host.json` 写上 `engine`（引擎 0.5.0 起必填，原来没写，主机层读不了）。
- `doctor` 的 `protocol_copy` 检查换成 `protocol`（协议包里本包交的七份合约都读得到）。
- CI 用引擎的 `.locked` 和 `host release` 模板；`reach_check.py` 随协议 v0.6.0 去掉。

## [0.2.0] - 2026-12-10

Host action: 升级后跑一次 `openmax-shopify pull shop`（或等下一次定时拉数）：旧读数里没有图片，在那之前 `catalog/1` 不带图。缓存库自己重建。

### Added

- `catalog/1` 每行带 `image_url`（变体自己的图，没有就用商品第一张）和 `image_urls`（商品的其余图，按店里顺序，不含只属于别的变体的图）；店里没图就不写这两个键。权限不变（`read_products`）。

### Changed

- 重新 vendor 协议 v0.5.73。缓存库结构 2（多一张图片表），旧库自动从 `raw/` 重建。

## [0.1.0] - 2026-12-08

Host action: 首次安装：把 `SHOPIFY_READ_CMD`（主机的只读连接器命令）设进环境，然后跑一次 `openmax-shopify pull shop --all`（分批和客户第几单要全部历史；超过 60 天要连接器有 `read_all_orders`）。以后升级不用做事。

第一个带版本号、可由引擎主机层安装的版本（#4）。

### Added

- `export` 交出 7 份合约：`catalog/1`、`onboard.reads/1`、`promo.calendar/1`、`shop.cohorts/1`、`shop.funnel/1`、`shop.orders/1`、`stock.verdict/1`；`pull shop` / `pull funnel`；`doctor`。
- 根目录 `host.json`（`agent-flow.host/1`，安装名 `cap-shopify`），带每天一次的拉数任务。
- 缓存库 `shopify.db`：旧结构删掉从 `raw/` 重建，没有迁移；比代码新的库拒绝（`schema_too_new`）。
- `doctor` 在新装机上退 0；连接器没配、店铺还没读过是警告。
