# 图片制作（能力包 `image`）

系统 2 的**能力包**（协议第 12 节：按请求交出一件产物、只做手艺判断、给两个以上岗位用）。

现在有两块：从别家公开图片广告里学版式，交出 `image.recipe/1`；收需求单 `ads.demand/1`，把做好的图放上素材架，交出 `shelf.delivery/1`。还收要图单 `image.edit_order/1`，交出 `image.edit_result/1`：只画图（定妆照、出片要的静帧；在 `spend.grant/1` 授权内，报价 `spend.quote/1`，#11；按张付钱的通道还没有确认过的单价；视频网关出的短片取一帧，按客户账号的秒价付钱，#19）。改已有的图（抠底、换底、补尺寸、放产品、从 PDF 页取图、量像素）归能力 `image-edit`，单上有这类活时这里拒收，码 `job_not_done_here`（#27）。装机清单是 `host.json`，安装名 `cap-image`，版本记录在 `CHANGELOG.md`。
协议和引擎按包引用（`pyproject.toml` + `uv.lock`，不在本仓留拷贝）；开发规矩见 `AGENTS.md`，提交前 `make ci`。
读图、画图的库（OpenCV、RapidOCR、onnxruntime 等）和读参数 yaml 的 PyYAML 是运行时依赖：主机装包、升级时由引擎（v0.8.0 起）按安装包里的 `scripts/host-requirements.txt`（发版时从 `uv.lock` 生成）装进本包自己的环境，本包的命令在那个环境里跑；装不上时 `doctor` 不通过，修好网络后跑 `python3 scripts/host.py runtime` 补装。

## 怎么调

```sh
export IMAGE_DATA_DIR=/绝对路径                      # 本包自己的库和素材
python3 scripts/image.py import ads.demand/1 FILE      # 回答里列出还开着的图片需求
python3 scripts/image.py import ads.library/1 FILE
python3 scripts/image.py import channels/1 FILE
python3 scripts/image.py import ads.results/2 FILE
python3 scripts/image.py import creative.learnings/1 FILE
python3 scripts/image.py import image.edit_order/1 FILE [--picture 参考照片]
python3 scripts/image.py import spend.grant/1 FILE [--from 岗位]
python3 scripts/image.py export image.edit_result/1 --order 单号 [--from 岗位] --hub 交换目录   # 花钱的就是这一条
python3 scripts/image.py export spend.quote/1 --hub 交换目录
python3 scripts/image.py pull shelf --dir 成品目录
python3 scripts/image.py export image.recipe/1 --niche ID --hub 交换目录 [--params 岗位的params/image.yaml]
python3 scripts/image.py export shelf.delivery/1 --picture 4x5.jpg --picture 9x16.jpg --shelf 素材架目录 (--request ID | --product ID)
         [--words FILE] [--claims FILE] [--form 版式ID] [--maker NAME --source 原图] [--prefix IMG]
python3 scripts/image.py doctor
```

图放到 `<素材架>/finished/<商品>/<编号>/<尺寸>.<扩展名>`，旁边写 `sources.json`。同一组图永远同一个编号。`--words` 是 `{"<图片文件名>": [{"text": "…", "lang": "en"}]}`；不给就用读图器读，读到但没读准任何一段就整项不写并报 `text_unread`（不写不等于没字）；语言只从 `--words` 来。

`--json` 的输出照协议的 `invocation/result-1.schema.json`。没有收到带 `zones` 的 `channels/1` 时，`export` 以 `channels_missing` 拒绝（平台规格归渠道岗位，协议 12.4）。

## 用它的岗位

`meta`、`image-creative`（短名见协议的 `contracts/packs.yaml`；`image-creative` 的流程还在画）。调用写在岗位流程步骤的 `<ug:capability ref="image" …>` 上。

## 收/交清单与步骤

清单的唯一源是 `skill-pack.toml`；本表只说明每份合约由哪一步用。

| 合约 | 方向 | 调用它的岗位步骤 | 动词 |
| --- | --- | --- | --- |
| `image.recipe/1` | 交出 | meta `p2_B_supply` | `export image.recipe/1` |
| `ads.library/1` | 收入 | 还没有步骤向本能力交它 | `import ads.library/1` |
| `channels/1` | 收入 | meta `p2_B6` | `import channels/1` |
| `ads.results/2` | 收入 | meta `p5_E4` | `import ads.results/2` |
| `creative.learnings/1` | 收入 | meta `p4_D11`、`p5_E4` | `import creative.learnings/1` |
| `shelf.delivery/1` | 交出 | meta `p2_B8` | `export shelf.delivery/1`（`pull shelf` 读回版式用过哪些） |
| `ads.demand/1` | 收入 | meta `p2_B6`、`p4_D11` | `import ads.demand/1` |
| `image.edit_order/1` | 收入 | video-creative 下画图单 | `import image.edit_order/1` |
| `spend.grant/1` | 收入 | 同上 | `import spend.grant/1` |
| `image.edit_result/1` | 交出 | 同上 | `export image.edit_result/1` |
| `spend.quote/1` | 交出 | 同上 | `export spend.quote/1` |

