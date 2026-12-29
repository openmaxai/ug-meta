# Changelog

能力包 `image-edit` 的版本记录（版本号在 `VERSION`）。每版一节，新的在上，带一行 `Host action:`（升级时主机要做什么）。

## [0.5.4] - 2026-12-25

Host action: 照常升级，不用改设置。升级时读图、抠图的依赖会重装一次，主机要能连上 PyPI（或配好的镜像源）。

- 随岗位包一起安装时，依赖能装上了（原来装不上，本能力用不了）。单独安装本能力原来就正常。
- 安装包按引擎 v0.13.0 构建：主机按 `scripts/host-requirements.txt` 装依赖，包里不再带 `pyproject.toml` 和 `uv.lock`。命令、合约、钥匙都不变。

## [0.5.3] - 2026-12-24

Host action: 照常升级，不用改设置。

- `doctor` 只有加了 `--live` 才真的调用核心服务；不加时 `core` 那一项写「没有实测，加 --live 才测」，钥匙写得不对仍在本机查出来。要查服务认不认这把钥匙、连不连得上，跑 `openmax-image-edit doctor --live --json`。
- 发出去的文件不再带内部地址（参数 schema 的 `$id` 只写文件名，`[feedback] repo` 写本包的 GitHub 地址），岗位打包本包时能过引擎新加的发布检查。
- 引擎 v0.10.0 → v0.12.0，协议 v0.8.57 → v0.9.24，核心服务的入口和声明 v0.8.2 → v0.11.0。命令、合约、钥匙和问核心的两支工具都不变；连不上核心时的报错不再带服务地址。

## [0.5.2] - 2026-12-23

Host action: 照常升级。

- 补 `[release].ship`，供 agent-flow/engine v0.12.0 组装岗位；不改运行时行为。
- 更新 `UG_MCP_KEY_IMAGE_EDIT` 的填写说明。按托管说明 `docs/hosting.md` 4.4、5.2，环境由 key 前缀决定，每个安装使用一把静态 key。

## [0.5.1] - 2026-12-22

Host action: 升级即可，不用做别的（没有新依赖、新设置）。草稿是升级后新做的才有 `marks`：升级前出的草稿还能接受，但回答里没有 `marks`，要它就重新跑一遍 `--marks`。

### Added

- `export shelf.delivery/1 --fit` 的回答里，每个有 `file` 的尺寸（`how` 是 `whole`、`crop`、`blur`、`ground`）多一个 `marks`：`--marks` 里每个框换算到这个成品文件上的份额 `[[左,上,右,下], ...]`，顺序和传进来的一致（取景 `--frame` 内的份额也算进去）。草稿的回答和 `--accept` 交付的回答里都有；`how` 是 `none` 的没有。拿它给成品叠字：`headline --over 成品 --keep …`。旧字段没动；交付单（`sources.json`）不变。

## [0.5.0] - 2026-12-22

Host action: 升级即可，不用做别的（没有新依赖，没有新设置，不用重新拉模型）。叠字（`headline --over`）不要核心服务的钥匙，也不碰抠图模型。

### Added

- `headline --over FILE --keep L,T,R,B [--keep ...] --title … [--line …] [--ink …] [--ground …] --out FILE.png`：字直接叠在一张照片上，照片保持原尺寸。`--keep` 是必须留全的框（商品、脸、标志；照片的份额，同 `--marks`），至少一个，可以多个；字放在没有任何框碰到的最大空处（先找横跨整张图的一条，再找框旁边的一列），框里的像素一个都不改。字看不清才在字下面加渐变或半透明底（颜色用 `--ground`，浅色字配深色、深色字配浅色；不够清楚的话 `colours_too_close` 拒绝），也不进框里。回答里 `backing` 是 `none`、`gradient`、`panel`，`words` 是字占的框（份额）。放不下就拒绝，码 `no_room_for_words`，什么都不写，`params.keep_most` 写明这张照片上一个框最大能多高（`height`，份额；宽可以到整张图，`width` 为 1.0），框不超过它，不管放在哪里都留得出地方。不认识 App 在 9:16 上盖住的两条边：要避开就把它们也当 `--keep` 给。色块标题栏模式（`--on`）一字没改。

