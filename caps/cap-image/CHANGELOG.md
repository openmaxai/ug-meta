# Changelog

能力包 `image` 的版本记录（版本号在 `VERSION`）。每版一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.10.5] - 2026-12-25

Host action: 照常升级，不用改配置，没有库迁移。升级时读图、画图的依赖会重装一次，主机要能连上 PyPI（或配好的镜像源）。

### Fixed

- 随岗位包一起安装时，读图、画图的依赖能装上了（原来装不上，本能力用不了）。单独安装本能力原来就正常。
- 安装包按引擎 v0.13.0 构建：主机按 `scripts/host-requirements.txt` 装依赖，包里不再带 `pyproject.toml` 和 `uv.lock`。

## [0.10.4] - 2026-12-25

Host action: 照常升级，不用改配置，没有库迁移。

### Fixed

- 静帧的「有字」检查不再把地砖、货架、树枝这类纹理读成字：读到的字在原处换个大小再看几次，读得差不多才算一行字。小到看不清的标志、杯子上的印花，以及画得很糊的字，现在可能放过，交图前仍要有人看一眼。画图变慢一点，图上纹理或字越多越明显。

## [0.10.3] - 2026-12-24

Host action: 照常升级，不用改配置，没有库迁移。

### Removed

- 供应商 `autodl-qwen-image`（Qwen-Image）：单价一直没人确认，一次也没调过；点名它的单现在回 `provider_unknown`。空场景照旧用 `autodl-seedream-5-0-flash`（同一个 `AUTODL_TOKEN`）（#17）。

## [0.10.2] - 2026-12-24

Host action: 照常升级，不用改配置，没有库迁移。主机上的跑者组件仍是 0.10.0 起。

### Changed

- 发出去的文件不再带内部地址，岗位打包本包时能过引擎新加的发布检查（#37）：`[feedback] repo` 写本包的 GitHub 地址，参数 schema 的 `$id` 和两个数据文件的 `$schema` 只写文件名。
- `skill-pack.toml` 加 `[release] ship`：引擎固定会发的文件之外，再发 `README.md`、`params/`、`schemas/`、`server/`、`tools.json`。
- 引擎 v0.10.0 → **v0.12.0**，协议 v0.8.57 → **v0.9.24**。

### Fixed

- 视频网关的设置只填了一半（地址和钥匙只有一个，或门禁两项只有一个）时，`export spend.quote/1` 现在以 `gateway_unset` 拒绝，不再悄悄少列 `cws-h3-frame`（#21）。地址和钥匙都没填的主机照旧：报价里没有这一家。
- 网关里失败或取消的任务如果仍回了非零金额，这笔钱照记在授权名下，同一个 take 不再重发（#21）。
- 钱可能已经花了的结果报 `failed`，不再报 `refused`（合约里 `refused` 表示没花钱）：网关对叫停的任务收了钱时码是 `call_failed`；提交时丢了回应、授权又已结束时码照旧是授权的码。

## [0.10.1] - 2026-12-22

Host action: 主机先把引擎升到 0.10.0（`host.json` 的 `card` 要这一版才认，旧引擎的 `doctor` 会报 manifest 提醒），再升本包。没有新依赖，没有库迁移。

### Added

- `host.json` 加能力卡（协议 12.25）的 `card`：`needs`（用之前必须先有什么）和 `not`（不做什么）（#24）。

### Changed

- 引擎升到 v0.10.0，协议升到 v0.8.57；`host.json` 的 `engine` 改为 0.10.0。

## [0.10.0] - 2026-12-22

Host action: 先把用到改图的岗位升到改用 `image-edit` 的版本（`catalog` 0.4.0、`image-creative` 0.5.1、`content-video-creative` 0.10.1 以上），并装好 `cap-image-edit`，再升本包。`IMAGE_DATA_DIR/models/` 里的抠图模型本包不再用，可以删（`image-edit` 用它自己目录里的那份）。没有新依赖，没有库迁移。

### Removed

- 改已有图片的代码全部移到能力 `image-edit`，这里删掉：`export shelf.delivery/1 --fit`（连同 `--keep`、`--frame`、`--ground`）、`place`、`pull background-model`。
- 单子 `image.edit_order/1` 里改图的活（`cutout`、`unify_background`、`crop_from_page`、`print_resolution_check` 等）不再做：逐条回 `refused`，码 `job_not_done_here`，不花钱；同一张单里的 `portrait`、`still` 照画。
- 运行时依赖 `pypdf`；`import image.edit_order/1` 回答里的 `sources_missing`；`doctor` 的 `editor_libraries` 和 `background_model_missing`。

