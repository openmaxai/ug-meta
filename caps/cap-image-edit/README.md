# cap-image-edit

用本机算法处理成品图（不画新内容，不付费）：给缺 4:5、9:16 的图补尺寸、把商品图贴进另一张图，给投放等岗位用。

## 安装

本包发布在 GitHub `zylos-ug/cap-image-edit`。在客户主机上先装它依赖的、要主机另装的能力（如有），再装本包：

```
zylos add zylos-ug/cap-image-edit --upstream-config direct --yes
```

装完验一下：`openmax-image-edit doctor --json`，每项都过、`ok` 为 true。它不联系核心判断服务（那一项写着「没有实测」）；设了钥匙要连服务一起查，跑 `openmax-image-edit doctor --live --json`。

要配的设置：核心判断服务的钥匙 `UG_MCP_KEY_IMAGE_EDIT`（选填，向给你装包的人要），只有按改图单改图（`export image.edit_result/1`）要它；补尺寸（`--fit`）、`place`、`headline` 不要。没设也能装：`doctor` 过，`warnings` 里的 `core_key_missing` 写明哪些命令要它。设法：在本包的文件夹里跑 `python3 scripts/host.py connections set UG_MCP_KEY_IMAGE_EDIT --stdin`，钥匙从标准输入给。

## 依赖的能力

没有。

## 怎么用

对 Agent 说「给这张图补 4:5 和 9:16」。命令是 `openmax-image-edit export shelf.delivery/1 --fit …`，三步的用法看 [SKILL.md](SKILL.md)。把商品图贴进另一张图用 `openmax-image-edit place`，让产品按真实大小站在场景里也是它。图上面加标题用 `openmax-image-edit headline`。换白底或纯色底、贴不是透明底的商品图，先跑一次 `openmax-image-edit pull background-model`（1.1 GB，主机要有约 10 GB 空闲内存，一张三到六分钟）。

## 开发

- 开发在源仓里做，先读源仓的 `AGENTS.md`（它不随包发出去）。`make install-tools` 装好环境，`make ci` 跑全部检查。
- 发版：`VERSION`、`host.json`、`CHANGELOG.md` 写好新版本，合进 main 后打 tag `vX.Y.Z`，流水线把包发到 GitHub `zylos-ug/cap-image-edit`。
- CI 里不在 `make ci` 的作业：`mr-title`（只在 MR 流水线跑，要读 MR 的标题）、发版作业（只在 tag 流水线跑）。