## 文件在哪

| 文件 | 做什么 |
| --- | --- |
| `scripts/image.py` | 动词 |
| `scripts/lib/library.py`、`channels.py`、`feedback.py`、`demand.py` | 五个 `import` 和 `pull shelf` |
| `scripts/lib/delivery.py`、`pictures.py` | 上架、发编号、写交付说明 |
| `scripts/lib/reader.py`、`reader_worker.py`、`reader.json`、`chip.patterns.json` | 读图：量尺寸、颜色、文字块、底块；自己成品上的字。量出来的数存库，版式类由核心每次导出时算 |
| `scripts/lib/recipe.py`、`rank.py` | 读库、调核心、写出合约（`rank.py` 只读排序要的行） |
| `scripts/lib/core.py` | 调核心的唯一入口：`server_call.connect(包根)`，`call("<工具>", 参数)`（协议 12.22） |
| `tools.json` | 核心工具清单（公开的一面）：`reader_classify`、`library_take`、`image_recipe`、`form_rank` 各收什么、交什么 |
| `server/` | 核心算法（协议 12.22）：分版式类、定拆哪些参考广告、归成版式形式、按本账户结果排序、定哪张图画不画和用什么词、哪个授权付钱、静帧能不能用，连同它们用的阈值和参数默认值（`server/data/`）。只经 `scripts/lib/core.py` 调，包里别的代码不 import、不读它的文件 |
| `scripts/lib/orders.py` | 要图单和授权的收入、结果和报价的交出（文件写进交换目录，图放在结果旁边） |
| `scripts/lib/draw.py`、`providers.py`、`still_worker.py` | 画图和记钱：真人只交回本人照片、没授权不付钱、同一单同一条同一张只付一次、出图后检查。单价没人确认过的付费通道一次也不会调 |
| `scripts/lib/providers.py` | 付费供应商和价。`autodl-seedream-5-0-flash`：只用文字画没有人的空场景，0.12 元一张（autodl.art 的公开价目表）。`ark-seedream-5-5`：照着参考图画一张（火山方舟，一次调用；没有幂等键，答复丢了就算可能收过钱，不自动再发）。占额按这张单带几张图算，报价写最多要多少 |
| `scripts/lib/frames.py`、`frame_worker.py` | `cws-h3-frame`：让视频网关出 2 秒文生视频，取 0.8 秒那一帧裁成要的尺寸；单上带一张 `references` 时从这张图开始拍 5 秒、取 1.75 秒那一帧（拼图的边这时已经自然，产品还没走样；试拍定的数）；一张图的价 = 6 秒 × 网关 `usage` 里现读的秒价（网关按整秒收、一条最少收 6 秒；做完记它说的结算金额 `cost.amount_cny`，没说就按收费秒数 `cost.billed_s` 乘秒价，再没说就按占额记），没价就不付；失败、取消的不收。这张图记在的授权收回或过期了，同一请求号下还有付得起的授权就改记到那张上；没有就叫停：排队中的直接取消、不收钱，已经在做的只能请它停，可能照样做完、照样收钱。每次要的内容先写进 `$IMAGE_DATA_DIR/asked/` 再提交 |
| `scripts/lib/gateway.py` | 视频网关的客户端（地址 `VIDEO_GATEWAY_URL`、钥匙 `VIDEO_GATEWAY_KEY`，网关前面有 Cloudflare Access 门禁时再设 `VIDEO_GATEWAY_ACCESS_ID`、`VIDEO_GATEWAY_ACCESS_SECRET`；没设地址和钥匙就不报这一条，`doctor` 会提醒）。网关这时用不了或没做完，整单先不出结果，再跑同一条命令接着收，不重复付 |
| `scripts/lib/db.py`、`contracts.py`、`params.py`、`errors.py` | 自有库、合约读写、生意参数、拒绝 |
| `schemas/reader-1.schema.json` | `reader.json` 的定义（读图器量东西用的数；分类的数在 `server/data/classify.json`） |

从旧仓搬来的文件在文件头写着出处 `<仓>@<提交>:<文件>`；没写的是新写的。

## 数据归谁

- 本能力**自己的库**（SQLite `$IMAGE_DATA_DIR/image.db`）：表结构和迁移只由本包写，只加不删，升级前备份。
- 岗位和别的能力**不读本库**，只读本包 `export` 出来的合约文件；本包也不读任何岗位的库或私有输出，只 `import` 登记过的合约（协议 12.7 依赖方向）。
- 生意判断（花多少、停不停、什么算赢）不住在本包：做成参数，名字、说明、类型和量本身的范围写在 `params/image.params-1.schema.json`，岗位可在自己仓的 `params/image.yaml` 覆盖；默认值不公开，在核心里，由用到它的工具自己和岗位的覆盖值合并（协议 12.5、12.22）。

## 检查

```sh
make install-tools   # 在开发仓里，第一次
make ci              # 全部检查和测试；协议的合约检查是其中的 make verify-protocol
```