## [0.9.1] - 2026-12-21

Host action: 换底（`--ground`）和放不透明的产品图（`place`）换了抠图模型：升级后跑一次 `openmax-image pull background-model`（从 GitHub 下 1.1 GB，MIT 许可，按 sha256 核对），没跑之前这两样报 `model_missing`。主机要约 10 GB 空闲内存；一张三到六分钟，慢的主机更久。旧模型文件 `IMAGE_DATA_DIR/models/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx` 不再用，可以删。没有新依赖，没有库迁移。

### Fixed

- 换底时裤袢这类小孔里留着原来的墙：改用同一作者的高清版抠图模型（按 2048 像素看照片，原来是 1024），小孔和头发丝都分得开。
- 换底后浅色衣服边上有一条深色细线：边缘颜色改用 blur-fusion 估算（模型作者自己也这样用），不再把墙的颜色按比例减掉。
- 换底的内存说明写的是约 5 GB，实测 0.9.0 峰值就有 9 GB 上下；说明改成约 10 GB（#32）。

### Changed

- 要抠图的照片长边超过 4096 像素的先缩到 4096，成品仍比广告要的大。

## [0.9.0] - 2026-12-20

Host action: 要画空场景的主机设 `AUTODL_TOKEN`（autodl.art 的模型令牌，不是租机器的那把）；不用的不用管。没有新依赖，没有库迁移。

### Added

- 供应商 `autodl-seedream-5-0-flash`：`still` 单里只用文字画没有人的空场景（酒店大堂、商场、仓库），按张付，标价 0.12 元。报价里它的 `work` 是 `empty_scene`，点名它却要画人的单拒收，码 `person_unsupported`，不花钱。只收 2304x1728 上下的尺寸，别的尺寸拒收，不花钱；产品用 `image-edit` 的 `place` 放进去。

## [0.8.0] - 2026-12-18

Host action: 要用 `place` 放不是透明底的产品图，先跑一次 `openmax-image pull background-model`（0.7.0 起就有，装过的不用再装；主机要约 5 GB 空闲内存）。`VIDEO_GATEWAY_URL`、`VIDEO_GATEWAY_KEY` 照旧；没有新依赖，没有库迁移。

### Added

- `place --on FILE --product FILE --box L,T,R,B --out FILE.png`：把产品图放进另一张图的一块位置，用产品自己的像素，不花钱。产品图要只有产品：透明底的直接用，别的底由本机的抠图模型去掉，白底、光不匀的白墙、白底白色产品都行，不用绿底；挡在前面的架子、假人头、手会一起留下来。放出来的是拼图，边像剪纸，是给下面这一步当第一帧用的（#22）。
- `cws-h3-frame` 的 `still` 单可以带一张 `references`：短片从这张图开始拍，取 1.75 秒那一帧，拼图的边变成自然的。按 `video.from_frames` 的价付钱；缺图、多于一张、不是 PNG 或 JPEG 都拒收，不花钱。出来的图一律回 `check_failed`（`not_run` 里是 `references`），由下单的岗位对着产品图定。

### Changed

- 报价里 `cws-h3-frame` 的单价是两种拍法里贵的那个；付的还是实际用的那种。

## [0.7.0] - 2026-12-18

Host action: 要把照片换成白底或纯色底，就跑一次 `openmax-image pull background-model`（从 GitHub 下 224 MB 的开源抠图模型，MIT 许可，按 sha256 核对，放进 `IMAGE_DATA_DIR/models/`），主机要有约 5 GB 空闲内存。不用注册任何服务，照片不出主机，不花钱。不换底的不用管，`doctor` 只提醒。没有新依赖，没有库迁移。

### Added

- `export shelf.delivery/1 --fit` 可以加 `--frame L,T,R,B`：只许用照片的这一块，框外的东西哪个尺寸里都没有（模糊背景里也没有）；框太小、`--keep` 出了框都拒收（#25）。
- 同一个命令可以加 `--ground white` 或 `--ground '#RRGGBB'`：换成白底或纯色底，人和衣服还是原片的像素，边缘去掉原来墙面的颜色；要补边的尺寸补同一种颜色，不用模糊。
- `pull background-model`：下一次换底用的模型，下错、下一半都不留。
- 带了框或底的成品编号和不带的不同，各是各的创意；交付说明的 `variant` 写明框和底。

