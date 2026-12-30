# Changelog

能力包 asset 的版本记录。版本号在 `VERSION`；每一版写一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.6.0] - 2026-12-28

Host action: 照常升级，升级时库从版本 3 迁到 4（只加一张表，先备份）。每小时的任务多交一份 `handoff.ideas/1`；没有点子时交一份空清单。

### Added

- 交出 `handoff.ideas/1`：素材架上「点子」（或 `ideas/`）文件夹里客户自己的点子，一个子文件夹一个，带客户原话和参考图；客户在知识库里写的页面也读。文件夹拿掉就标 `withdrawn`。

### Changed

- 「点子」和 `ideas/` 里的图不再报「说不清哪个商品」，也不进 `handoff.batch/1` 的 `findings`。

## [0.5.9] - 2026-12-25

Host action: 升级后看一次 `pull shelf` 的 `warnings`，有 `shelf_product_name` 的照提示改文件夹名。

### Added

- `pull shelf` 遇到做图方不认的商品文件夹名（中文、空格、大写）时给出 `shelf_product_name`，说明怎么改。以前清单照样标可用，做图时却说缺照片。

### Fixed

- `items.json` 里有一项没写 `item_id`，或整体写法不对，回 `items_invalid` 并说明是第几项。以前直接报错退出。

## [0.5.8] - 2026-12-24

Host action: 主机先升引擎到 0.10.0（认识 `host.json` 的 `card` 字段），再升本包，库版本没变（3）。升级后每小时的任务改在第 20 分跑；重新 `pull shelf` 再交一次 `handoff.batch/1`；文件名里尺寸不在末尾的散放成品，创意号会变（例如 `a_feed_4x5` 变成 `a_feed`）。

### Changed

- 每小时读素材架的任务从第 40 分改到第 20 分：素材当小时就能被投放那一轮读到。
- 引擎从 0.8.0 升到 0.12.0，协议从 0.8.49 升到 0.9.24。
- `host.json` 加能力卡 `card`（`needs`、`not`），写明用之前要先有什么、不做什么。
- 发出去的文件里不再带内部地址；`skill-pack.toml` 写明发版带哪些文件。

### Fixed

- 做图方写的叠字属性（`text_position`、`text_backing`、`text_tone`）原样带到 `handoff.batch/1`。以前整条创意被挡下（`attrs_invalid`）。
- 直接放的成品，文件名里的尺寸写在哪里都认：`a_feed_4x5_1080x1350` 和 `a_story_9x16_1080x1920` 是同一个创意，以前是两个。
- 交付单写 `replaces` 时，被替掉的那条不再往下交。以前两条都交。
- `verbatim_of` 原样带到 `handoff.batch/1`，照单复刻的片子里生成人物的话按客户的话算。以前整条被挡下。
- 认 `no_shelf_source: true`：没用素材架原图做的片子不再被当成没有声明。

## [0.5.7] - 2026-12-23

Host action: 照常升级。

- 补 `[release].ship`，供 agent-flow/engine v0.12.0 组装岗位；不改运行时行为。

## [0.5.6] - 2026-12-21

Host action: 照常升级，库版本没变（3）。主机要能连上店铺的图片网址（https）；升级后重新交一次 `handoff.originals/1`，第一次会把用到的店铺照片下载到数据目录的 `shop_images/`，之后不再重复下载。

### Fixed

- 只有店铺照片的商品，`handoff.originals/1` 不再只给网址：用到的店铺照片由 asset 下载，和素材架照片一样放在交接文件旁边的 `originals/`，写上 `sha256`、`bytes` 和本地文件的 `locator`，图片岗位才读得到（#34）。
- 下载失败的照片不算原图；剩下的不够张数，商品写 `held`（`photos_not_enough`），并在 `warnings` 里用 `shop_photo_not_fetched` 写明哪一张、哪个网址、为什么。只下载 https，单张最多 20 MB。
- 合约没有地方放网址（`locator` 只有一个），所以这类照片不再带网址，`origin_ref` 仍是店铺里的图片编号。

## [0.5.5] - 2026-12-21

Host action: 照常升级，库版本没变（3）。卖机器、设备的客户：由人在本包数据目录写 `params.json`，内容 `{"photo_min_images": 1}`，不然一张产品图会一直停在「照片不够」。升级后重新 `pull shelf`。

### Added

- 数据目录里的 `params.json`：人在这台主机上定的业务参数，手动命令和每小时的任务都照它算；命令里 `--params` 给的值仍排在最后、盖过它。以前每小时的任务只能用默认值。写错的整份不收。

### Fixed

- 做图方在交付单里写的「这张主打哪个卖点」（`selling_point`）和图上的字（`text_on_image`）原样带到 `handoff.batch/1`。以前丢掉了，投放岗位比不了卖点，也查不了图上是哪种语言（Refs #11）。
- 协议升到 v0.8.49。

## [0.5.4] - 2026-12-20

Host action: 照常升级即可，不用改配置，库版本没变（3）。升级后重新 `pull shelf` 再交一次 `handoff.batch/1`。

