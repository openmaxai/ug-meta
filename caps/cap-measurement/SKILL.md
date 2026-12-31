---
dependencies: [agent-flow]
description: "Work out what a new customer is worth per market, the new-customer cost at which they pay back, and the break-even ROAS of an order and of each product (customer.value/1, from the shop's cohorts and its unit costs in shop.costs/1), or what one unit of a product earns at a price: cost, break-even price, profit, the room for ads and the first order's cash (unit.economics/1, from the unit.inputs/1 the caller gives), or whether the purchases an ad platform reports fit the shop's orders (tracking.orders_check/1, from the tracking.purchases/1 the caller gives). Use it when a role's process asks measurement for the payback line, the break-even, a product's unit economics or that check. Not for deciding budgets, targets, which ad wins, whether a product is worth selling, or anything that spends money or writes to a platform."
# made by engines/host from host.json (python3 scripts/host.py generate): do not edit
name: "cap-measurement"
version: "0.8.1"
bin: {"openmax-measurement": "host/openmax-measurement"}
lifecycle: {"hooks": {"configure": "hooks/configure.js", "post-install": "hooks/post-install.js", "post-upgrade": "hooks/post-upgrade.js", "pre-upgrade": "hooks/pre-upgrade.js", "pre-uninstall": "hooks/pre-uninstall.js"}}
config: {"required": [{"name": "TO_OPERATOR", "description": "where operator (装这个包的人：定时交新客价值失败时告诉他) is told on this host: CHANNEL ENDPOINT, e.g. lark oc_xxx"}], "optional": [{"name": "UG_MCP_KEY_MEASUREMENT", "description": "核心判断服务给这台安装的钥匙，ugmk_live_ 开头：没有它，不能拿广告平台报的购买数和店铺订单对，别的照常；向给你装包的人要，不要从别的机器拷", "sensitive": true}]}
next-steps: "If zylos ran no hook (an install from a conversation): in the pack's folder run `node hooks/configure.js` with the config values as one JSON object on stdin, then `node hooks/post-install.js`. Then `python3 scripts/host.py status` lists what is still missing (connections, recipients, held tasks)."
---

# measurement：新客价值、回本线、保本 ROAS、单件账和购买数对账

本包只做手艺：算数、说清数有多可靠。什么时候调它、拿回本线做什么，写在岗位的流程里。

命令：`openmax-measurement`（装在主机上时；仓里 `uv sync` 后直接跑 `uv run bin/openmax-measurement`）。加 `--json` 得一份结果文档（协议的 `invocation/result-1.schema.json`）；退出码 0 成功，2 有名字的拒绝（看 `code` 和 `next`），1 是缺陷。
环境变量：`MEASUREMENT_DATA_DIR`（本包数据目录，默认 `~/.ug/measurement`）、`UG_HUB_DIR`（交换目录；没有就用 `--hub` 或 `--out`）、`UG_MCP_KEY_MEASUREMENT`（核心服务给这台安装的钥匙，只有对购买数要；用 `python3 scripts/host.py connections set UG_MCP_KEY_MEASUREMENT --stdin` 存，不写进任何文件或对话）。

| 命令 | 做什么 |
| --- | --- |
| `import shop.cohorts/1 <文件>` | 收 shopify 交的客户分批订单 |
| `export customer.value/1` | 按手里最新的分批订单交出新客价值和回本线。可给：`--market 国家`（只写到 `--out`）、`--variable-cost-share 比例`、`--break-even …`、`--products`（见下）、`--param 名=值 --role 岗位`（参数在 `params/measurement.params-1.schema.json`） |
| `export unit.economics/1 --inputs 文件 --out 文件` | 按一份 `unit.inputs/1` 算单件账（见下）。`--out` 换成 `--hub 目录` 写进交换目录；不收别的选项 |
| `export tracking.orders_check/1 --inputs 文件` | 拿广告平台报的购买数（一份 `tracking.purchases/1`）和店铺订单对（见下）。`--hub 目录` 是读订单、写结论的交换目录；加 `--out` 换个地方写；不收别的选项 |
| `doctor`、`db migrate` | 自检；库结构升级（先备份） |

## 定时

