# Changelog

能力包 `video` 的版本记录（版本号在 `VERSION`）。每个改了岗位或主机能看到的东西（动词、参数、JSON 键、消息、库结构、依赖）的版本在这里写一节，新的在上；每节写一行 `Host action:`。

## [0.12.1] - 2026-12-25

Host action: 照常升级，不用改配置，没有库迁移。升级时读画面、读声音的依赖会重装一次，主机要能连上 PyPI（或配好的镜像源）。

### Fixed

- 随岗位包一起安装时，读画面、读声音的依赖能装上（按新引擎打的岗位包里，旧版装不上，本能力用不了）。单独安装原来就正常。

### Changed

- 重拍清单的几句说明不再带具体品类的词，哪个行业都说得通；路线和判定不变。
- 引擎 v0.12.0 → **v0.13.0**：安装包里不再带 `pyproject.toml` 和 `uv.lock`，主机按 `scripts/host-requirements.txt` 装依赖。协议 v0.9.26 → **v0.9.31**，核心的调用入口 v0.13.0 → **v0.14.0**。

## [0.12.0] - 2026-12-25

Host action: 照常升级，不用改配置，没有库迁移。

### Added

- `export motion.cards/1 --form worn|held|placed`：把一种展示方式的动作卡写成一份文件给岗位读，内容和 `motions` 的回话一样；同一天内容没变只有一份。
- 按订单做的片，交付说明写 `order_batch`（哪一批）和 `spend`（这一批到这时一共花了多少，按授权分行）。同一批看最新一份，不要相加。一条没做出、但花了钱的，也写在那份「没做出」的说明里；花费变了会再写一份。

### Changed

- 「一条没做出」的说明改按批分目录：同一次请求分几批下单时，各批的说明不再互相盖住。

## [0.11.2] - 2026-12-25

Host action: 照常升级，不用改配置，没有库迁移。

### Fixed

- 撤回的单里当时还在拍的那条，下次收订单时再问一次网关：没收费就把占着的额度放出来，收了费就按实际记；以前一直按估价占着，同一次请求后面的条可能因此被拒。
- 网关的回话丢了、把同一请求再发一次时，花费仍记在原来那张授权上，只要它还付得起。

## [0.11.1] - 2026-12-24

Host action: 照常升级，不用改配置，没有库迁移。想确认核心连得通，跑一次 `openmax-video doctor --live`。

### Changed

- `doctor` 不再每次都调用核心：只看钥匙和设置齐不齐；加 `--live` 才真的调一次。
- 订单里本包还做不了的几项（指定时刻的响声 `sounds`、把各段声音调齐 `level_sound`、接着上一段拍 `generate.continues`、留住前几秒重拍 `generate.redo`、场景上的 `motion`、不开口的 `action`），写了就不做这条并说明原因，不会漏掉不提；`proves` 照做，交付说明里写明没查。
- 用了订单 `ai_sources` 里列的文件，交付说明写 `ai_generated`。
- 生成段写得不对的订单（同时写 `shot` 和 `prompt`、参考图没列进订单等），收单时就整份拒收，不等到出片。
- 发出去的文件不再带内部地址，岗位打包本包时能过引擎的发布检查：反馈地址写本包的 GitHub 仓，参数 schema 的 `$id` 只写文件名。
- 引擎 v0.10.0 → **v0.12.0**，协议 v0.8.58 → **v0.9.26**，核心的调用入口 v0.7.1 → **v0.13.0**。

## [0.11.0] - 2026-12-24

视频网关忙或者没有空闲的卡时，一次导出等每种模型最多约 10 分钟就先回来（一张单里又有人开口、又有生成镜头的，会依次等），说清楚是过一会自己会好，还是要人去处理。

Host action: 照常升级。回话里有 `waiting: later` 的单过一会再导出一次就接着收，不用重新下单，也不多花钱。

### Added

- 导出回话里还在等的行带 `code` 和 `waiting`：`later` 过一会自己会好，`person` 要人去处理（钥匙、月上限、SKU、价格）。`reason` 仍以 `waiting:` 开头。

### Changed

- 一段等了 10 分钟还没做完就先回 `waiting: later`（以前等一小时，中间没有输出，看着像卡死）；任务留在网关，下次导出接着收。
- 提交前先看视频网关这个月剩下的额度：不够付这张单里还没交的全部开口段和生成镜头，整张单就一段都不交（走别的模型的镜头也不交），回 `gateway_quota_short`；以前会拍到一半才停。
- 交付说明去掉 `takes`；生成镜头每次尝试的模型记在导出回话的 `takes[]` 和 `clips/` 的记录里，花费仍由回话的 `spend` 给出。
- 主机上的 ffmpeg 是 7.0 时，成片也是每秒 30 帧；以前会变成 25 帧，动作不够顺，跟着音乐剪的切点晚一两帧。
- 清单去掉 `recipe/1`：本包一直只出 `recipe/2`，协议登记也已改。