### Fixed

- 做图方在交付单里写明 4:5 或 9:16 不做、原因是客户不要、原图太小、占比太小或检查没过的，这个尺寸不再算缺，创意照常交给投放。以前这样的图片一直停在缺尺寸（#33）。没写结论或写了别的原因的，仍算缺。

## [0.5.3] - 2026-12-18

Host action: 照常升级即可，不用改配置，库版本没变（3）。

### Changed

- 做图方在 `sources.json` 的 `attrs` 里写的取景（`framing`、`head`）、角度（`view`）和底（`ground`）认得了，原样带到 `handoff.batch/1` 的那个创意上。以前写了这几项，整个创意会被挡住（`attrs_invalid`）。
- 协议升到 v0.8.35。

## [0.5.2] - 2026-12-16

Host action: 照常升级即可，不用改配置，库版本没变（3）。升级后重新 `pull shelf` 再交一次 `handoff.batch/1`，已经写了编号的成品就会带上。

### Added

- 做图方在 `sources.json` 里写了需求号（`request_id`）、简报编号（`brief_id`），就原样带到 `handoff.batch/1` 的那个创意上；没写就不带（#24、#28）。下单方靠需求号对单，创意策略靠简报编号复盘。

### Changed

- 协议 v0.6.4 → v0.8.21。

## [0.5.1] - 2026-12-13

Host action: 已装 0.5.0 的主机要升到这一版：0.5.0 的安装包里缺命令和安装钩子，装上也用不了。

### Fixed

- 安装包里补齐发版时生成的命令和钩子（`bin/`、`hooks/`、`scripts/host.py`）。发版工具提交时照 `.gitignore` 把它们漏掉了；现在发出去的树不带 `.gitignore`。代码没有变。

## [0.5.0] - 2026-12-13

Host action: 照常升级即可，不用改配置，库版本没变（3）。升级后重新 `pull shelf`，原来说不清的 `raw/`、`finished/` 下的文件会被认出来。

### Added

- 素材架多认两种放法（#25）：`products/<商品>/raw/…`（任意深度）是原材料；`products/<商品>/finished/image|video/<创意>/…` 是成品，规矩同 `ads/<创意>/`（有 `sources.json` 的是做图方的，没有的是人工做的）；直接平放在 `finished/image|video/` 下的也收，文件名去掉末尾尺寸（`_4x5`、`_9x16`、`_1x1`、`_1.91x1`、`_16x9`）后同名的算一个创意，按人工做的算。平放的只有尺寸的文件名仍说不清。
- 客户知识库里的成品（`products/<商品>/ads/`、`finished/`）内容被改也会提醒（`shelf_file_changed`），原来只看 `finished/`、`client/` 开头的。
- 同名的创意（`finished/image` 和 `finished/video`、`ads/` 和 `finished/`）不会合并：创意号相同，`handoff.batch/1` 里标 `blocked`（`name_collision`）。

## [0.4.0] - 2026-12-11

Host action: 在主机上设 `ASSET_SHELF_DIR`（素材架在本机的目录，即同步下来的客户知识库文件夹），升级后让主机重新登记定时任务（多了每小时第 40 分的 `shelf-hourly`）。不设就不登记任务，别的照旧。主机要装着跑定时的 `agent-flow` 组件、给 `UG_HUB_DIR`。库版本没变（3）。

### Added

- 定时 `shelf-hourly`（每小时第 40 分，赶在岗位整点那一轮之前）：`pull shelf` 后交 `handoff.batch/1`、`handoff.originals/1`（#14）。没有新东西就不写文件，结果里的 `contract_unchanged`（空架子是 `shelf_empty`）说明原因。
- `pull shelf --export <合约>`；不带 `--dir` 时读 `ASSET_SHELF_DIR`。
- 认知识库按商品的布局 `products/<商品>/photos|videos|creators/<博主>|ads/<创意>`（meta R459），和原来的 `originals/`、`finished/`、`client/` 一起读。
- 创作者交来的图和视频（`creators/<博主>/`）：在 `handoff.originals/1` 里记 `voice: creator`、`person_ref`（不带名字），没人确认过授权的带提醒 `kb_koc_rights_unstated`。
- `show files`：每个图和视频认成成品还是原材料、画幅、哪个商品，标「可直接投」或「待做创意」。

### Changed

- 说不清是哪个商品、哪一类或格式读不了的图和视频，列进 `handoff.batch/1` 的 `findings`（`product_unclear`、`kind_unclear`、`format_unknown`），不归到任何商品；`pull shelf` 的 `shelf_file_skipped` 多带 `why`。
- 缺照片被扣的商品，它的视频照样列在 `clips` 里。

## [0.3.0] - 2026-12-11

Host action: 照常升级即可（`zylos upgrade cap-asset`），不用改配置，库版本没变（3）。主机上的跑者组件 `agent-flow` 要 0.7.0。岗位用 YAML 写 `--params` 时主机的 Python 要有 PyYAML（`pip install pyyaml`），用 JSON 写不用装。

### Changed