## [0.6.0] - 2026-12-17

Host action: 要照着参考图（产品图、人物图）画开头画面，就设 `ARK_API_KEY`（火山方舟的 API Key）。不设，报价里没有 `ark-seedream-5-5`，其余不变。没有新依赖，没有库迁移。

### Added

- 供应商 `ark-seedream-5-5`：`still` 单带 `references` 时照着这些图画，按带几张图付钱，重跑不重复付。点名的图缺一张、带得太多、尺寸画不了都拒收，不花钱。画出来的图一律回 `check_failed`（`not_run` 里是 `references`）：本包不比对产品，由下单的岗位对着原图定（#22）。

## [0.5.0] - 2026-12-16

Host action: 读图、改图、画图的库和读岗位参数 yaml 的 PyYAML 不再列在 `requirements.txt`（已删），也不用自己装了：升级时引擎（v0.8.0）按发布物里的 `uv.lock` 把它们装进本包自己的环境（第一次会下载 uv 0.9.17，要能连 PyPI 和 GitHub；连不上 GitHub 的主机设 `$UV`，至少 0.7.21；连不上 PyPI 用 `python3 scripts/host.py runtime --wheels DIR`）。以前设的 `IMAGE_PYTHON` 要去掉：设了就用它、不用按锁装的环境，缺库时提示会点名它。没有库迁移。

### Added

- `export shelf.delivery/1 --fit FILE --keep L,T,R,B --product ID --out DIR`：给一张成品图补齐 4:5 和 9:16。圈住的部分裁得下就裁，会切到就整张放进去、四周用它自己的模糊版补；不放大，原片不动。编号按原片定，重做是盖掉上一次（ug/roles/paid-media/meta#15）。

### Changed

- 协议、引擎改成按包引用（`pyproject.toml` + `uv.lock`：`agent-flow-engine` v0.8.0、`ug-protocol` v0.6.2），删掉 `protocol/`、`scripts/kit/`、`scripts/engines/` 拷贝和 `requirements.txt`；原生库和 PyYAML 写进 `[project] dependencies`，版本不变，主机装包时由引擎按锁装（agent-flow/engine#82）。接 ug 开发规范（`AGENTS.md`、`make ci`）。
- `doctor`：`protocol_copy` 一项改成 `protocol`（报装着的协议版本，没有拷贝可核了）；读图、改图的库没装好从警告改成**不通过**（它们现在随包装，缺了就是本包的环境没装好），提示 `python3 scripts/host.py runtime`。
- 读图、改图、画图、读 yaml 参数仍在 `IMAGE_PYTHON` 起的子进程里跑；`IMAGE_PYTHON` 不设就是跑本包的那个 Python（引擎的环境）。
- yaml 参数写坏时报出 PyYAML 说的位置；日期照原文交给 schema 判，不再 TypeError。
- `pull` 被拒时也带 `source`（解析出的来源，没有合格的就写 `unknown`），合 `result-1`。

## [0.4.0] - 2026-12-12

Host action: 去掉 `IMAGE_BOX_URL`、`IMAGE_BOX_TOKEN`。要画定妆照和静帧，就设 `VIDEO_GATEWAY_URL`、`VIDEO_GATEWAY_KEY`（和视频能力同一把钥匙）；网关前面有 Cloudflare Access 门禁的再设 `VIDEO_GATEWAY_ACCESS_ID`、`VIDEO_GATEWAY_ACCESS_SECRET`。不设，报价里没有 `cws-h3-frame`，其余不变。没有新依赖，没有库迁移。
Release kind: feature

### Changed

- 定妆照和静帧的短片改由视频网关出（#19），按秒在授权内付钱，一张收 6 秒，记网关说的结算金额。单价从网关现读。不再租机器，单上的 `lease` 不看。
- 授权收回或过期了，还没做完的：同一请求号下有别的授权付得起就改记过去，没有就叫停。

### Removed