## [0.10.1] - 2026-12-23

Host action: 照常升级。

- 补 `[release].ship`，供 agent-flow/engine v0.12.0 组装岗位；不改运行时行为。
- 移除固定的 `[core].env`，并更新 `UG_MCP_KEY_VIDEO` 的填写说明。按托管说明 `docs/hosting.md` 4.4、5.2，环境由 key 前缀决定，每个安装使用一把静态 key。

## [0.10.0] - 2026-12-22

没有人说话的片可以跟着一首音乐剪：量得出一首曲子的拍子，给得出一批可以商用的曲子，音乐能从指定的一秒放起，镜头原声可以不要。

Host action: 先把主机上的引擎升到 0.10.0，再装这一版（引擎不认 `card`，`doctor` 会报 manifest 提醒）。装完跑 `openmax-video doctor --json`，没有 manifest 提醒就好了。清单里的曲子用到时才下载，要连得上 `assets.mixkit.co`；连不上时用客户自己的曲子。

### Added

- 动词 `music --file FILE`：每分钟几拍、一拍几秒、从第几秒用起、单独放时放多大声；听不出稳定的拍子就说 `no_steady_beat`，不编。`music` 不带文件：列 14 首可以在网站、社交平台和网络广告里商用、不用署名的曲子，和许可里不让用的地方。
- `pull music --id ID`：下清单里的一首；和量过的那个文件不一样就不用（`music_changed`）。
- 成片单的 `creatives[].music.start_s`：音乐从文件的这一秒放起，短了再从这一秒重放；`creatives[].scene_sound: false`：不用镜头自己的声音，音乐在片尾淡出。不写这两项的单和以前一样做。
- 剪片时每个切点按累计时间落到最近的一帧：镜头再多，切点也不会越偏越远。镜头按帧数截，读入时多读两帧：ffmpeg 5.1 以前在读入处截断会少一帧，切点整体早一帧；现在各版本出的帧数一样。秒数不是整帧的镜头，帧数可能和以前差一帧。
- `pull music` 下载断在一半也报 `music_fetch_failed`。

### Changed

- `pyproject.toml`、`uv.lock`、`.gitlab-ci.yml`：引擎 v0.8.0 → v0.10.0，协议 v0.8.22 → v0.8.58（成片单能写音乐从第几秒放、要不要镜头原声）；`host.json` 的 `engine` 写 0.10.0。
- `host.json` 加 `card`：`needs` 三条、`not` 三条。

## [0.9.2] - 2026-12-21

核心判断服务的钥匙列进安装设置：装的时候就问，谁叫本包的命令都带得上。以前只设在会话环境里的，后台的任务叫本包时读不到，要核心判断的步骤会失败，手动跑却正常。

Host action: 升级后跑 `openmax-video doctor --json`。`warnings` 里有 `core_key_not_kept`，或 `core` 没过、说没有钥匙时，在本包的文件夹里跑 `python3 scripts/host.py connections set UG_MCP_KEY_VIDEO --stdin`，从标准输入给它（不要写在命令行上，不要发到聊天里），再跑一次 `doctor`，这两条都没了就好了。已经登记过的不用重做。

### Fixed

- `host.json` 的 `connections` 加 `UG_MCP_KEY_VIDEO`。
- `doctor`：钥匙只在当前会话里、没登记时，`warnings` 给 `core_key_not_kept` 和登记的命令。

## [0.9.1] - 2026-12-20

补 9:16 时，画面上的字若落在 Stories 和 Reels 里应用自己的按钮和文字会盖住的上下两段，就不再切（`crop`），改成 `blur`，字不会被盖。这样判断只针对 9:16；4:5、`whole`、`none` 照旧。`blur` 本身做不了时（`share_too_small`）照原规则，不退回去切。

Host action: 无。交付单字段没变；`check.jpg` 里 9:16 的成品上多画两条线，线外上下两段在应用里会被盖住，SKILL.md 已写。

### Changed

- `export shelf.delivery/1 --fit`：9:16 的 `crop` 窗口里，只要任一镜头里工具自己读到的字有一部分落进被盖的上段或下段，就选 `blur`；字的位置按实际切的窗口换算。
- 对照图 `check.jpg` 在 9:16 的成品（`crop` 和 `blur`）上画出这两条线。

## [0.9.0] - 2026-12-19

给成片补 4:5 和 9:16 改成三步：按镜头标记、出草稿和对照图、验收后才写交付单。原来一个框管整条片子，框错了成品和交付单照样写出。

Host action: 无。`export shelf.delivery/1 --fit` 的 `--keep` 去掉了，换成 `--marks FILE`、`--accept`、`--refuse`、`--without`，用法见 SKILL.md。

