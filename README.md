# Fake Player Manager — MCDReforged 假人管理插件

[![GitHub Release](https://img.shields.io/github/v/release/itooken/FakePlayerManager)](https://github.com/itooken/FakePlayerManager/releases)
[![License](https://img.shields.io/github/license/itooken/FakePlayerManager)](LICENSE)
[![MCDR](https://img.shields.io/badge/MCDReforged-%3E%3D2.0-blue)](https://docs.mcdreforged.com/)

基于 [MCDReforged](https://docs.mcdreforged.com/) 与 [Carpet](https://github.com/gnembon/fabric-carpet) `/player` 命令的假人管理器。

插件把假人当作「有身份的托管对象」：名字、维度、游戏模式、位置、朝向、备注、是否开机自动上线都保存在本地 JSON 里；生成/击杀是否成功由**服务端控制台日志**确认（Carpet 假人不会触发 MCDR 的 `player_joined` 事件，插件直接解析 `xxx[local] logged in with entity id ...` 与 `xxx lost connection: ...`），而不是发完命令就当成功。

聊天栏里直接输入 `!!fpm` 会得到一个可点击的面板，列表、详情、组、动作都能用按钮完成；假人组可以一次上线整组假人，并为组记录「上线后自动右键/攻击/潜行」等动作（参考 [BotKikai](https://github.com/Jerry-FaGe/MCDR-BotKikai) 的交互方式）。

## 功能

- `!!fpm` 聊天栏面板：列表/详情/组/按钮全部可点击（`run_command` 直接执行，新建组等用 `suggest_command` 填入聊天框）
- 可编辑中文显示名：假人、假人组、组员都可以设置 `display_name`，列表/详情/组面板显示成 `中文名 (真名)`；生成与操作仍使用真名
- 假人组：一个组记录多个假人及其各自的位置/朝向/维度/模式，`group start` 一键全部上线、`group stop` 一键全部下线
- 组动作记录：`group action add <组> use continuous interval 20 delay 1`，成员上线后按延迟自动执行（use / attack / jump / sneak / drop / hotbar 之外的简单动作等）
- `!!fpm spawn` 生成假人并记住配置，`kill` 击杀并遗忘，`respawn` 按保存的配置重启
- 服务端开服后自动上线 `auto_respawn: true` 的假人（延迟可配）
- 完整的 Carpet 控制：`use` / `attack`（once / continuous + interval）、移动、转向、传送、切维度/游戏模式、快捷栏、shadow、备注
- 切维度/游戏模式时自动 kill → 等离开 → 按新设置重新生成（Carpet 没有在线修改维度/模式的命令）
- 所有 reply 文案中英双语（跟随 MCDR 语言），命令树带权限节点与 Tab 补全
- 生成/击杀有超时保护：8 秒（生成）/ 5 秒（击杀）内没等到日志就给出警告，不会静默卡住
- Carpet 的报错（名字冲突、语法不合法、未知维度、真人不能操控等）会被捕获，回传给发起命令的人
- `!!fpm reload` 热重载 `config.json`，无需重启 MCDR

## 环境要求

| 组件 | 要求 |
| --- | --- |
| MCDReforged | >= 2.0（开发/测试用 2.16.3） |
| Python | >= 3.9（开发/测试用 3.14） |
| Minecraft 服务端 | Fabric / 原版 + Carpet（`/player` 命令需要 Carpet 1.4+） |
| 服务端核心 | 原版 / Fabric（MCDR 的 `vanilla_handler`） |

## 安装

### 方式一：下载发布包（推荐）

从 [GitHub Releases](https://github.com/itooken/FakePlayerManager/releases/latest) 下载 `FakePlayerManager-v1.2.0.mcdr`，放进 MCDR 的 `plugins/` 目录，执行 `!!MCDR reload plugin fake_player_manager`（或重启 MCDR）。

### 方式二：自行打包

```bash
mcdreforged pack -i plugin -o dist
# 生成 dist/FakePlayerManager-v1.2.0.mcdr
```

把 `.mcdr` 文件丢进 MCDR 的 `plugins/` 目录，执行 `!!MCDR reload plugin`。`mcdreforged.plugin.json` 里的 `resources: ["lang"]` 保证 `lang/` 会被打进归档（漏掉它的话 `.mcdr` 里就没有翻译）。

### 方式三：目录插件

把本仓库的 `plugin/` 目录整个复制到 `plugins/fake_player_manager/`：

```
plugins/
└── fake_player_manager/
    ├── mcdreforged.plugin.json
    ├── lang/
    │   ├── en_us.yml
    │   └── zh_cn.yml
    └── fake_player_manager/
        ├── __init__.py
        ├── carpet.py
        ├── commands.py
        ├── config.py
        ├── manager.py
        ├── models.py
        ├── store.py
        └── ui.py
```

> 插件文件夹的名字可以随意，但里面的 Python 包必须叫 `fake_player_manager`。

## 配置

首次加载后生成 `config/fake_player_manager/config.json`（缺失的键会自动补全）：

```json
{
  "permission_levels": {
    "list": 0,
    "spawn": 2,
    "control": 2,
    "remove": 2,
    "group": 2,
    "group_delete": 3,
    "reload": 3
  },
  "limits": {
    "max_fake_players": 20,
    "name_pattern": "^[A-Za-z0-9_]{1,16}$",
    "max_groups": 20,
    "max_group_members": 16,
    "max_group_actions": 8,
    "group_name_pattern": "^[A-Za-z0-9_-]{1,24}$"
  },
  "defaults": {
    "dimension": "overworld",
    "gamemode": "survival",
    "auto_respawn": true
  },
  "timeouts": {
    "spawn_seconds": 8.0,
    "control_seconds": 5.0
  },
  "behavior": {
    "auto_spawn_on_server_startup": true,
    "auto_spawn_delay_seconds": 3.0,
    "respawn_after_unexpected_leave": false,
    "reply_control_commands": true,
    "control_error_window_seconds": 10.0,
    "group_spawn_interval_seconds": 0.25,
    "group_action_default_delay_seconds": 1.0,
    "group_action_max_delay_seconds": 60.0
  }
}
```

| 键 | 说明 |
| --- | --- |
| `permission_levels.*` | 各动作所需 MCDR 权限等级（0 guest / 1 user / 2 helper / 3 admin / 4 owner），非法值自动钳制 |
| `limits.max_fake_players` | 托管假人上限（1–200） |
| `limits.name_pattern` | 假人名字的 Python 正则；非法正则回退默认值 |
| `defaults.*` | 新假人的默认维度 / 游戏模式 / 是否开机自动上线 |
| `timeouts.spawn_seconds` | 等待控制台出现 `xxx[local] logged in with entity id` 的超时 |
| `timeouts.control_seconds` | 等待控制台出现 `xxx lost connection: ...` 的超时 |
| `behavior.auto_spawn_on_server_startup` | 开服后自动上线托管的假人 |
| `behavior.auto_spawn_delay_seconds` | 开服后等待多久再上线（给区块/模组留时间） |
| `behavior.respawn_after_unexpected_leave` | 假人意外掉线（非本插件击杀）时是否 2 秒后自动重生成 |
| `behavior.reply_control_commands` | 控制类命令是否回显实际发送的 Carpet 命令 |
| `behavior.control_error_window_seconds` | Carpet 的无名字报错回传给最近控制者的时间窗 |
| `permission_levels.group` | 组管理（创建/增删成员/整组上下线/动作）所需权限 |
| `permission_levels.group_delete` | 删除组的额外权限（默认 admin） |
| `limits.max_groups` / `max_group_members` / `max_group_actions` | 组数、每组成员数、每组动作数上限 |
| `limits.group_name_pattern` | 组名正则（默认允许字母、数字、`_`、`-`，1–24 字符） |
| `behavior.group_spawn_interval_seconds` | 整组上线时两次 `/player spawn` 之间的间隔 |
| `behavior.group_action_default_delay_seconds` | `group action add` 未给 `delay` 时的默认延迟 |
| `behavior.group_action_max_delay_seconds` | 动作延迟上限（0–60 秒） |

## 命令

根命令 `!!fpm`，权限见配置。`<...>` 必选，`[...]` 可选。

| 命令 | 说明 |
| --- | --- |
| `!!fpm` / `!!fpm help` | 帮助 |
| `!!fpm list` | 列出托管假人（`[+]` 在线 / `[-]` 离线） |
| `!!fpm info <name>` | 查看单个假人的详细状态 |
| `!!fpm spawn <name> [选项]` | 生成并托管假人 |
| `!!fpm kill <name>` / `!!fpm kill all` | 击杀假人（并从托管列表移除） |
| `!!fpm respawn <name>` / `!!fpm respawn all` | 按保存配置重启假人 |
| `!!fpm remove <name>` | 把离线假人从列表移除（不发送任何命令） |
| `!!fpm use <name> [once\|continuous [interval <ticks>]]` | 使用手中物品 |
| `!!fpm attack <name> [once\|continuous [interval <ticks>]]` | 攻击 |
| `!!fpm do <name> <action>` | `stop/jump/sneak/unsneak/sprint/unsprint/drop/dropStack/swapHands/mount/dismount` |
| `!!fpm move <name> <forward\|backward\|left\|right>` | 移动 |
| `!!fpm look <name> <yaw> <pitch>` | 看绝对角度 |
| `!!fpm look <name> <north\|south\|east\|west\|up\|down>` | 看方向 |
| `!!fpm turn <name> <yaw>` | 相对转身 |
| `!!fpm goto <name> <x> <y> <z>` | 传送并记住位置 |
| `!!fpm face <name> <yaw> <pitch>` | 设置朝向并记住 |
| `!!fpm dimension <name> <dimension>` | 切换维度并记住（需已有坐标；在线时会重启假人） |
| `!!fpm gamemode <name> <gamemode>` | 切换游戏模式并记住（在线时会重启假人） |
| `!!fpm hotbar <name> <slot>` | 选择快捷栏 0–8 |
| `!!fpm shadow <name> <target>` | 让假人 shadow 目标玩家 |
| `!!fpm note <name> [text]` | 设置/清除备注（最多 64 字符） |
| `!!fpm display player <name> [display_name]` | 设置/清除假人的中文显示名（不写则清除） |
| `!!fpm display group <group> [display_name]` | 设置/清除假人组的显示名 |
| `!!fpm display member <group> <name> [display_name]` | 设置/清除组员的显示名 |
| `!!fpm auto <name> <on\|off>` | 是否开服自动上线 |
| `!!fpm group list` | 列出假人组 |
| `!!fpm group create <group>` | 新建组 |
| `!!fpm group add <group> <name> [选项]` | 把假人（带位置/维度/模式快照）加入组 |
| `!!fpm group remove <group> <name>` | 从组里移除成员 |
| `!!fpm group start <group>` | 整组上线：按成员快照逐个 spawn |
| `!!fpm group stop <group>` | 整组下线：kill 在线成员并从托管列表移除 |
| `!!fpm group show <group>` / `info` | 组详情面板 |
| `!!fpm group delete <group>` | 删除组（成员全部离线时） |
| `!!fpm group action add <group> <action> [once\|continuous [interval <ticks>]] [delay <seconds>]` | 记录上线动作 |
| `!!fpm group action list <group>` | 查看组的动作 |
| `!!fpm group action remove <group> <index>` | 删除第 n 条动作 |
| `!!fpm group action clear <group>` | 清空动作 |
| `!!fpm reload` | 重载配置 |

`spawn` 的选项可任意顺序（`dimension` 需要同时给 `at`；只给 `gamemode` 时是按模式直接生成）：

```
!!fpm spawn Steve gamemode creative dimension the_nether at 0 64 0 facing 90 0
```

实际下发的命令会遵循 Carpet 26.3 的语法：有坐标时 `at <x> <y> <z> facing <yaw> <pitch> in <dimension> in <gamemode>`（`facing` 缺省为 `0 0`，维度缺省为 `overworld`）；没有坐标时只能是 `spawn` 或 `spawn in <gamemode>`。**非 overworld 维度必须给坐标**，否则 Carpet 会把 `in the_nether` 当成游戏模式而拒绝。

## 聊天栏与假人组

在聊天栏输入 `!!fpm` 会得到一个可点击面板：

- 面板按钮：`[假人列表]`、`[假人组]`、`[帮助]`、`[重载]`
- 列表每条：`[上线]` / `[下线]` / `[重启]` / `[详情]` / `[改名]` / `[移除]`，底部还有 `[全部重启]` / `[全部下线]`
- 组列表每条：`[整组上线]` / `[详情]` / `[改名]` / `[删除]`，底部 `[新建组]` 会把 `!!fpm group create ` 填进聊天框
- 组详情：成员行 `[改名]` / `[移除]`、动作行 `[移除]`，底部 `[整组上线]` / `[整组下线]` / `[添加动作]` / `[清空动作]` / `[添加成员]` / `[改名]`

### 中文显示名

假人、假人组、组员都可以有一个最多 32 字符的 `display_name`（不能含换行/控制字符）。设置后，列表、详情和组面板会显示成 `冒烟机器人 (SmokeBot)`，真名用灰色跟在括号里：

```
!!fpm display player SmokeBot 冒烟机器人
!!fpm display group farm 农场组
!!fpm display member farm FarmA 农场甲
```

不写最后一个参数就是清除显示名。显示名只影响聊天栏展示，实际生成、Carpet 命令、Tab 补全和权限判断仍使用真名；`fake_players.json` / `groups.json` 里会保存该字段，热重载不会丢失。

一个完整的组示例（组内每个假人都保存自己的位置、朝向、维度、模式）：

```
!!fpm group create farm
!!fpm group add farm FarmA at 0 64 0 facing 0 0
!!fpm group add farm FarmB at 20 64 0 facing 90 0 gamemode creative
!!fpm group action add farm use continuous interval 20 delay 1
!!fpm group start farm
```

- `group start` 按成员顺序逐个 `spawn`（间隔 `group_spawn_interval_seconds`），每个成员按其快照生成，并写入托管列表。
- 成员上线确认后，组里记录的所有动作会在各自 `delay` 秒后自动执行：`use continuous interval 20` 表示每 20 tick 右键一次；`delay 1` 表示上线 1 秒后再开始。
- `group stop` 会 kill 当前在线的成员并从托管列表移除；`group delete` 要求成员全部离线，避免留下没人管的假人。
- 动作定时器由插件持有，`on_unload` / 关服时全部取消；假人上线/掉线状态仍由控制台日志驱动。

> 生成位置请给**脚下有方块**的坐标；如果给半空坐标，假人可能摔落（生存模式会掉血甚至摔死）。测试里 `FarmB` 用 `gamemode creative` 避免摔落伤害。

## 工作原理

- **命令生成**集中在 `carpet.py`。坐标/角度去掉多余小数（`64.0` → `64`），名字只在必要时加引号；`spawn` 的两种合法形态已按真实服务器逐条验证。
- **状态确认**：执行 `/player ...` 后登记一个 pending attempt（带 token 与超时定时器）。只有控制台出现 `xxx[local] logged in with entity id ...` / `xxx lost connection: ...` 才判定成功；同名 attempt 会被新请求替换，避免重复生成。MCDR 的 `player_joined/player_left` 事件对 Carpet 假人不触发，所以连接两端都从 `on_info` 里识别。
- **错误回传**：`on_info` 用正则匹配 Carpet 的错误串（去掉 `§` 颜色码），命名组提取假人名；无名字的错误优先归给唯一 pending 的测试，再退回最近 10 秒内向该假人发过控制命令的人。
- **数据**：`config/fake_player_manager/fake_players.json` 与 `groups.json`，均为原子写入；损坏时重命名为 `.broken` 并以空列表启动。`display_name` 与 `name` 一起持久化，组员另存一份快照，任一入口改名都会同步。
- **线程**：MCDR 的事件回调里只做加锁与命令下发，延时任务（开机自动上线、意外掉线重生成、组动作延迟）在守护线程中执行；插件卸载/关服时取消全部动作定时器。
- **聊天栏**：`ui.py` 只负责渲染，所有按钮都是 `RText` + `RAction.run_command`（新建组等需要输入文本的地方用 `suggest_command`），按钮值就是普通 `!!fpm ...` 命令，权限仍由命令树的 `.requires` 节点在点击后再次校验。

## 开发与测试

```bash
# 单元测试（116 个，无需启动 MC 服务器）
.venv/Scripts/python -m unittest discover -s tests

# 真机冒烟：MCDR -> Fabric 26.3 + Carpet -> 真实 /player 命令
.venv/Scripts/python smoke/run_smoke.py
```

冒烟脚本会把 MCDR 控制台输出写到 `smoke/smoke.log`（自动去掉 ANSI 颜色码），并逐项打印 PASS/FAIL（43 项）：

1. 插件加载、服务端启动到 `Done (`
2. `!!fpm list` 空列表
3. `!!fpm spawn SmokeBot` → 控制台 `SmokeBot[local] logged in with entity id` → 插件确认 `SmokeBot joined the game`
4. `!!fpm info` 显示 `(online)`、默认游戏模式
5. `!!fpm gamemode SmokeBot creative` → `Restarting` → `lost connection: Killed` → 重新上线 → info 显示 creative
6. `!!fpm kill` → 移除确认 → 列表为空
7. `!!fpm spawn NetherBot at 10 64 -5 dimension the_nether gamemode survival` → 下发的命令包含 `facing 0 0 ... in the_nether in survival`，假人在下界上线
8. `!!fpm dimension NetherBot overworld` → 重启后维度变回 overworld → kill 清理
9. `!!fpm group create farm` + 两个成员（FarmA 生存 / FarmB 创造）→ `group action add farm use continuous interval 20 delay 1`
10. `!!fpm group start farm` → 两条带快照坐标的 spawn 命令 → 两个假人 `[local] logged in` → 日志 `[FPM] Group farm: action use executed for FarmA/FarmB`
11. `!!fpm group stop farm` → 两个假人 `lost connection: Killed`，组内在线成员清空
12. `!!fpm display player SmokeBot 冒烟机器人` → 列表显示 `冒烟机器人 (SmokeBot)`、info 显示 `Display name: 冒烟机器人`
13. `!!fpm display group farm 农场组` / `display member farm FarmA 农场甲` → 组列表显示 `农场组 (farm)`、组详情显示 `农场甲 (FarmA)`

打包后的 `dist/FakePlayerManager-v1.2.0.mcdr` 也用同一脚本验证过：43 项全部 PASS（`smoke/smoke.log`）。

> 本仓库的开发容器里 DSH 沙箱会拦截 MCDR 的异步管道创建（`WinError 5`），所以本地跑冒烟需要放开文件/进程限制；普通 Windows 环境直接运行即可，无需任何额外配置。

## 已知限制

- Carpet 的 `/player` 没有「在线修改维度/游戏模式」的命令，`!!fpm dimension` / `!!fpm gamemode` 对在线假人只能 kill + 重新生成；离线时只改记录，下次 spawn 生效。
- `spawn` 只有带坐标时才能指定维度；服务端 `online-mode=true` 时 Carpet 不允许凭空生成新假人（插件会把 Carpet 的报错回传）。
- 假人上线/下线完全依赖控制台日志文本，若服务端核心或 Carpet 改了日志格式，需要同步调整 `carpet.py` 里的正则。
- 组动作只支持本插件已知的 Carpet 简单动作与 `use` / `attack`；`shadow`、`mount` 这类需要额外参数的动作请用 `!!fpm` 单独控制。
- 显示名只用于聊天栏展示（最长 32 字符，不能含控制字符/换行），不能拿来当游戏内名字使用；Carpet 实际名字、命令补全、白名单判断都仍以真名为准。
- `group start` 会按成员快照重新 spawn 并覆盖该假人在托管列表里的配置；半空坐标在生存模式下可能摔伤，建议给安全坐标或用 `gamemode creative`。

## 目录结构

```
mcdr-fakeplayer-manager/
├── plugin/                     # 插件本体（可直接拷进 plugins/）
│   ├── mcdreforged.plugin.json
│   ├── fake_player_manager/    # Python 包（carpet / config / models / store / manager / commands / ui）
│   └── lang/                   # en_us.yml / zh_cn.yml
├── tests/                      # unittest 单元测试（116 个）
├── smoke/                      # 真机冒烟驱动脚本（run_smoke.py）
├── dist/                       # mcdreforged pack 产物（发布到 GitHub Releases，不入库）
├── CHANGELOG.md
├── LICENSE                     # GPL-3.0
└── README.md
```

## 许可证

本项目以 [GNU General Public License v3.0 or later](LICENSE) 发布。