- 供应商 `minimax-h3-t2v`：还写着它的单会被拒（`provider_unknown`），要按最新报价单里的 id（`cws-h3-frame`）下单。
- 拒绝码 `machine_unset` 等租机器的几个，换成网关的：`gateway_unset`、`gateway_door`、`gateway_unreachable`、`gateway_slow`、`output_damaged`，和网关自己的 `unauthorized`、`budget_exceeded`、`sku_not_enabled`、`price_not_configured` 等（SKILL.md 写了各自怎么办）。

### Fixed

- 同一天报价变了又变回来，会再写一份新的报价单，读方不会停在中间那个价。

## [0.3.0] - 2026-12-11

Host action: 要在租来的机器上画定妆照，就设 `IMAGE_BOX_URL`、`IMAGE_BOX_TOKEN`（和 `VIDEO_BOX_*` 同一台机器、同一个值）；不设，报价里没有这一条，其余不变。没有新依赖，没有库迁移。
Release kind: feature

### Added

- 定妆照和静帧多一条路 `minimax-h3-t2v`（#19）：在单子 `lease` 指的租来机器上出 2 秒文生视频，取 0.8 秒那一帧，按要的尺寸裁好，照样过静帧检查。图本身不花钱（报价写 `on_lease`），所以不要授权、不记花费；机器的钱归 gpu。机器还在启动或连不上，整单不出结果，稍后再跑；租约已结束，那一条写 `refused`。

## [0.2.0] - 2026-12-11

Host action: 先在终端装引擎的跑者组件 `agent-flow` 0.6.0（`zylos add`；SKILL.md 的 `dependencies` 写了它，本包没有定时任务，只是主机层照它查）。`python3 -m pip install -r requirements.txt`（多了 `pypdf`）。然后 `zylos upgrade cap-image`：升级钩子先备份 `image.db` 再跑 `db migrate`。`IMAGE_DATA_DIR` 保留。
Release kind: feature

### Added

- 改图任务（#18，protocol#69，catalog 岗位）：`print_resolution_check`、`cutout`、`unify_background`、`crop_from_page`，确定性处理，不调付费接口、不下载模型；新图放在结果旁边、`ai_generated: false`（源图是本包用模型画的则 `true`），源图只读。`replace_brand_mark`、`composite_scene` 仍拒绝（缺 `client_consent` 先按缺同意拒）。源文件按 sha256 或 hub 内相对路径认。核心多两支工具 `edit_plan`、`edit_check`，阈值在 `server/data/edit.json`。
- `import image.edit_order/1` 的回答多 `sources_missing`；`doctor` 多查改图要的库。
- `host.json` 加 `engine: "0.6.0"` 和 `migrations.database`（引擎 v0.6.0 的主机层装机、升级时先备份再迁移本包的库）；SKILL.md 加 `dependencies: [agent-flow]`。

### Changed

- 纯改图订单的 `image.edit_result/1` 不带 `spend`；画图任务的行为和结果不变。
- kit 和主机层换到引擎 **v0.6.0**（`vendor.py --skill-pack . --kit --host`）：kit 0.180.0，主机层 0.5.0；`skill-pack.toml` 加 `[kit] packs = []`，kit 只拷 base 和 testkit（#16）。
- 协议拷贝 → **v0.5.78**（能力档）。
- CI 的单测装 `requirements.txt`（改图的测试要像素处理的库）。
- 按单做定妆照和出片静帧（#11，从旧视频创意包搬来）：收 `image.edit_order/1`、`spend.grant/1`，交 `image.edit_result/1`、`spend.quote/1`。真人单必须带授权记录，只交回本人照片；没授权或价格没确认就不付钱；同一单同一条同一张只付一次；出图后查尺寸、空白、画上的字、睁眼。库升到第 4 版（只加）。
- 协议拷贝 v0.5.62 → v0.5.71（能力档）。
- 协议拷贝 v0.5.58 → v0.5.62（#15，能力档）。合约里和本包有关的只有 `shelf.delivery/1` 多了可选的 `placeholders`、`warnings`、`stop`、`batch_id`；本包交出的写法不用改，暂时也不写这几个键。`channels/1` 的抖音、视频号过渡文件 `ai_label` 改成 `declared`，本包不读它。
- 主机层（`scripts/engines/host/`）换到 agent-flow/engine main @ 2b5c208（含 v0.4.1），按 2026-12-10 的版本对齐说明（#14）。

## [0.1.3] - 2026-12-10