### Changed

- 交付补出来的尺寸（`crop`、`blur`，没被 `--refuse`）要带 `--approved-by WHO`（谁说可以的，例：`client`）：不带就拒绝，码 `approval_missing`，`next` 给出带参数的整条命令，什么都不写。交付单 `variant.approved` 记 `{by, on}`，答复里也有 `approved`；不进指纹和编号。没有做出来的尺寸不用带，带了也不记；不带 `--accept` 时带它是 `bad_arguments`。
- 不带 `--marks` 时只把片子切成镜头，每个镜头给一张带格线的看图；带 `--marks` 时只写草稿和 `check.jpg`（在本包数据目录里，不在 `--out`）；带 `--accept 指纹` 才写 `--out/FIT-…/` 和交付单，草稿、标记或原片变过就拒绝。
- 做法由工具定：`whole`、`crop`、`blur` 或 `none`（带原因）。画面上读到的字自动算作不能切的；读字的或切镜头的读取器跑不了就拒绝，不跳过。
- 交付单 `variant` 里每个尺寸改成 `{"how": …, "reason": …}`，另带 `marks` 和 `words`；`--without` 出新编号并写 `replaces`。

## [0.8.1] - 2026-12-19

核心入口升到 mcp-server v0.7.1，生产地址改用它内置的固定地址（`https://openmax.com/ug/mcp`），`skill-pack.toml` 不再写 `[core.endpoints]`；以后升级核心不用再改地址。旧地址 `/ug-mcp/v0.5/mcp` 会在各包升级后下线。

Host action: 升级前确认 `UG_MCP_KEY_VIDEO` 是 `ugmk_live_` 开头的 key（连生产只认这种，旧格式 key 会报 config 错误、什么都不发；不是就找达太拿新 key）；升级后连 `https://openmax.com/ug/mcp`；旧地址 `/ug-mcp/v0.5/mcp` 在 7 天窗口后下线、不转发。

## [0.8.0] - 2026-12-18

生成镜头可以给首尾两张图：从「用之前」拍到「用之后」，中间的过程由模型补。

Host action: 无。走视频网关，和 `first_frame` 同一把钥匙、同一个价。

### Added

- 出片单的 `generate.media` 加一种 `first_last_frame`：`source` 是第一帧，新字段 `generate.last` 是最后一帧（图的 sha256，要列在订单的 `sources` 里）。只有 MiniMax H3 能做：4 到 15 秒的整数秒、9x16 或 16x9、png/jpg；别的在付钱之前拒绝并写明原因。要写 `shot.steps`，不用动作卡。报价回话的 `generators[].media` 有它才下这种单。
- 查多出来的字时，首尾两张图里有一张本来就有的字不算。

## [0.7.0] - 2026-12-17

核心算法搬到 mcp-server 的模块 `video`，本包改成远程调用它；包里不再带 `server/` 和 `tools.json`。四个核心工具换了名字（`video_check_shot_reuse`、`video_group_recipe_forms`、`video_rank_forms`、`video_plan_remake_shots`），动词的命令行和合约文件不变。

Host action: 设环境变量 `UG_MCP_KEY_VIDEO`（本安装的 key，运维发）；没有 key 时 `doctor` 的 core 一项会失败并写明该设哪个变量。

### Changed

- `export recipe/2` 的形式结果里，排名只写 `status` 和名次，不再写条数和估计值（核心不再给）。回话的 `ranking` 改成 `formId`、`state`、`place`。
- `export remake.brief/1` 的回话里，逐镜和资产的键改成核心的新写法（`shotNumber`、`assetId`、`aiTake`、`textStyles`）；文件内容不变。
- 画面上的 AI 标识跟着片子的语言写：片里的字没有中文时写「AI-generated」；片里没有字时看订单的市场（CN、zh-CN、中国都算中文）。中文片和以前一样。
- 英文、俄文这类用空格分词的字幕和花字只在空格处换行，不再把一个词拆成两行。

## [0.6.0] - 2026-12-16

人物展示产品的动作有了标准：按「要证明什么」取动作卡。生成镜头默认用 MiniMax H3，HappyWan 留作选配；可以给多张参考图，拍摄描述由本包写。

Host action: 无。设了 `VIDEO_GATEWAY_*` 的主机，`first_frame` 的生成镜头从此走视频网关，不要另外的钥匙；`APIFLOW_*` 只在客户自己带 HappyWan 的钥匙时设。

### Added

- 动词 `motions --form worn|held|placed [--proves 项]`：只读、不花钱。给出动作、起始画面要求、机位、禁忌、试片里看到什么，以及通用规则；成立过的排前面。没有成立过的做法回 warnings `no_motion_tested`；还没用本包的 `generate` 试过的回 `not_tried_with_generate`，先出一条给人看再多做。共 10 张卡，数据在 `scripts/videolib/motions.json`。用 `generate` 各出过一条的三张：走几步停住、手指搭口袋成立；捏边搓一下没做到，改成 `tested_limited`。

