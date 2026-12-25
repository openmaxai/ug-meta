---
description: 只读一家 Shopify 店铺，交出店铺事实（目录、订单、漏斗、分批、大促日历、库存、开户读数、接入状态）的合约文件。岗位流程调 shopify 能力时用。
# made by engines/host from host.json (python3 scripts/host.py generate): do not edit
name: "cap-shopify"
version: "0.7.5"
bin: {"openmax-shopify": "host/openmax-shopify"}
lifecycle: {"hooks": {"configure": "hooks/configure.js", "post-install": "hooks/post-install.js", "post-upgrade": "hooks/post-upgrade.js", "pre-upgrade": "hooks/pre-upgrade.js", "pre-uninstall": "hooks/pre-uninstall.js"}}
config: {"required": [{"name": "TO_OPERATOR", "description": "where operator (装这个包的人：定时拉数失败时告诉他) is told on this host: CHANNEL ENDPOINT, e.g. lark oc_xxx"}], "optional": [{"name": "SHOPIFY_CONN_APP", "description": "主机上 Shopify 连接的应用名；不设是 shopify-oauth。店铺令牌留在连接器那边", "sensitive": false}, {"name": "SHOPIFY_OPENMAX_CLI", "description": "OpenMax 连接器命令；不设用本机 openmax 技能的 conn.js", "sensitive": false}, {"name": "SHOPIFY_READ_CMD", "description": "另外指定的只读连接器命令；设了就用它，不设用本包自带的", "sensitive": false}, {"name": "SHOPIFY_SERVE", "description": "各国从哪些地点发货：SG=地点ID+地点ID;AU=地点ID。读不到配送范围、又有几个地点的店要设", "sensitive": false}]}
next-steps: "If zylos ran no hook (an install from a conversation): in the pack's folder run `node hooks/configure.js` with the config values as one JSON object on stdin, then `node hooks/post-install.js`. Then `python3 scripts/host.py status` lists what is still missing (connections, recipients, held tasks)."
---

# shopify：店铺事实

命令：`bin/openmax-shopify`。加 `--json` 得一份结果文档（`协议的 invocation/result-1.schema.json`）；退出码 0 成功，2 有名字的拒绝（看 `code` 和 `next`），1 是缺陷。

环境变量：`SHOPIFY_DATA_DIR`（本包数据目录，必填）、`SHOPIFY_SERVE`（各国从哪些地点发货，`SG=ID+ID;AU=ID`；读不到配送范围、又有几个地点的店必填，定时任务靠它）、`UG_HUB_DIR`（交换目录；没有就用 `--out`）。

连接店铺：本包自带连接程序，走主机 openmax 技能的连接器，只读。可选变量：`SHOPIFY_CONN_APP`（Shopify 连接的应用名，不设是 `shopify-oauth`）、`SHOPIFY_OPENMAX_CLI`（连接器命令不在默认位置时设，例如 `node /路径/conn.js`）、`SHOPIFY_READ_CMD`（设了就改用这条命令）。主机两样都没有时 `pull` 报 `conn_no_command`；定时任务带 `--scheduled`，只记警告，不算失败。

## 先读店铺

| 命令 | 读什么 |
| --- | --- |
| `pull shop [--days 60 \| --from 日 \| --all] [--no-catalog \| --no-orders] [--export 合约]` | 订单、商品、库存、地点、价格规则、配送范围。分批和客户第几单要先跑过一次 `--all`。超过 60 天要连接器有 `read_all_orders`，没有就别用更长的窗口（更早的日子会被当成没订单） |
| `pull funnel [--days 14 \| --from 日]` | 店铺漏斗（要 `read_reports` 权限）。警告 `funnel_unread`：这台主机的连接器没有这一读，漏斗就是不知道，不是没人来 |
| `pull connection` | 应用在店里现在有哪些权限 |
| `doctor` | 自检 |

`--export` 在这次读成功后把合约写进交换目录；一份拒绝不挡别的。`--no-orders` 只读商品和库存（销量沿用上次订单读数）。

主机定时（`host.json`）：每小时读商品和库存，交 `catalog/1`、`stock.verdict/1`；每天读应用权限（交 `shop.connection/1`）、订单和漏斗（交其余几份）。要看最新库存先看交换目录，不用另外 `pull`。

## 交出合约

| `export` | 请求里可以给什么 |
| --- | --- |
| `catalog/1` | `--market`、`--locations ID+ID`（网店从哪些地点发货）、`--serve 地区=ID+ID`（带图片地址 `image_url` / `image_urls`；能不能拿去投广告由岗位定） |
| `shop.orders/1` | `--from`、`--to`（`entry_product_id`：进店商品页的商品；空串是别的页，没这个键是读不到、或认不出是哪个商品，不要当成一回事） |
| `shop.funnel/1` | `--from`、`--to` |
| `shop.cohorts/1` | `--to` |
| `promo.calendar/1` | `--market`、`--window 市场,类型,起,止,名字`（人确认过的档期）、`--public-days 国家`（公共节日候选） |
| `stock.verdict/1` | `--geo`、`--product`、`--scope 选项=值`、`--key-values 选项=值,值`、`--locations`、`--serve` |
| `onboard.reads/1` | `--country`（不给就是账户级） |
| `shop.costs/1` | `--market`。店铺内部的进货成本：只用来算账，不写进广告、目录、公开页面或给顾客的回答 |
| `shop.connection/1` | 无。像素、转化接口、结账页事件读不到，写 `unread` 和原因，不当作没装 |

通用：`--out 文件`、`--param 名=值`（参数和默认值在 `params/shopify.params-1.schema.json`）。
收窄过的请求（日期段、某国、某地区、某商品、节日候选）只写到 `--out`，不进交换目录。
交换目录里同一天内容没变就不写新文件（结果里 `written: false`）。

## 不要做

- `stock.verdict/1` 的 `state` 按本包阈值参数算（`--param` 可覆盖）；停不停、恢复哪条广告仍由岗位定。
- 不要把节日候选当成客户在做的大促：先给人勾选，确认过的用 `--window` 传回来。
- 不要猜网店从哪些地点发货、哪些尺码是关键：问岗位要。
- 不要改 `raw/` 里的文件，不要让别的包读数据目录；要数据就 `export`。
- 本包不写店铺，也不读店面网页。