- 引擎 v0.7.0、协议 v0.6.4 改成按包依赖（`pyproject.toml` + `uv.lock`），删掉 vendor 的 `protocol/`、`scripts/kit/`、`scripts/engines/` 拷贝和 `requirements.txt`（#22）。对外动词、合约和数据目录不变。
- `doctor` 的 `protocol_copy` 检查换成 `protocol`（协议包里本包收、交的合约都读得到）。
- CI 用引擎的 `.locked` 和 `host release` 模板；`reach_check.py` 随协议 v0.6.0 去掉。

## [0.2.0] - 2026-12-11

Host action: 主机上先装引擎的跑者组件 `agent-flow` 0.6.0（SKILL.md 的 `dependencies`），再装或升级 `cap-asset`（从 GitHub 装：`zylos add zylos-ug/cap-asset`，以后 `zylos upgrade cap-asset`）。库版本没变（3），不用迁移。原来用 `--for sdr` 的改成 `--for outbound`。岗位用 YAML 写 `--params` 时主机的 Python 要有 PyYAML（`pip install -r requirements.txt`），用 JSON 写不用装。

### Added

- 发版：`vX.Y.Z` 标签的流水线在全部检查通过后，把这一版发到 GitHub 的 `zylos-ug/cap-asset`（引擎 kit 的 `ci/host-release.gitlab-ci.yml`，ug/base/protocol#91）；`skill-pack.toml` 加 `[publish]`。

- `export handoff.coverage/1 --for catalog --campaign <名>`（catalog p3_C11，protocol#69，#17）：必须给 `--campaign`（没给拒绝，`campaign_required`）；读的是那份清单里的全部需求，不按需求类的读者过滤（协议词表的读者里没有 `catalog`）；永不发布的类照旧不给文件。
- `import offering/1`：按合约核对后记下（协议把 asset 列为收方，seo p3_C2）；还没有 export 读它（#16）。
- 引擎 v0.6.0 的 kit 和主机层（`scripts/kit/` 0.180.0、`scripts/engines/host/` 0.5.0；`[kit] packs = []`）；`host.json` 加 `engine: "0.6.0"`；SKILL.md 加 `dependencies: [agent-flow]`，命令写成装好后的 `openmax-asset`。生成的 `bin/`、`hooks/`、`scripts/host.py` 不进仓库。
- 测试：主机清单（`tests/test_host_manifest.py`）、引擎拷贝漂移（`tests/test_kit_drift.py`）。
### Changed

- 协议拷贝 v0.5.36 → **v0.5.78**。读方名 `sdr` 改 `outbound`，`--for sdr` 不再认（#13）。`accepts` 加 `shelf.delivery/1`（经 `pull shelf` 读）和 `offering/1`（#16）。

### Fixed

- 交付单带 `placeholders`（内部样片）的创意在 `handoff.batch/1` 里记 `blocked`（`placeholder_sample`），不再当成可上传（`shelf.delivery/1` x-rules）。

## [0.1.2] - 2026-12-08

Host action: none

### Fixed

- 成品文件夹名带空格或别的字符时，`export handoff.batch/1` 整批失败；现在每个创意都有干净、确定的 `family`（合约 x-rules）：本来干净的名字原样用，其余是名字里的 ASCII 部分加整名的短摘要。原文件夹名和文件名在 `files[].path`（#10）。
- 同一创意里两张图（或两个视频）是同一尺寸但扩展名不同时，不再默默算进一个创意：`blocked`，`name_collision`。

### Added

- `pull shelf` 当场用 `warnings` 报：改了编号的文件夹、两个文件夹同一编号、同尺寸撞车、同一路径内容换了、没进任何创意的文件。
- `utm.json` 里按编号或按原文件夹名写都认。

## [0.1.1] - 2026-12-08

Host action: none

### Added

- 根目录 `host.json`（`agent-flow.host/1`，安装名 `cap-asset`），引擎主机层照它装包（#9）。tag 流水线多核对一项：它的 `version` 等于 `VERSION`。

### Changed

- 协议拷贝升到 v0.5.36。

## [0.1.0] - 2026-12-08

Host action: 首次安装：`pip install -r requirements.txt`；把 `ASSET_DATA_DIR`（本包的库）和 `UG_HUB_DIR`（合约文件目录）设进环境。以后每次升级后跑 `python3 scripts/asset.py db migrate --json`。
Release kind: milestone

第一个带版本号的版本（#2）。安装入口还没有（归引擎主机层）。

### Added

- `export handoff.batch/1`、`handoff.coverage/1`、`handoff.inputs/1`、`handoff.originals/1`；`import ads.demand/1`、`channels/1`、`handoff.needs/1`；`pull folder` / `shelf` / `shop`；`show`、`record`。
- `doctor --json`：在空的数据目录上返回 `ok: true`。
- 自有库（`asset.sqlite3`，库版本 3）和 `db migrate`：只加不删；迁移前整库备份到数据目录的 `backups/`；重跑无副作用；比代码新的库拒绝（`schema_too_new`）。
