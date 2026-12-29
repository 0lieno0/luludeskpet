# Lulu Desktop Pet 🦫

水豚噜噜桌面宠物。一个 Windows 优先的小型桌宠应用，会在桌面底部走来走去、被你拎起来、落下、睡觉、换形象，也会在右键菜单和系统托盘里提供常用操作。

> 适合想要一个轻量、可爱、开箱即用的桌面陪伴小工具。

> **来源说明**：本项目基于 [north-cell/lulu_DeskTopPet](https://github.com/north-cell/lulu_DeskTopPet)（原作者 **north-cell**）修改而来，原始代码与形象素材版权归原作者所有；详细署名与许可提示见 [NOTICE.md](NOTICE.md)。

## 演示视频 🎬

<video src="assets/demo/play.mp4" controls width="720">
  你的浏览器不支持视频播放，可以直接打开 assets/demo/play.mp4 查看。
</video>

[查看演示视频](assets/demo/play.mp4)

## 下载使用 🚀

### 方式一：下载打包版 📦

推荐普通用户使用打包版，不需要安装 Python。

1. 打开项目的 GitHub Releases 页面。
2. 下载最新版本里的 `LuluDesktopPet.rar`。
3. 解压整个压缩包。
4. 进入解压后的 `LuluDesktopPet/` 文件夹。
5. 双击运行 `LuluDesktopPet.exe`。

注意：不要只把 `LuluDesktopPet.exe` 单独拖出来运行。这个程序依赖同目录下的 `_internal/`、`assets/`、`config/` 等文件夹，必须保持整个文件夹结构完整。

如果 Windows SmartScreen 提示风险，可以点“更多信息”，再选择“仍要运行”。这是未签名个人应用常见提示。

### 方式二：从源码运行 🛠️

适合开发者或想自己改素材、改逻辑的用户。

```powershell
git clone https://github.com/0lieno0/luludeskpet.git
cd luludeskpet

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python -m lulu_pet
```

也可以直接运行：

```powershell
python run_lulu_pet.py
```

## 怎么玩 🎮

- 左键单击：触发一次互动。
- 左键拖拽：把噜噜拎起来；松手后噜噜会下落回桌面底部。（拖拽中显示 #4 `640 (1).gif`）
- 双击：播放一个噜噜动图表情包。
- 右键：打开菜单，可以进入专注模式、玩小游戏、休息、签订契约、隐藏/显示、暂停移动、保持置顶、退出。
- 右键 `专注模式`：开始专注或查看学习记录。
- 右键 `小游戏`：打开“打噜鼠”、“贪吃噜”、“2048噜”、“Flappy Lulu”或“合成大噜噜”。
- 右键 `签订契约`：输入你希望噜噜称呼你的名字。之后气泡里原本的 `shouting` 会替换成这个称呼。
- 右键 `检查更新`：从 GitHub Releases 检查新版本，一键下载、校验并自动替换重启；更新弹窗可按住标题栏或空白处拖动。
- 右键 `更换形象`：在多个噜噜形象之间切换。当前包含“游泳噜噜”、“睡衣噜噜”、“得瑟噜噜”、“小鸭噜噜”、“小象噜噜”、“野人噜噜”、“粉嘟嘟噜”和“霸王龙噜”。
- 右键 `形象大小`：可选迷你（60%）、小（80%）、标准（100%）、大（125%）、特大（150%），或点“自定义大小…”拖动滑块在 50%–500% 之间连续调节，调节结果会保存；大小弹窗默认在屏幕中央，可按住空白处拖动。
- 右键 `局域网小伙伴`：同一 Wi-Fi 下自动发现也在用噜噜的朋友；可以「戳一戳」「逗噜棒」「发消息…」「过去串门」。戳一戳、逗噜棒和消息会在对方形象上方直接冒泡，不需要确认；戳一戳会先冒泡 7 秒，气泡消失后桌宠才在全屏范围内随机弹跳乱飞约 10 秒再落回地面；逗噜棒则让桌宠追着屏幕上的红点跑约 8 秒（保持当前形象和大小）；「过去串门」会先弹同意/拒绝窗口，串门时会连你当前的形象和形象大小一起带过去（当前是自定义形象时还会把图片本身一起传给对方，对方不用先导入）。专注模式下自动回绝并提示对方“正在专注”。
- 系统托盘图标：也可以打开显示/隐藏、专注模式、休息、签订契约、暂停移动、置顶、开机自启动、退出等操作。

### 签订契约 💌

- 通过噜噜右键菜单或系统托盘菜单选择 `签订契约`。
- 在弹窗里输入最多 12 个字符的称呼，例如你的名字、昵称或代号。
- 确认后，噜噜会把气泡台词里的 `shouting` 替换成你的称呼。
- 称呼会立即保存（退出时再兜底保存一次），下次启动仍然生效。
- 打包运行时配置保存在 `%APPDATA%\LuluDesktopPet\settings.json`，替换/升级 `LuluDesktopPet` 文件夹不会丢失；首次启动会自动从旧版 `_internal/config/settings.json` 迁移。
- 如果取消弹窗，或输入空白内容，原来的称呼不会改变。
- 当前选中的形象（包括图库里的任意一张）也会一起保存，下次打开直接沿用，不用重新设置。

### 局域网互动 📡

两台电脑连在**同一个 Wi-Fi / 局域网**、都打开了噜噜，就能互相串门互动，不需要服务器、账号或房间暗号：

- 右键菜单（托盘菜单也有）→ `局域网小伙伴`：自动列出附近的小伙伴，显示昵称和状态（在线 / 专注中 / 休息中）。没看到时点 `刷新小伙伴`。
- 对某个小伙伴可以执行：
  - `戳一戳`：对方桌宠先在形象上方冒泡 7 秒（气泡消失或点 × 关闭后），再保持当前形象（不切换表情或其他形象）在全屏范围内随机弹跳乱飞约 10 秒（上下左右都随机变向，撞到屏幕四边反弹，最后自然落回地面），不需要确认；同时你的桌宠也会收到「已戳了戳…」的回应。对方在休息时会被戳醒，专注模式则直接拒绝。
  - `逗噜棒`：对方桌宠上方冒泡「某某拿着逗噜棒逗你玩～」，同时屏幕上出现一颗会移动的红点，对方桌宠保持当前形象和大小，贴着地面追着红点的方向来回跑并小跳约 8 秒，不需要确认；红点会在 8 秒后消失，桌宠自然回到待机。对方在休息时会被逗醒，专注模式则直接拒绝。
  - `发消息…`：输入最多 60 字的一句话，对方桌宠直接在形象上方冒泡显示 `「你的昵称」对你说：…`，不需要确认；气泡会停留 10 秒，右上角 × 可随时手动关闭。
  - `过去串门`：对方点同意后，你的噜噜会带着你的当前形象和当前形象大小（50%–500%）去他的桌面上散步约 18 秒再离开（不会抢他桌宠的控制权）；刚入场会先显示 2 秒 #126 默认形象，再切换成你的当前形象。如果当前是自定义形象，会把图片原始字节随请求一起带过去（最大 25MB，带 SHA-256 校验，接收方在内存里直接播放，不写入对方 custom 目录/图库）；对方形象调得很大时，串门窗口会自动收缩到不超过对方屏幕可用区域；旧版本对方不认大小字段时按 100% 显示。
- 戳一戳、逗噜棒和消息直接生效、不弹确认窗；只有 `过去串门` 会先弹窗，对方点 `接受` 才生效，点 `拒绝` / `×` 就什么都不会发生。除串门携带的自定义形象图片外只接收文本和固定动作，不接收其他文件或链接；每个小伙伴 30 秒内最多打扰 4 次。
- 专注模式期间自动拒绝所有请求，并告诉对方“正在专注，晚一点再找 TA”。
- 首次使用 Windows 会弹防火墙提示，请勾选 **专用网络** 并允许，否则同一 Wi-Fi 下的朋友发现不到你；如果路由器开启了“AP 隔离/访客网络隔离”，也会互相看不到。
- `我的昵称：…` 可以改自己在小伙伴列表里显示的名字（重复安装/升级不会改变身份）。
- 弹窗默认显示在屏幕中央，按住窗口空白处即可拖动，不会固定挡在右下角的桌宠上。
- 所有通信只在本机局域网内（UDP 广播发现 + TCP 直连收发），不经过外网；消息只在气泡里显示，不写入聊天记录。身份和昵称保存在 `lan.json`（源码运行时在 `config/`，打包版在 `%APPDATA%\LuluDesktopPet\`）。

### 检查更新 🔄

- 在右键菜单或托盘菜单点 `检查更新`，噜噜会读取 GitHub Releases 里的 `latest.json` 清单并与当前版本比较。
- 有新版本时显示版本号、更新说明和安装包大小；点 `立即更新` 后会下载更新包、校验 SHA256、解压并自动重启完成替换。
- 更新过程由独立的小工具 `LuluUpdater.exe` 执行：等待旧进程退出，**直接覆盖 `LuluDesktopPet.exe` 所在的原目录**（旧版本临时改名为同级 `LuluDesktopPet.old`，复制校验通过并重启成功后删除；失败会自动回滚，改名恢复失败时改为逐文件复制恢复）；下载中断/取消不会留下半截文件。
- 首次使用前请先把 zip **完整解压到一个固定文件夹**再运行 `LuluDesktopPet.exe`：如果在压缩包里直接双击运行，程序实际运行在系统临时目录，更新也会装到临时目录，清理后原位置会变空。
- 更新不会清除 `%APPDATA%\LuluDesktopPet\settings.json`，当前形象和契约名会保留。
- 更新源为 `https://github.com/0lieno0/luludeskpet/releases/latest/download/latest.json`（写在 `lulu_pet/update_config.py`；可用环境变量 `LULU_UPDATE_MANIFEST_URL` 临时覆盖）。
- 检查更新和下载都内置了镜像回退：GitHub 直连失败时会自动依次尝试 `gh-proxy.com`、`ghfast.top`；下载下来的更新包仍必须通过 `latest.json` 里的 SHA256 校验，校验不过会继续换线路。
- 从旧版升级到带自动更新的第一版时，需要先把包含 `LuluUpdater.exe` 的新版 zip 手动发给朋友一次；之后在 GitHub Releases 发布新版本即可被“检查更新”发现。
- 下载缓存位于 `%LOCALAPPDATA%\LuluDesktopPet\updates\v<版本>`，成功替换后自动清理；日志写入 `update.log`。若更新失败后原目录为空，旁边会留有完整的 `LuluDesktopPet.old` 备份，把它改名为 `LuluDesktopPet` 即可恢复旧版本。

### 专注模式 🍊

- 通过噜噜右键菜单或系统托盘菜单进入专注模式。
- 进入后噜噜会回到屏幕右下角，停止移动，并暂时不允许拖拽。
- 噜噜头顶上方会出现一个小橘子计时器，从 `00:00` 开始正计时。
- 双击小橘子计时器，或在右键/托盘菜单选择 `结束专注模式`，即可退出。
- 专注满 1 分钟后会写入学习记录，可在 `专注模式` 菜单里查看。
- 专注期间，普通拖拽、双击表情包和小游戏入口不会打断专注状态。

### 小游戏 🕹️

小游戏统一放在右键菜单和系统托盘菜单的 `小游戏` 子菜单里。进入小游戏时，桌宠会临时隐藏并暂停移动；游戏结束或关闭后，会恢复到进入前的显示/隐藏和移动状态。专注模式期间不会显示小游戏入口，避免破坏专注状态。

当前包含：

- `打噜鼠`：全屏反应类小游戏。噜噜会随机出现在屏幕不同位置，需要在短时间内点击命中；结算页显示命中、漏掉、准确率、最高连击和最高纪录。
- `贪吃噜`：全屏贪吃蛇玩法。蛇头是噜噜，食物和身体是小桔子；方向键或 WASD 控制移动，吃到小桔子后增长，撞墙或撞到自己后结算。
- `2048噜`：经典 4×4 2048 玩法。方向键或 WASD 滑动方块，相同数字合并加分；达到 2048 后可继续挑战更高分。
- `Flappy Lulu`：像素鸟玩法。点击 `START` 后开始，空格或鼠标左键控制像素噜噜上跳，穿过绿色管道得分，碰撞后结算。
- `合成大噜噜`：窗口 420×640 居中可拖动（拖标题栏移动），右上角 `×` 可随时关闭游戏；鼠标或 `←/→`、`A/D` 移动落点，左键或空格投放，同一位置 0.6 秒内不能连续投放。两只同级圆球相撞（贴在一起、相距约 1 像素内也算碰到）合成为高一档形象，落地和碰撞更有弹性，合成与撞击时带果冻般的挤压回弹；只靠单颗球托着的球会顺着球面滑下去（不会悬空卡住），被两侧球夹住的凹槽里能停稳，共 11 档，从迷你一路合到 Lv.11「摩托噜噜」500% 巨型噜噜（首次达成额外 +200 并撒花）。得分 = `10×(新等级−1)`，1.5 秒内连续合成触发连击，倍率最高 ×2.0。球顶越过顶部红色虚线、球体基本静止（投放或刚合成后 1.2 秒内不判定）连续满 1.5 秒即结算；球落回线下计时清零。结算展示本局分数、最高分、最高等级、最高连击与新纪录，记录保存在 `config/merge_lulu_records.json`。

## 功能特性 ✨

- 🪟 透明无边框桌宠窗口
- 🐾 桌面底部自动行走、跑步、睡觉
- 🤏 拖拽后自然下落，拎起和下落时使用专属噜噜形象
- 🎞️ 双击按素材顺序播放透明 GIF 表情包
- 🍊 专注模式：右下角陪伴、随机间隔专属动画、小橘子正计时、学习记录、结束感谢气泡
- 💬 气泡台词：支持用 `shouting` 占位符生成专属称呼
- 💌 签订契约：用户可以在菜单里自定义噜噜对自己的称呼
- 🕹️ 小游戏：打噜鼠、贪吃噜、2048噜、Flappy Lulu、合成大噜噜
- 📌 右键菜单和系统托盘菜单，支持暂停移动、保持置顶和开机自启动
- 👕 可切换游泳、睡衣、得瑟、小鸭、小象、野人、粉嘟嘟、霸王龙等多种形象
- 📏 形象大小可调：右键“形象大小”选预设档位，或拖动滑块在 50%–500% 之间调节，重启后保留
- 📡 局域网互动：同一 Wi-Fi 自动发现小伙伴，戳一戳先在对方桌宠上方冒泡 7 秒、气泡消失后把对方桌宠戳得满屏弹跳乱飞，逗噜棒让对方桌宠追着红点跑 8 秒，发消息直接在对方形象上方冒泡（10 秒可关闭），过去串门经同意后带着当前形象（自定义形象也会一起带过去）和形象大小上门
- 🍂 暖棕色噜噜风格菜单
- 📦 PyInstaller 打包支持

## 系统要求 💻

打包版：

- Windows 10/11
- 不需要手动安装 Python

源码运行：

- Windows 10/11
- Python 3.10+
- PySide6

## 自己打包 🧰

如果你想从源码生成 Windows 可执行版本：

```powershell
pip install -r requirements.txt
pyinstaller lulu-pet.spec
```

打包完成后，结果会生成在：

```text
dist/LuluDesktopPet/
```

## 素材与配置 🎨

主要素材目录：

```text
assets/lulu_transparent_gifs/
assets/lulu_FocusMode/
```

配置文件：

- `assets/manifest.json` 可配置动作素材和台词。
- 设置文件保存窗口大小、置顶、说话间隔、边缘限制、开机自启动、移动速度、契约称呼、当前形象（`character_file`）、形象大小（`character_scale_percent`，50–500，默认 100）以及喜欢的形象自动轮播（`favorite_rotate_enabled`，默认 false；`favorite_rotate_seconds`，3–3600 秒，默认 10）。源码运行时位于 `config/settings.json`；打包版位于 `%APPDATA%\LuluDesktopPet\settings.json`（首次启动会迁移旧 `_internal/config/settings.json`），退出时以及更换形象/调整大小/签订契约时写入。局域网身份与昵称保存在同目录的 `lan.json`（`peer_id` + `display_name`）。
- 更新配置文件：`lulu_pet/update_config.py` 保存 GitHub Releases 的 `latest.json` 地址；`scripts/publish_update.py` 用于生成清单和上传 GitHub Releases；`lulu-updater.spec` 用于打包 `LuluUpdater.exe`。
- `config/focus_records.json` 保存专注模式学习记录。
- `config/*_records.json` 保存各小游戏最高纪录；这些文件由游戏运行时按需创建。

更换形象菜单使用 `assets/lulu_transparent_gifs/` 下的透明 GIF。默认形象、游泳形象、睡衣形象和新增形象入口在 `lulu_pet/pet_window.py` 中维护（当前默认/主形象为 `qq_lulu_12.gif`，即编号 #126；“得瑟噜噜”为原版默认形象 `lulu_transparent_09.gif`，编号 #111；拖拽/下落形象为 `640 (1).gif`，即编号 #4；当菜单勾选“暂停移动”时，拖拽不切换形象（保持当前主形象），松手后停在原地不下落）。菜单里的“全部形象（N个）…”会打开 `lulu_pet/character_gallery.py` 的缩略图选择窗，自动收录 `assets/lulu_transparent_gifs/` 中的全部 GIF，编号与确认图一致（映射见 `assets/character_index.json`）；点击卡片即时换形象且窗口保持打开，可连续点选，点“关闭”或右上角 × 退出；采用方案 C 界面：顶部「我的置顶」收藏条按喜欢顺序显示圆形头像，点一下直达该形象，右侧「自动轮播」开关与间隔秒数（3–3600 秒，默认 10 秒，保存在 `settings.json` 的 `favorite_rotate_enabled` / `favorite_rotate_seconds`）控制桌宠在喜欢的形象之间按顺序循环切换（专注模式/休息/拖拽/小游戏时不打扰，手动切换会重新计时）；卡片平时干净，鼠标悬停才浮出右上角 ♥（喜欢，已喜欢的实心长显）和自定义卡片心形正下方的 ×（同一列右对齐；删除，弹窗二次确认，默认停在「取消」，删除前先把当前形象切回默认再删文件，正在播放的自定义 GIF 也能删掉，删除当前形象自动切回默认形象），喜欢后置顶到最前（最近喜欢的在最前，再点一次取消恢复原位），置顶卡片带金边和「置顶」小标；收藏记录保存在桌宠目录的 `config/character_favorites.json`（打包版在 `LuluDesktopPet\_internal\config\`，源码版在 `config/`，不占 C 盘用户目录）；图库最底部的「添加自定义」卡片可让用户从电脑里选 GIF / PNG / JPG / WebP 图片作为自定义形象（支持按住 Ctrl / Shift 一次多选，整套微信表情可一次全部导入）（复制到桌宠目录的 `config/characters/`，打包版在 `LuluDesktopPet\_internal\config\characters\`，升级覆盖时保留，重名或与内置同名会自动加序号），自定义形象同样支持喜欢置顶和轮播；旧版存放在 `%APPDATA%\LuluDesktopPet\` 的自定义形象和收藏会自动迁移过来。另外仍可在 `EXTRA_CHARACTER_GIFS` 里补充常用快捷入口。

项目结构：

```text
lulu_pet/        应用代码
lulu_pet/games/  小游戏窗口与规则逻辑
assets/          桌宠素材和动作配置
config/          本地设置和运行时纪录
tests/           单元测试
scripts/         素材处理和辅助脚本
```

## 发布与自动更新

1. 确认本版本改动、测试通过并合并回 `lulu`，递增 `VERSION` / `lulu_pet/__init__.py` / `pyproject.toml` 并打 tag。
2. 打包主程序：`.venv/Scripts/python.exe -m PyInstaller lulu-pet.spec --noconfirm --distpath dist_v版本 --workpath build_v版本`。
3. 打包更新助手：`.venv/Scripts/python.exe -m PyInstaller lulu-updater.spec --noconfirm --distpath dist_updater --workpath build_updater`，把 `dist_updater/LuluUpdater.exe` 放到 `LuluDesktopPet/LuluUpdater.exe`。
4. 压缩整个 `LuluDesktopPet/` 目录为 zip（顶层必须是 `LuluDesktopPet/`，里面包含 `LuluDesktopPet.exe`、`LuluUpdater.exe` 和 `_internal/`）。
5. 更新源已配置为 `https://github.com/0lieno0/luludeskpet/releases/latest/download/latest.json`，对应公开仓库 `0lieno0/luludeskpet`。
6. 发布新版本（优先用 `GITHUB_TOKEN`；未设置时自动读取本机 Git 凭证管理器里已登录的 GitHub 凭据，可先执行 `git credential-manager github login` 一次登录）：

```bash
.venv/Scripts/python.exe scripts/publish_update.py \
  --repo 0lieno0/luludeskpet --version 1.21 \
  --zip D:/lulu/north-cell-release/LuluDesktopPet-v1.21.zip \
  --notes "更新说明" --publish
```

也可以用 `GITHUB_TOKEN=你的token` 临时覆盖。脚本会在 GitHub 创建/复用 `v1.21` Release，上传 `LuluDesktopPet-v1.21.zip` 和 `latest.json`；朋友端点击 `检查更新` 即可同步。只生成 `latest.json` 不上传时去掉 `--publish` 即可。

没有登录凭据时也可以在 GitHub 网页手动发布：进入仓库的 Releases → 新建 `v1.21` 标签的 Release（不要勾选 prerelease）→ 上传 `LuluDesktopPet-v1.21.zip` 和 `latest.json` 两个附件 → Publish release。`releases/latest` 会自动指向这个版本。

## 版本管理

- 主分支固定为 `lulu`，只接受验证通过后的合并；所有更新都从 `lulu` 切出功能分支开发。目前版本号记录在 `VERSION` 文件与 Git tag 中（初始版本 `v1.00`，当前 `v1.21`）。
- 工作流程：
  1. 从主分支切新分支：`git switch lulu && git switch -c feat/xxx`
  2. 开发并运行测试：`QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe -m unittest discover -s tests`
  3. 确认无误后合并回主分支：`git switch lulu && git merge --no-ff feat/xxx`
  4. 视需要递增版本号并打 tag（如 `v1.01`），打包产物放进 `north-cell-release/`（不纳入 Git，`build*/`、`dist*/` 已忽略）。
- 打包目录 `dist*/`、`build*/`、虚拟环境 `.venv/`、运行时记录 `config/*_records.json` 均不提交。

## 来源与致谢

本项目是 **north-cell** 的水豚噜噜桌宠 [north-cell/lulu_DeskTopPet](https://github.com/north-cell/lulu_DeskTopPet) 的衍生版本：

- 原始应用代码（`lulu_pet/` 下的桌宠窗口、拖拽/下落、专注模式、小游戏、菜单等）与全部形象素材（`assets/` 下 138 个透明 GIF、演示视频等）均由原作者 **north-cell** 创作，版权归原作者所有。
- 本仓库由 `0lieno0` 维护，在原项目基础上新增了自定义形象、喜欢置顶与轮播、图库改版、局域网串门（含自定义形象传递）、自动更新与发布流程等改动（见 Git 历史与 Release 说明）。
- 上游仓库目前**没有附带 LICENSE 文件**，因此本项目不对上游代码与素材重新声明许可；在未取得原作者许可前请勿用于商业分发或公开二次分发，并保留本说明与上游链接。完整说明见 [NOTICE.md](NOTICE.md)。

## 说明 📌

这是一个偏个人向、轻量级的桌宠项目，目标是“下载后能直接陪你待在桌面上”。目前不包含 Live2D、语音、AI 聊天或插件市场。

素材请按你的使用场景确认授权后再公开分发。