- 出片单的 `generate` 加可选的 `shot`（谁、第几秒做什么或哪张动作卡、镜头、产品样子、不许出现的）：给模型的话由本包写，订单不用懂模型。和 `prompt` 二选一，旧写法照旧，做过的片子不重做。
- 出片单的 `generate` 加可选的 `pictures`：更多参考图，每张说明拍的是什么，不用先拼图。

- 报价的回话加 `generators`：能用的生成模型，各能做哪种、最长几秒；`providers` 加 `cws-h3-<画幅>` 行。交付说明的 `takes[]` 加 `model`。
- 写 `generate.shot` 的段出片后查中间有没有切镜头，切了就重做一次，还切就照交并写进 `warnings`。

### Changed

- 生成镜头默认用 MiniMax H3（视频网关）：`media` 是 `first_frame`、15 秒以内、9x16 或 16x9 的都归它；照参考图做的、更长的、别的画幅的用 HappyWan。以前都用 HappyWan；已经在那边开始做的照旧取回，不重复付。
- 撤回的单会叫停还在视频网关排队的生成段。
- 出片后查画面里有没有多出来的字：以前读不了起始画面那张图，画面里一有字就查不成（`not_checked`），现在能读；镜头走过的店招不算，同一处连着两帧都在的才算。
- 生成镜头用到订单没列的图时，付钱之前就拒绝（以前会报内部错误）。
- `ug-protocol` 升到 v0.8.22（包可以登记自己的动词）。

## [0.5.0] - 2026-12-16

给客户的成片补齐 4:5 和 9:16。

Host action: 无。

### Added

- `export shelf.delivery/1 --fit FILE --keep L,T,R,B --product ID --out DIR`：圈住的部分裁得下就裁，会切到就整个画面放进去、四周用它自己的模糊版补；不放大，原片不动，时长和原声不变。编号按原片定，重做是盖掉上一次；HDR 的片子拒绝（`video_hdr`），转出来颜色会不准（ug/roles/paid-media/meta#15）。

## [0.4.1] - 2026-12-15

开口段更像真人随手拍的。

Host action: 升级前先把还在等的开口段（`waiting:`）取完：提示词变了，同一张单升级后重新导出会当成新的一条，重新付钱。

### Changed

- 开口段发给网关的默认提示词：像手机随手拍，机位几乎不动（以前会一路推近到只剩脸），头有小幅点动，手放低少动；光和姿势照 `source` 那张图。订单写了 `action` 的，人做什么照订单，机位、肤质和口型的要求照样带上。

## [0.4.0] - 2026-12-15

本包的库和协议改成按包引用；出片单能要一段 HappyWan 生成的镜头。

Host action: 要做生成镜头的主机设 `APIFLOW_BASE_URL`、`APIFLOW_API_KEY`（不设不影响别的）。读取器、画字、找脸的库（版本不变）随包装：主机装或升这一版时按 `uv.lock` 把它们装进本包自己的环境（引擎 v0.8.0；第一次会自取 uv 0.9.17，要能连 PyPI），不用再手装；`pull readers` 删了，`pull speech_model` 照旧下模型。装不上时钩子退出 1，修好网络后跑 `python3 scripts/host.py runtime`。动词一律用主机上的命令 `openmax-video` 跑（它在本包的环境里，读取器只在那里）；用别的 Python 跑 `scripts/video.py`，`doctor` 判不过并提示改用它。读取器缺了 `doctor` 现在判不过（以前只给 warnings）。

### Changed

- 协议、引擎改成按包引用（`pyproject.toml` + `uv.lock`：`agent-flow-engine` v0.8.0、`ug-protocol` v0.6.2），删掉 `protocol/`、`scripts/kit/`、`scripts/engines/` 拷贝和 `requirements.txt`；带编译部分的库（原 `requirements.txt` 的版本）进 `[project].dependencies`，由主机按锁装（agent-flow/engine#82），`[tool.uv]` 加 `required-environments`（linux x86_64、aarch64）。接 ug 开发规范（`AGENTS.md`、`make ci`）。
- 删动词 `pull readers`（0.3.0 加的，在主机上自己往 Python 里装库）：库随包由主机装。
- 本进程不再 import Pillow、OpenCV、numpy：画字（字幕翻页、免责条、AI 标识、大字、按钮）挪进 `workers/draw_worker.py`，一条片调一次；找脸挪进 `workers/face_worker.py`，一条 take 调一次。读取器子进程用跑本包的那个 Python；装没装读取器也问子进程。画出来的图、拒绝码和说法都不变。
- `doctor` 的 `protocol_copy` 一项改成 `protocol`：报装着的协议版本（没有拷贝可核了）。`cut_reader`、`text_reader`、`speech_reader`、`drawing` 从 warnings 改成检查，缺了判不过：用别的 Python 跑的，提示改用 `openmax-video`；包的环境里也缺，提示 `python3 scripts/host.py runtime`。
- 各处 `next`、`--help`、SKILL.md 和 README 里的命令改写成 `openmax-video …`（以前是 `python3 scripts/video.py …`）。
- SKILL.md 里合约 schema 的路径改成安装包里的 `scripts/ug_protocol/contracts/…`。
- `host.json` 加 `"engine": "0.6.0"`（引擎 v0.7.1 的发版要它；本包要的最老引擎，和主机上的跑者 `agent-flow` 0.6.x 相符）。