Host action: 照常升级，不用改配置；`IMAGE_DATA_DIR` 保留。升级后第一次 `export image.recipe/1` 会把广告库里要拆的图重读一遍（读图缓存换了键，见下），以后照旧只读新图。
Release kind: feature

核心算法搬进 `server/`（协议 v0.5.58 第 12.22、12.5 节；统筹在 ug/base/protocol!112 note 505964 第 11 项给的清单）。行为不变：同一份库和参数，交出的 `image.recipe/1` 逐字节一样。

### Changed

- 算分、定类、做决定的代码和它们的阈值进 `server/`，包里只经协议的适配器调（`scripts/lib/core.py` → `server_call.connect(包根)`；本地还是远程只看 `skill-pack.toml` 的 `[core]`，不写就是本地）。四支工具写在根目录 `tools.json`：`reader_classify`（比例类、版式类）、`library_take`（拆哪些参考广告）、`image_recipe`（归成版式形式、查合约的跨字段规则）、`form_rank`（按本账户结果排名次、定形式的先后）。
- 参数默认值不再公开：`params/image.params-1.schema.json` 去掉 `default` 和围着默认值的上限，只留量本身的范围；默认值在 `server/data/params.defaults.json`，工具自己和岗位的覆盖值合并。岗位的 `params/image.yaml` 照旧在这里验，不用改。
- 分版式类的 8 个数从 `scripts/lib/reader.json` 挪到 `server/data/classify.json`；`reader.json` 只剩读图器量东西用的数。读图缓存现在只存读图器量出来的东西（尺寸、颜色、文字块），版式类每次导出时由核心算；缓存键里加了存的是什么，旧缓存（存的是已分好类的结果，没有尺寸）不会被当成新格式读，图重读一次。
- 协议拷贝 v0.5.40 → v0.5.58（能力档），从 ug/base/protocol!112 @1cb2a0cd 拷贝；v0.5.58 打 tag 后再按 tag 重新拷贝一次。

## [0.1.2] - 2026-12-09

Host action: 从 GitHub 装：`zylos add zylos-ug/cap-image`，以后 `zylos upgrade cap-image`；`IMAGE_DATA_DIR` 保留。
Release kind: feature

### Added

- 发版：`vX.Y.Z` 标签的流水线在全部检查通过后，把这一版发到 GitHub 的 `zylos-ug/cap-image`（引擎 kit 的 `ci/host-release.gitlab-ci.yml`，ug/base/protocol#91）；`skill-pack.toml` 加 `[publish]`（本仓 #12）。
- 带上引擎的 kit（`scripts/kit/`）和主机层（`scripts/engines/host/`），从引擎 v0.4.0 拷贝；装机用的命令、钩子和 SKILL.md 头由发版时从 `host.json` 生成，不进仓库。

## [0.1.1] - 2026-12-09

Host action: 无新要求，照 0.1.0 升级；`IMAGE_DATA_DIR` 保留。
Release kind: fix

`host.json` 去掉 `migrations.database`：主机层还没做库的备份和迁移（agent-flow/engine#37），带着这一项，`registry/host.py check` 会整份拒收（本仓 #8）。

### Fixed

- `host.json` 不再声明 `migrations.database`。`db migrate` 动词还在，可以提前手动跑；不跑也行，每个动词连库时先迁移（迁移前整库备份）。等主机层支持再把声明加回来。

## [0.1.0] - 2026-12-09

Host action: 首次安装：Python 3.12 或更新；`python3 -m pip install -r requirements.txt`；给 `IMAGE_DATA_DIR` 一个绝对路径（升级时保留这个目录）；`UG_HUB_DIR` 指向合约文件的 hub 根。
Release kind: milestone

第一个带版本号的版本，安装名 `cap-image`。这一版不做图：收别人做好的图上架，从别家广告里学版式。

### Added

- `import ads.demand/1`、`ads.library/1`、`ads.results/2`、`channels/1`、`creative.learnings/1`。
- `export image.recipe/1`、`export shelf.delivery/1`（图上的字写进 `files[].text_on_image`）。
- `pull shelf`、`doctor`、`db migrate`。自有库 `image.db`，结构版本 2；迁移只加不删，迁移前整库备份。
- 根目录 `host.json`（`agent-flow.host/1`）。协议拷贝 v0.5.40。
