# Changelog

## v1.2.0 — 2026-12-02

### 新增

- **可编辑中文显示名**：假人、假人组、组员都支持 `display_name`（最长 32 字符，禁控制字符/换行），面板显示为 `中文名 (真名)`；实际生成与 Carpet 命令仍使用真名。
  - `!!fpm display player <name> [中文名]`
  - `!!fpm display group <group> [中文名]`
  - `!!fpm display member <group> <name> [中文名]`
  - 列表、详情、组面板均带 `[改名]` 按钮（`suggest_command` 填入聊天框）。
  - 记录与组员快照双向同步，热重载不丢失。
- README 增补「中文显示名」章节与冒烟检查项。

### 验证

- 单元测试 116 个全部通过。
- 真机冒烟（MCDR 2.16.3 + Fabric 26.3 + Carpet）43 项全部通过；打包后的 `.mcdr` 同样 43 项全 PASS。

## v1.1.0 — 2026-12-02

### 新增

- **聊天栏交互**：`!!fpm` 根命令渲染可点击面板，列表 / 详情 / 组面板按钮使用 `run_command`，需要输入文本的按钮使用 `suggest_command`。
- **假人组**：一个组记录多个假人及其各自的位置、朝向、维度、游戏模式。
  - `!!fpm group create|delete|list|show`
  - `!!fpm group add|remove <group> <name> [at x y z] [facing yaw pitch] [dimension d] [gamemode g]`
  - `!!fpm group start|stop <group>`：整组上线 / 下线。
- **组动作记录**：成员上线确认后按延迟自动执行动作，例如 `!!fpm group action add farm use continuous interval 20 delay 1`。
  - `!!fpm group action list|add|remove|clear`
- 新增 `ui.py` 渲染层；配置新增 `group` / `group_delete` 权限与组相关 limits/behavior；翻译补齐中英文案。
- 冒烟脚本扩展为 36 项检查，修复 `interval ... delay ...` 参数树、FarmB 摔落等问题。

### 验证

- 单元测试 101 个全部通过。
- 真机冒烟 36 项全部通过；打包后的 `.mcdr` 同样全部通过。

## v1.0.0 — 2026-12-02

- 首个版本：基于 Carpet `/player` 的假人托管（spawn / kill / respawn / remove / 控制 / 备注 / 自动上线）。
- 用服务端控制台日志确认假人上下线，带超时保护与 Carpet 错误回传。
- 中英双语、权限节点、Tab 补全、配置热重载。
- 单元测试 82 个；真机冒烟 22 项全部通过。