### Added

- 生成镜头（HappyWan，经 apiflow）：出片单上一段写 `generate`（`{"prompt", "media"?, "audio"?}`）的，照客户的产品图（`reference_image`，图1）和 `prompt` 生成这一段画面，带它自己的声音；和开口段一样只在角色的花费授权（spend.grant/1）之下付钱。按生成秒数计价；参考图任务先按上限预扣、做完按实际秒数退差，没做出来的不收。回话丢了的请求不再重发、照样记账等人核对；没连上或被限速的下次再交；网关不认得的任务不当没收钱；没做完的留给下一次跑去取；比这一段短的片不交，最多做 `generate_takes` 次。新模块 `videolib/happywan.py`（apiflow 的 HappyWan 接口）、`videolib/clips.py`（生成段的下单、等、取、记账）。
- `spend.quote/1` 多出每种画幅一行生成供应商（traits 带 `generates`，按秒），和 `generate_held_s`（参考图任务每做一次先扣几秒）。
- 设置项：`APIFLOW_BASE_URL`、`APIFLOW_API_KEY`（不设就不做生成段，单子记等待、不花钱），可选 `HAPPYWAN_RESOLUTION`、`HAPPYWAN_CNY_PER_S`（客户合同价；不设按 apiflow 标价）。

## [0.3.1] - 2026-12-15

对齐视频网关的接入指南（2026-12-15，网关 e2204b8）。

Host action: 无。

Release kind: hot-fix: 网关忙、限速或网络闪断时整批记成等待；超过网关大小上限的请求被当成连不上，一直等。

### Changed

- 网关说可以重试的回话，按 `retry_after_s` 等了再试，最多三次，不再一碰到就让整批记 `waiting:`。
- 网络断了、代理回 5xx 也用同一请求再试（等 5、10 秒）。
- 超过网关大小上限（413）记做不出，不再当成连不上一直等。
- 开口段的 `action` 长到超过提示词上限（4000 字节）的，提交前就说做不了。
- 发给网关的请求隔开 0.2 秒以上（网关要求每把钥匙不超过 5 次/秒）。

## [0.3.0] - 2026-12-12

成片观感和“先拍一条”（#51，含 #50）；出片单新字段；开口段改调视频网关，不再租机器。

Host action: 装完跑一次 `openmax-video pull readers`（装读取器、下模型；没装时拆解和画字做不了，`doctor` 给 warnings）。要做数字人的主机把 `VIDEO_BOX_URL`、`VIDEO_BOX_TOKEN` 换成 `VIDEO_GATEWAY_URL`、`VIDEO_GATEWAY_KEY`，网关前面有 Cloudflare Access 门禁的再设 `VIDEO_GATEWAY_ACCESS_ID`、`VIDEO_GATEWAY_ACCESS_SECRET`；对接的网关要含 1c534b1（更早的不说收费秒数和金额，会按占额记）。`video.db` 升到版本 4，打开时自动迁移，先备份。想让字幕躲开平台界面，再跑一次 `import channels/1`。

Release kind: feature

### Added

- `export shelf.delivery/1 --batch ID --only 创意ID`（可重复）：这次只做点到的几条，其余列在回话的 `later`，不算 `not_made`；不带 `--only` 再跑一次做完。开口片先拍一条看过再拍剩下的。点了订单里没有的，`creative_unknown`。
- `creative.order/1` 的可选字段（protocol#150）照做：开口片的 `action` 写进给模型的话；`second` 上下分屏；`callouts` 花字；`cta` 结尾按钮；`music` 配乐（短了循环，到片尾截断）。没写这些的片子，编号和成片都不变。花字或按钮在画面上放不下，这条不做，原因写在 `reason`（不会压住法务条、AI 标识或字幕）。只用了配乐、没用客户素材的片子仍算“没用客户素材”。
- 数字人每条的文字检查多看画面中间：装了 RapidOCR 就读，底图上没有、连着两帧都在的字算 `burned_text` 不过，换 seed 重做。没装的照旧只看上下两段。
- 按订单出片的 `made[]` 每行多 `checks`：`channel_spec`（合不合渠道规格）和 `no_sound`（有没有声音），`result` 是 `passed`、`failed` 或 `not_checked`（没导渠道资料、没量成），不过的带 `detail`。存进订单状态，重跑照样给。交付说明（合约文件）不变。