## [0.4.4] - 2026-12-22

Host action: 升级即可，不用做别的。

### Fixed

- 补尺寸（`--fit`）：带标题栏的图补成 9:16（`how: blur`）时，上下补出的模糊带里有标题字的糊影，和标题栏之间有一道接缝。现在某一边的边缘整条是同一种颜色（标题栏、白底），这一边就用那个颜色接着补，不再模糊；不是纯色的那一边仍是模糊。回答里的 `how` 仍写 `blur`。

## [0.4.3] - 2026-12-22

Host action: 先把主机上的引擎升到 0.10.0（本包从这一版起在 `host.json` 里带能力卡 `card`，旧引擎的 `doctor` 会提示 manifest 有未知字段）；包本身的命令和行为不变。

### Changed

- `host.json` 补能力卡：`card.needs`（换底和贴不透明商品图要先拉抠图模型）、`card.not`（不生图、不付费、不写外部系统、不自己交付）。引擎升到 v0.10.0，协议升到 v0.8.57。

## [0.4.2] - 2026-12-21

Host action: 升级即可，不用做别的。

### Changed

- 补尺寸第 2 步（`--marks`）的回答里，不用改的尺寸（`how: whole`）也给出 `file`：原图，或取景、换底后的那张。只有 `none` 没有文件。草稿和指纹不变，升级前出的草稿照样能接受。

## [0.4.1] - 2026-12-21

Host action: 换底（`--ground`）和放不透明的产品图（`place`）换了抠图模型：升级后跑一次 `openmax-image-edit pull background-model`（从 GitHub 下 1.1 GB，MIT 许可，按 sha256 核对），没跑之前这两样报 `model_missing`。主机要约 10 GB 空闲内存，一张三到六分钟，慢的主机更久；空闲内存不够时直接拒绝（`memory_short`），不会跑到一半被系统杀掉。旧模型文件 `models/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx`（在本包数据目录下）不再用，可以删。只补尺寸、裁剪（`--fit` 不带 `--ground`）、`headline`、改图单的四种活不用这个模型。没有新依赖，没有库迁移。

### Fixed

- 换底时裤袢这类小孔里留着原来的墙：改用同一作者的高清版抠图模型（按 2048 像素看照片，原来是 1024），小孔和头发丝都分得开。抠图修复来自 `aigc/image` 的 0.9.1。
- 换底后浅色衣服边上有一条深色细线：边缘颜色改用 blur-fusion 估算，不再把墙的颜色按比例减掉。
- `doctor` 的 `core` 一项和 `core_failed` 的说明带上服务端给的细节，并分开说：服务端拒绝钥匙（`HTTP_401`、`HTTP_403`）写「服务器不认这把钥匙，请换一把新的」；钥匙格式或设置不对，写明没有发出任何请求；连不上网才写「检查网络再试」。

### Changed

- 要抠图的照片长边超过 4096 像素的先缩到 4096，再抠；成品仍比广告要的大。单张时限放到 1200 秒。
- 抠图前先看空闲内存（Linux 也看容器上限）：少于约 10 GB 就拒绝，码 `memory_short`，`next` 写怎么办。查不出空闲内存的主机照常往下做。

## [0.4.0] - 2026-12-20

Host action: 装完升级后跑 `openmax-image-edit doctor --json`。按改图单改图（`export image.edit_result/1`）要核心判断服务的钥匙：`warnings` 里有 `core_key_missing` 就在本包的文件夹里跑 `python3 scripts/host.py connections set UG_MCP_KEY_IMAGE_EDIT --stdin`，把钥匙（向给你装包的人要，`ugmk_live_` 开头）从标准输入给它（不要写在命令行上，不要发到聊天里），再跑一次 `doctor`，`core_key_missing` 没了、`core` 一项过了就好了。补尺寸（`--fit`）、`place`、`headline` 不要钥匙，没设也能装、能用。新依赖 `pypdf` 随包装，没有库迁移。

### Added