`host.json` 的任务 `customer-value` 每小时第 50 分跑 `export customer.value/1 --latest`：收交换目录里最新的 `shop.cohorts/1`，算完用默认参数交 `customer.value/1`。每小时跑是为了账户时区和主机时区不同时，账户的周一 00:00 之前也已交到。

- 同一份分批订单已经交过：不写新文件，结果里有 `cohorts_not_new`。之后手工带 `--param`、`--variable-cost-share`、`--break-even` 交的那份在新的分批订单到来前保持是最新的；新订单一到，定时交的是默认参数、不带保本 ROAS 的一份。
- 交换目录里没有读得过的 `shop.cohorts/1`：拒绝（`cohorts_none` 或 `contract_invalid`），不交。
- 最新一份读不过、退用旧的：结果里有 `cohorts_unreadable`。

## 保本 ROAS

要哪个市场的，就给那个市场一单的账，八个值一个都不能少（金额用店铺币种，比例写成 0 到 1 以下的小数）：

```
export customer.value/1 --market XX --out 文件 --break-even XX:value=744,tax=0.2,tax_in_value=true,cogs_share=0.31,return_rate=0.11,shipping=90,fee_share=0.029,fee_fixed=2.35
```

`value` 一单在广告平台上记的金额；`tax` 税率，`tax_in_value` 这个金额含不含税；`cogs_share` 货本占不含税价；`return_rate` 退货率；`shipping` 每单运费；`fee_share`、`fee_fixed` 支付手续费的比例和每单固定费。

结果在这个市场的 `break_even`：`roas`、`left`（一单扣完剩多少）、逐步的 `steps`。只算首单、不算复购，所以没有历史的新市场也有（`payback_line` 是空的）。可以重复给多个市场；不加 `--market` 就和别的市场一起写。

店铺刚接上、手里还没有 `shop.cohorts/1` 时，给了 `--market` 和 `--out` 也能算：备注有 `no_cohorts`，`as_of` 是算的当天，币种为空，没有新客价值。整店一个数就写 `all`。`--products` 和不带 `--market` 的写法照旧要先有分批订单。

### 每款商品各自的保本

上面的命令再加 `--products`（交换目录用 `--hub` 或 `UG_HUB_DIR` 给）：读交换目录里 shopify 最新的 `catalog/1`（售价、卖出件数）和 `shop.costs/1`（单件货本），给这个市场的 `products`，一款一行：`group`、`value`（写了货本的各规格的均价，按卖出件数加权）、`left`（卖一件扣完剩多少）、`roas`（`left` 不大于 0 时没有这个数）。税、退货、运费、手续费用这个市场 `--break-even` 给的那几个值。

- 没有行的商品不是不赚钱，是算不了：看 `note_codes` 的 `products_no_cost`（店铺没写货本，或售价是 0）、`products_other_currency`（售价或货本不是店铺币种）、`products_no_group`（规格没说属于哪款），各带件数。转述时照这么说。
- 有行的商品也可能只算了一部分规格：`products_variants_no_cost` 的件数是这些款里没写货本（或售价是 0）、没算进去的规格数，转述保本倍数时一起说。
- 货本是今天的，不是老订单当时的。
- 目录或成本文件没有、或最新一份读不过：拒绝（`shop_file_none`、`contract_invalid`），不拿旧的顶。

## 读这份数够不够判断

- `is_line: false` 是按收入算的上界（货本知道得太少），不叫回本线，转述时照这么说。
- `thin: true` 看区间 `low`–`high`，别看中值；`interval: none_no_spread` 没有区间，不等于确定。
- `state: not_old_enough` 是还没有客户老到这个天数，不是零。
- 文档里没有的市场就是没发布：说没有，不拿别的市场或 `all` 顶。
- 复购和价值是观察值，不是广告带来的增量。
- 没有 `break_even` 就是没给账，或一单扣完不剩钱（`break_even_nothing_left`）：不要自己填一个。

## 单件账

一款卖一件赚多少。数全部来自请求文件（`unit.inputs/1`，首行 `# unit.inputs/1`），本包不读库、不留存，也不提供 `import`。

