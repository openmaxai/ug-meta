# 效果衡量（能力包 `measurement`）

ug 的**能力包**（协议第 12 节：按请求交出一件产物、只做手艺判断）。算一个新客值多少、回本线在哪、一单和每款商品保本要多少 ROAS、一款卖一件赚多少，广告平台报的购买数和店铺订单差得多不多；什么时候调它、拿结果做什么，写在岗位的流程里
（`<ug:capability ref="measurement" contract="<合约>@<大版本>"/>`；`ug/roles/paid-media/meta` 的流程调它，单件账给选品岗位用）。

## 文件

| 文件 | 是什么 |
| --- | --- |
| `skill-pack.toml` | 包声明和收/交清单（`[contracts]`）——**收/交合约以这里为准**，本页不抄表 |
| `SKILL.md` | 给 Agent 的动词索引、「数够不够判断」和「不要做」清单 |
| `bin/openmax-measurement`、`measurement_lib/` | `import shop.cohorts/1` / `export customer.value/1` / `export unit.economics/1` / `export tracking.orders_check/1` / `doctor` / `db migrate`（协议 12.9） |
| `host.json` 的 `tasks` | 每小时收最新 `shop.cohorts/1`、交 `customer.value/1`（做法见 SKILL.md「定时」） |\n| `tests/` | 合成店铺上跑每个动词，输出过合约 schema |
| `VERSION`、`CHANGELOG.md`、`host.json` | 发版和装机（协议 12.18）：安装名 `cap-measurement`，命令 `openmax-measurement` |
| `params/measurement.params-1.schema.json` | 生意参数定义（JSON Schema 2020-12，协议 12.5） |
| `pyproject.toml`、`uv.lock` | 引擎、协议和核心服务的入口按 git tag 做包依赖，本仓不放拷贝；改协议在协议仓改、打 tag，再升这里的 tag |
| `.gitlab-ci.yml` | `contract_check.py`、单元测试、版本号一致且打得出安装包 |

迁移范围（搬什么、不搬什么）见本仓 #3。

## 数据归谁

本包自己的库 `<MEASUREMENT_DATA_DIR>/measurement.db`：只存收进来的合约文件，只加不删，结构升级前备份。数字每次 `export` 时从最新一份算。单件账（`unit.economics/1`）和购买数对账（`tracking.orders_check/1`）只从请求文件和交换目录算，不进库。岗位和别的能力不读它，只读 `export` 出来的文件。

## 检查

```sh
uv sync --locked
uv run python "$(uv run python -c 'import ug_protocol; print(ug_protocol.TOOLS)')/contract_check.py" --pack-root .
uv run python -m unittest discover -s tests
```