- `import image.edit_order/1 FILE [--picture FILE]` 收改图要货单；`export image.edit_result/1 --order ID [--from ROLE] [--hub DIR]` 做单里的活并交结果，命令和结果写法同 `image` 包里的一样，调用方换安装名即可。不花钱的四种：`cutout`、`unify_background`、`crop_from_page`、`print_resolution_check`。哪些活做、抠出来的图能不能用，由核心判断服务的 `image` 模块算（远程调用，包里不带算法）：钥匙放在环境变量 `UG_MCP_KEY_IMAGE_EDIT`（`host.json` 的 `connections`，选填）。没有钥匙时这个动词拒绝，码 `core_key_missing`，`next` 写怎么设，什么都不写；核心答不上是 `core_failed`。
- `replace_brand_mark`、`composite_scene`（要付费模型）和 `portrait`、`still`（画图）逐项拒绝，不让整单报错：没有客户同意是 `client_consent_missing`，其余是 `job_not_done_here`。

### Changed

- `doctor`：有钥匙时问一次核心（`core` 一项）；钥匙只在当前会话里、没登记时给 `core_key_not_kept`；没有钥匙给 `core_key_missing`，写明哪些命令要它、哪些不要，不挡安装。
- 结果里不写 `ai_generated`（本包不知道来源图是不是 AI 画的，不写等于没声明）。`crop_from_page` 带 `source.box` 的拒绝（`crop_box_unsupported`），不悄悄忽略。
- 主机层引擎升到 0.9.0（`host.json` 的 `engine` 同），升级前给数据目录拍快照；`ug-protocol` 升到 v0.8.44；`[contracts]` 登记 `image.edit_order/1`（accepts）和 `image.edit_result/1`（provides）。

## [0.3.0] - 2026-12-20

Host action: none。没有新依赖，没有库迁移；字体随包带（Inter，OFL）。

### Added

- `place --foot X,Y --horizon Y --height-mm N --camera-mm N`（代替 `--box`）：产品站在场景的地上，大小由场景的地平线、产品的实际高度和拍产品图时的镜头高度算出来，带接触影子、软影子和很淡的倒影；产品的像素只缩放，不调色。`--frame L,T,R,B` 只留场景的一块。放不下拒绝，码 `product_outside`，不把产品切掉一块。
- `headline --on FILE --title TEXT --line TEXT --out FILE.png`：一块底色上放标题和一句说明，下面一张图，`--on` 给四次就是四张小图，1080x1350。只用给的字；长词只在带软连字符的地方断；放不下、字体里没有的字母都拒绝。

## [0.2.1] - 2026-12-20

Host action: none。

### Fixed

- `--fit` 补 9:16 时，裁完会有字落进快拍和 Reels 自己的按钮、文案下面的，改用 `blur`（整张图居中、上下模糊底），不再 `crop`。只看读到的字，4:5 不变。`check.jpg` 在 9:16 的结果上用粉框画出会被盖住的上下两块。交付单字段不变。

## [0.2.0] - 2026-12-19

Host action: 要用 `place` 放不是透明底的产品图，先跑一次 `openmax-image-edit pull background-model`（装过的不用再装；主机要约 5 GB 空闲内存）。没有新依赖，没有库迁移。

### Added

- `export --fit --accept` 交付时，只要有一个尺寸是做出来的（没被 `--refuse`），或用了 `--frame`、`--ground`，就要带 `--approved-by WHO`（谁说可以的）；没带拒绝，码 `approval_missing`，什么都不写。交付单 `variant.approved` 记 `{by, on}`；不进指纹和编号。`--marks` 那步的 `next` 末尾带 `--approved-by <WHO>`。
- `place --on FILE --product FILE --box L,T,R,B --out FILE.png`：把产品图放进另一张图的一块位置，用产品自己的像素，不花钱。产品图要只有产品：透明底的直接用，别的底由本机的抠图模型去掉。

## [0.1.0] - unreleased

Host action: install。要换白底或纯色底，装完跑一次 `openmax-image-edit pull background-model`（224 MB，主机要约 5 GB 空闲内存）。

### Added

- `export shelf.delivery/1 --fit`：给成品图补 4:5 和 9:16，分三步（看图、`--marks` 出草稿和 `check.jpg`、`--accept` 交付）；画面上读得到的字自动算作不能切；不做的尺寸写明原因；`--frame`、`--ground`。
- `pull background-model`、`doctor`。