### 数字人改调视频网关

- 开口段按秒计费，一条最少收 6 秒，记网关说的收费秒数和结算金额；不再租机器，订单的 `lease` 不看。
- 动词 `import spend.grant/1 FILE [--from 岗位]`：没有授权不付钱。授权收回或过期了，还没做完的：同一请求号下有别的授权付得起就改记过去，没有就叫停。
- `export spend.quote/1` 按画幅列开口段一秒的价，回话带 `min_billed_s`；`speaks` 只在设了网关且有价格时为 true。
- `export shelf.delivery/1 --batch` 的回话多 `spend`；`takes[]` 的 `machine_s` 换成 `billed_s`。
- 撤回的单会叫停还在网关的任务；`doctor` 说网关能不能用（`video_gateway_missing`、`video_gateway_unusable`）。
- 去掉 `VIDEO_BOX_*` 设置、`box_poll_s`、`box_task_timeout_s`、warnings 的 `lease_unused`。

### 拆解

- 动词 `pull readers`：把 `requirements.txt` 的读取器装进当前的 Python，再下听话的模型。
- `doctor` 缺读取器（分镜、读字、听话、画字）的 warnings 给上面那条命令；画字是新加的一项。仍然不算不过：算不过会让安装失败。
- 读字装了却加载不了的，`vrec.elements/1` 回 `ocr_missing`（主机的问题），不再是 `ocr_failed`。
- 读字的时限按帧数给（每帧 10 秒），不少于 900 秒。
- 听话：有人声 3 秒以上却一个词没转出来的，单独再转一次；还是没有的给 warning `transcript_partial`（`stretches` 写哪几秒）。拆过的视频再导出会重拆一次。

### Changed

- 和画幅比例不同的素材不再留黑边：底下铺一层自己的模糊放大；数字人裁切铺满。
- 照片缓慢推近、拉远（5%），一镜推一镜拉。
- 和画幅比例不同的图放在 AI 标和字幕之间，不再被字幕压住；同一张图再次出现时拉近横移或反向推拉，不再三镜一个样。比例和画幅相同的图照旧铺满，字幕仍在图上。
- 字幕超过两行就按句读翻页，按字数分时长；翻得太快（不到 0.8 秒一页）的整段留着。换行不拆开数字和它后面的字，标点和“的、了”这类字不放行首。
- 字幕、法定条、AI 标躲开 `channels/1` 的 `zones`（平台界面盖住的地方）；没有 `zones` 的照旧。
- 有没有声音改成真量响度：只有静音轨的片也算没声音（`no_sound`），以前本包拼的片永远查不出。
- 同一条片再导出会重画一次（画法变了），是新文件、新编号。

## [0.2.0] - 2026-12-11

协议换到 v0.5.79。

Host action: 要做数字人的主机配 `VIDEO_BOX_URL`、`VIDEO_BOX_TOKEN`（README「数字人」；`host.json` 的 `connections`）；不做的无新要求。`VIDEO_DATA_DIR` 保留。

### Added