- 不知道的成本不写这一行，把它的种类列进 `expects`；进货价也一样（`expects` 里写 `purchase`）。没列进 `expects` 又没给的按没有这项成本算。
- 平台费比例二选一：本店结算实扣（`basis: settled`，券和退款已含在 `settle_ratio` 里，不能再给 `voucher`、`return_loss` 行，`expects` 里写了也算已知）或官方费率表（`published`）。
- 每款看 `status`：

| status | 意思 | 有什么数 |
| --- | --- | --- |
| `computed` | 算出来了 | 利润、利润率、保本价、平台拿走多少等；给了 `min_profit` 才有 `floor_price`、`ad_room`，给了 `stress`、`moq`、`creator` 才有对应的数 |
| `capped` | 只差进货价 | `cost_room`、`purchase_cap`（最多花多少钱进一件；没有余地时只有负的 `cost_room`）。要换币种就同时给 `purchase_currency`、`purchase_rate` |
| `incomplete` | 还缺别的，见 `missing` | 有售价时给 `cost_room`；成本齐、只缺售价或费率时给 `unit_cost`、`first_order_cash` |
| `invalid` | 这款的数不能用，见 `problem` | 见下 |

- `problem`：`rate_missing`（进货币种和店铺币种不同，没给 `purchase.rate`）；`counted_twice`（结算实扣的费率又给了券或退货损失）；`fees_too_high`（按这些比例，没有一个大于 0 的价能保本：比例合计到了 100%，或成本全是 0）；`check_failed`（保本价代回公式不为 0，把请求文件报回来）。一款 `invalid` 不影响别的款；整份读不过（不合格式、`id` 重复）拒绝 `contract_invalid`。
- `profit` 没扣推广费，转述时照说。`cost_room` 没扣平台费的情形：`missing` 里有 `fees`。
- 结果里的 `warnings`：`sample_fee_not_spread`（给了打样费没给起订量，打样费没算进成本）、`min_profit_not_taken`（没给 `min_profit`，`cost_room` 没扣它）。
- 金额四舍五入到 0.01，比例到 0.0001。
- 同一天同样的请求写进交换目录不重复写；不同的请求写到 `measurement-r02/` 起的新目录，读的人按 `request` 认是哪一份。

## 购买数对账

平台报的购买数和店铺订单差得多不多。岗位交平台的数、取哪几天、自己广告链接的标记；本包读交换目录里 shopify 最新的 `shop.orders/1` 数同样几天的单，差得多不多由核心服务判。不留存，也不提供 `import`。

| `state` | 意思 |
| --- | --- |
| `over_reported` | 平台报的比店里网店下的全部订单（`online` + `unplaced`）多出很多，多半是同一单记了两次 |
| `under_reported` | 平台报的比带着广告链接标记的订单（`tagged`）少很多，多半是漏记 |
| `fits` | 对得上 |
| `not_judged` | 单太少，看不出 |
| `not_compared` | 没比：`orders_missing` 没有店铺订单，`days_not_covered` 订单没盖住这几天 |

- `not_judged`、`not_compared` 都不等于对得上，转述时照说。
- 店里自己来的单不算平台漏记，所以自己来的单很多的店，平台多报一倍也可能还在全部订单以内，看不出来。
- `unplaced` 是分不清在哪里下的单，算进全部订单；转述多报时带上这个数。
- `tagged` 为空是没给链接标记，这时说不出少报。
- `shop_zone` 和 `zone` 不同时，头尾两天半夜前后的单可能算在不同的日子。
- 拒绝 `core_unavailable`：核心服务没答，没有结论、不写文件；照 `next` 做（存钥匙、请运维登记岗位，或过一会儿再跑），不要自己拿两个数下结论。

## 不要做

- `--variable-cost-share` 只传客户确认过的值（每单手续费、运费含退货来回、包材占售价的比例）；没确认就不传，不要估。
- 不要为了让数变成「回本线」或不再是 `thin` 去调低 `cost_coverage_min`、`value_min_events`：改这些由岗位决定。
- `--break-even` 的八个值只传客户确认过的或从店铺读到的；缺一个就不要这个数，不要估。
- 不要凭购买数对账自己停广告、改预算或改店铺的设置：怎么办由岗位的流程定。
- 不要凭回本线自己改预算、目标或停投。
- 不要改数据目录里的库，不要让别的包读它；要数据就 `export`。