- 数字人出片：`creative.order/1` 的场景标 `speaks` 时，那张图里的人在订单 `lease` 指的机器上把本条配音的对应一段说出来（盒子上的 H3 适配器，接口不改）。做不了就记 `not_made` 写原因，不拿静帧顶替；`lease` 还没好算在等。每条当场查口型和画出来的字，不过换 seed 重做（一次导出最多 3 条）；没查成的写“没查”，不算通过。结果多 `takes[]`（seed、机器用时、排队、结论），交付说明多 `takes[]`、`warnings`，`ai_generated` 为真。新 warnings：`take_check_failed`、`take_not_checked`、`take_long`；新常数见 `scripts/videolib/limits.json`（`speak_*`、`box_*`、`mouth_*`）。还没在真机上跑过。
- `export spend.quote/1` 的回话（不是合约文件）带 `speaks: true`：派开口段前认这个，旧版会交出不开口的静帧。
- 整条只有定妆照开口的片能做了：订单 `sources` 列定妆照出自的客户原照片或录像，交付说明按它声明素材。
- 依赖 `opencv-python` 钉到 4.12.0.88（和 `opencv-python-headless` 同版）：以前跟着 `rapidocr`、`scenedetect` 装到最新的 5.x，口型检查找脸用的 `CascadeClassifier` 在 5.x 里没有。装到没有它的 OpenCV 时口型记“没查”。
- 动词 `import ads.results/2 FILE`、`import creative.learnings/1 FILE`（#30，meta `p11_l`）：按合约校验后存进 `video.db`。`export recipe/2` 不给 `--results` 时用收下的结果，收过之后写出的配方就带 `results`。输赢整份存下，还没有读它的动词。
- 库结构多两张表 `results`、`learnings`（版本 2，打开时自动迁移，先备份）。
- 按订单出片的第一步：`import creative.order/1`，`export shelf.delivery/1 --batch ID --shelf DIR [--sources DIR]`。照订单的 `creatives[]` 用客户素材拼剪，程序画字幕、法定条，`ai_label` 为真时画右上角「AI生成」（字高不低于短边 5%）；交到素材架，做不出的写 `not_made`。订单没带 `creatives[]` 整单不做。结果的 `made[]` 每行带 `channel` 和 `ai_label_shown`。用到的配音、定妆照声明 `ai_generated` 的，交付说明照记。不配音、不生图。
- `export vrec.dissect/1` 把切点 `cuts.json` 和联系表放在结果旁边（读的人不进本包工作目录；#31、#33）。以前交过的结果，再导出一次就补上。
- `beats/1` 改用协议合约（原 `schemas/beats-1.schema.json` 删掉）；读数文件可带 `# beats/1` 首行。
- 订单里点名的配音（`voice.result/1`）和定妆照（`image.edit_result/1`）照用，读不到或字节不对整单不做；每条用 `voiceover` 指一条。
- 动词 `export video.reuse_result/1 --order FILE`：读 `video.reuse_order/1`，答这批重用镜头超没超单上的上限，什么也不存。`accepts` 加 `beats/1`、`video.reuse_order/1`。
- `creative.order/1` 带 `creatives[]` 的单可以没有 `recipe`，也不再查手上有没有这个形式；没有 `recipe` 的单交付说明不写 `recipe`。
- 动词 `export spend.quote/1`：本包能调的付费供应商，清单为空。
- `scenedetect` 钉到 0.7.2（0.6.7.1 下第二个切点读取器报 `'FrameTimecode' object has no attribute 'seconds'`，#31）。
- 依赖 `pillow`；画字要带中文的字体（`VIDEO_FONT` 可指），`doctor` 缺时给 warnings `text_font_missing`。
- 动词 `export recipe/2 --reading FILE --niche ID`（#29，岗位流程 13 的 `p13_B4`）：从拆解过的视频写配方。节拍由 Agent 或人照联系图和转写读（`beats/1`，`schemas/beats-1.schema.json`）；同类 = 段结构完全一致，两条起才成一个形式，只有一条的列在 `singles`；写过的形式保留编号、节拍和镜头。`--results` 给 `ads.results/2` 时每个形式写 `results`（自家的片满 3 条才给分数和名次，不要求两个客户），另回 `ranking`；没给就没有 `results`。每镜的制作路线写 `shots[].route`，字层样式写 `text_styles`。要先对每条视频跑 `export vrec.dissect/1` 和 `vrec.elements/1`。
- 核心工具 `recipe_write`、`recipe_rank`（`server/`）。
- 动词 `export remake.brief/1 --reading FILE --brief FILE`（#29，`p13_B5`）：一条拆过的视频写成复刻卡。判断（给谁看、每层是不是价值所在、产品做不做得到、选项）由 Agent 写；包挡住只有人能定的字段、缺层、媒体链接；逐镜制作路线按规则算（核心工具 `remake_route`），写 `shots[]`、`text_styles`，逐条照做的单写 `cuts_s`，并随结果返回客户要给什么。只发来文件、没有公开链接的对标写 `reference.video_sha256`。
- 配方的 `shots[].note` 里的制作路线也改由同一套规则算；`beats/1` 里不再填路线，填看得出的原片材料（`make`）。
- 复刻卡还没有的：评论和来源分析（不搬）、素材库存核对（等素材那一批）。
- 这一版没有：调色（没有测量代码）、字体和描边投影（没有测量代码）、音乐和音效（拆解不读）、钩子和打动点（合约有 `hook`、`appeals`，还没有读法，先不写）。
- 核心算法目录 `server/`（协议 12.22）和工具清单 `tools.json`，第一个工具 `shot_reuse`：一批片子和交付过的比，按镜头数算的重用比例超没超上限。动词见下面的 `video.reuse_result/1`。
- 参数 `shot_reuse_max_share`（调用方可传；默认值在 `server/data/`）。
- `doctor` 多一项 `core`：核心在这台主机上跑得起来。

### Changed（主机层）

- 主机层（`scripts/engines/host/`）换到引擎 main＠2b5c208：定时任务带上回话去处，`doctor` 报任务行，金额门移出引擎。本包代码不用改。

### Changed

- 拷贝多了核心目录的适配器和检查（`tools/server_call.py`、`tools/server_check.py`、`schemas/server-tools-1.schema.json`，协议 12.22）。
- 合约只动了本版还没写的部分：`shelf.delivery/1` 可选加 `placeholders`、`warnings`、`stop`、`batch_id`；`channels/1` 抖音／视频号过渡文件里 `ai_label` 改为 `declared`（上传时在平台后台勾选，不烧进画面）。现有动词的写法和输入都不用改。

## [0.1.4] - 2026-12-10

Host action: 无新要求，照 0.1.3 升级；`VIDEO_DATA_DIR` 保留。
Release kind: feature

协议换到 v0.5.57（ug/base/protocol#99、#94、#101 的合约改动；本仓 #27）。

### Added

- `skill-pack.toml` 加 `[effects]`（协议 12.19，P21）：上架（`export shelf.delivery/1`）给成片定素材编号，算 `write`，读回用 `export ads.creatives/1`；其余动词都只在本包数据目录和交换目录留东西，算 `read`。
- 拷贝里多了 `contracts/interim/channels-1.cn-video.json`（抖音／千川、视频号的过渡规格）：渠道岗位还没交 `channels/1` 时，用 `import channels/1` 读它；渠道岗位交了以它为准。
- 拷贝里多了 `vrec.sentences/1`、`recipe.slots/1`（都是 `video:planned`，这一版没有动词，不进收交清单）。

### Changed

- `remake.brief/1` 允许照原片复刻（`options[].kind: verbatim`，可以带原台词），`shelf.delivery/1` 交付带 `verbatim_of`、改版重交带 `replaces`：本包还没有做简报的动词，这一版只换合约。
- `channels/1` 的 `count_rule` 多了 `utf8_bytes`：本包现在只比画幅、时长、大小、声音和容器，不比文字长度，代码不用改。

## [0.1.3] - 2026-12-09

Host action: 从 GitHub 装：`zylos add zylos-ug/cap-video`，以后 `zylos upgrade cap-video`；`VIDEO_DATA_DIR` 保留。
Release kind: feature

### Added

- 发版：`vX.Y.Z` 标签的流水线在全部检查通过后，把这一版发到 GitHub 的 `zylos-ug/cap-video`（引擎 kit 的 `ci/host-release.gitlab-ci.yml`，ug/base/protocol#91）；`skill-pack.toml` 加 `[publish]`。
- 带上引擎的 kit（`scripts/kit/`）和主机层（`scripts/engines/host/`），从引擎 v0.4.0 拷贝；装机用的命令、钩子和 SKILL.md 头由发版时从 `host.json` 生成，不进仓库。

## [0.1.2] - 2026-12-09

Host action: 无新要求，照 0.1.1 升级；`VIDEO_DATA_DIR` 保留。
Release kind: fix

`host.json` 去掉 `migrations.database`：主机层还没做库的备份和迁移（agent-flow/engine#37），带着这一项，`registry/host.py check` 会整份拒收。

### Fixed

- `host.json` 不再声明 `migrations.database`。`db migrate` 动词还在，可以提前手动跑；不跑也行，每个动词连库时先迁移（迁移前整库备份）。等主机层支持再把声明加回来。

## [0.1.1] - 2026-12-08

Host action: none

### Added

- 根目录 `host.json`（`agent-flow.host/1`，协议 12.18）：安装名 `cap-video`，主机链接的命令 `openmax-video`。

### Changed

- 协议拷贝升到 v0.5.36。
- `scripts/video.py` 带可执行位；tag 流水线多核对 `host.json` 的 `version`。

## [0.1.0] - 2026-12-08

Host action: 用 Python 3.10–3.13；装 `ffmpeg`/`ffprobe`；`python3 -m pip install -r requirements.txt`；给 `VIDEO_DATA_DIR` 一个绝对路径（升级时保留这个目录）；跑 `python3 scripts/video.py db migrate`、`pull speech_model`、`doctor`。
Release kind: milestone

第一个带版本号的版本。安装入口归引擎主机层，还没做。

### Added

- 动词 `export`（`shelf.delivery/1`、`ads.creatives/1`、`adcut.delivery/1`、`vrec.dissect/1`、`vrec.elements/1`）、`import channels/1`、`pull speech_model`、`doctor`、`db migrate`。
- 自有库 `video.db`，结构版本 1（`PRAGMA user_version`）。迁移只加不删；库里有东西就先整库备份到数据目录（`video.db.v<旧版本>.<时间>.bak`）；重跑不改任何东西；比代码新的库拒绝（`db_newer`），迁移失败回滚（`migration_failed`）。
- `doctor`：只有必需项（协议拷贝、数据目录和库、方法常数、`ffmpeg`、`ffprobe`）会让它不过；可选读取器和语音模型缺了是 `warnings`。
- `db migrate` 回 `{version, from, to, backup}`。
