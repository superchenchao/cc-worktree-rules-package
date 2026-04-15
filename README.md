# cc-worktree-rules-package

给 Claude Code 用的安全版非-git worktree hooks：更安全、更小、更适合长期使用。

这个包解决的是一个很实际的问题：当 Claude Code 使用基于 hook 的 non-git worktree 流程时，如果 source 目录选错，可能会把大量无关内容复制进 `~/.claude/worktrees/`。在 Windows 上，这很容易直接把 C 盘撑满。

这套规则重点做三件事：
- **更安全**：禁止从用户主目录创建 worktree
- **更小**：创建时跳过常见的大体积缓存 / 依赖 / IDE 目录
- **更稳妥**：只自动删除已确认无改动的 worktree

---

## 这个项目解决什么问题

基于 hook 的 non-git worktree，本质上就是“复制一个目录”，不是原生 `git worktree`。

这种方式简单，但有几个很常见的风险：

1. **source 目录选错，会复制出超大 worktree**
   - 如果在用户主目录下触发创建，Claude 可能会把整份家目录复制进去。
   - 里面通常会带上 `.cache`、`.venv`、`node_modules`、各种工具配置目录等大体积内容。

2. **复制体积太大，会让创建过程变慢甚至失败**
   - 目录太大时，复制容易超时。
   - 常见现象就是 `Hook cancelled` 或其他中途中断。

3. **清理逻辑写得太激进，容易误删正在处理的 worktree**
   - 如果删除时不检查 worktree 是否干净，就可能把用户还在改的内容直接删掉。

这个项目的取向很明确：

> **宁可保守，也不要误删或误复制。**

---

## 功能说明

### 1. 禁止从用户主目录创建 worktree

如果 source 目录就是当前用户的 home directory，会直接拒绝创建。

示例：
- Windows：`C:/Users/<YourUser>`
- macOS：`/Users/<your-user>`
- Linux：`/home/<your-user>`

同时也会阻止从 `~/.claude/worktrees/...` 内部再次创建 nested worktree。

### 2. 创建时跳过大体积目录

默认会跳过这些目录：

- `.git`
- `node_modules`
- `.venv`
- `venv`
- `__pycache__`
- `.pytest_cache`
- `.mypy_cache`
- `.ruff_cache`
- `.cache`
- `.idea`
- `.vscode`

这样做的原因很简单：
- 这些内容通常都**可以重新生成**
- 它们往往**占空间很大**
- 它们通常**不是你真正想隔离编辑的核心内容**

这样可以明显减小 worktree 体积，降低磁盘压力。

### 3. 只自动删除 clean worktree

删除策略是保守的。

#### 对 git worktree 风格目录
脚本会执行：

```bash
git status --porcelain
```

如果输出为空，就认为当前 worktree 是 clean 的，可以自动删除。

#### 对 non-git worktree
脚本会读取创建时写入的 metadata，找到原始 source 路径，再对 source 与 worktree 做目录对比。

对比时会跳过和创建阶段一致的那批大目录，避免缓存、虚拟环境、依赖目录造成误判。

以下任一情况成立时，**都不会自动删除**：
- 有本地改动
- 无法可靠判断是否干净
- metadata 丢失
- 原始 source 路径已经不存在

设计原则是：

> **只要不确定，就保留 worktree。**

---

## 仓库结构

```text
.
├─ README.md
├─ settings-snippet.json
├─ worktree_create.py
├─ worktree_remove.py
└─ 迁移说明.md
```

### 文件说明

#### `worktree_create.py`
负责创建 non-git worktree，并在创建阶段执行这些保护：
- 识别 source 目录
- 拦截用户主目录
- 拦截 nested worktree
- 跳过大体积目录
- 写入后续清理所需 metadata

#### `worktree_remove.py`
负责只在安全条件下删除 worktree：
- 只允许删除 `~/.claude/worktrees/` 里的目录
- git 目录用 `git status --porcelain` 判断是否 clean
- non-git 目录用 metadata + source 对比判断是否 clean
- 只要 dirty 或无法确认，就拒绝删除

#### `settings-snippet.json`
提供最小可用的 Claude Code hook 配置，用于接入：
- `WorktreeCreate`
- `WorktreeRemove`

#### `迁移说明.md`
中文迁移文档，说明如何把这套规则迁移到另一台机器。

---

## 快速开始

### 1. 把脚本复制到目标机器

把下面两个文件放到目标机器：

- `~/.claude/hooks/worktree_create.py`
- `~/.claude/hooks/worktree_remove.py`

### 2. 把 hooks 配置合并进 Claude Code 设置

把 `settings-snippet.json` 中的 `WorktreeCreate` 和 `WorktreeRemove` 合并到：

- `~/.claude/settings.json`

注意：
- **不要**直接整份覆盖已有 `settings.json`
- 只合并需要的 hooks 配置

### 3. 把路径改成目标机器自己的绝对路径

hook 命令里的路径必须改成目标机器实际的 home 路径。

Windows 示例：

```json
{
  "hooks": {
    "WorktreeCreate": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python \"C:/Users/Alice/.claude/hooks/worktree_create.py\"",
            "timeout": 120,
            "statusMessage": "Creating hook-based worktree"
          }
        ]
      }
    ],
    "WorktreeRemove": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python \"C:/Users/Alice/.claude/hooks/worktree_remove.py\"",
            "timeout": 120,
            "statusMessage": "Removing hook-based worktree"
          }
        ]
      }
    ]
  }
}
```

---

## 最小验证

安装完成后，建议至少验证这 4 件事。

### 1. 主目录拦截
在用户主目录下尝试创建 worktree。

预期：
- 立即拒绝创建
- 报错会提示先进入具体项目目录

### 2. 大目录跳过
准备一个测试目录，里面放入：
- `node_modules/`
- `.cache/`
- `.venv/`
- `.git/`

然后创建 worktree。

预期：
- 这些目录不会被复制
- 正常源码文件仍然存在

### 3. clean worktree 自动删除
创建一个 worktree，但不做任何改动。

预期：
- 删除时会自动成功

### 4. dirty worktree 保留
在 worktree 里修改普通源码文件，再尝试删除。

预期：
- 自动删除会被拒绝

---

## 设计原则

这个项目优先追求可预期，而不是“尽量聪明”。

- **先拦截灾难级误操作**
  - 禁止从用户主目录创建

- **先控制复制体积**
  - 创建时跳过大缓存和依赖目录

- **先保护用户工作**
  - 只自动删除确认 clean 的 worktree

- **不确定就保留**
  - 判断失败不能变成静默删除

对用户的直接影响是：
- worktree 更小
- C 盘压力更低
- 创建更稳定
- 清理更安全

---

## 已知限制

1. 这是一套 **基于 hook 的 non-git worktree** 方案。
   - 本质是复制目录
   - 不是原生 `git worktree`

2. 如果项目本身就很大，worktree 仍然可能不小。
   - 跳过缓存能减很多，但不能把大项目变小项目

3. 默认**不会跳过 `.claude/`**。
   - 因为 metadata 需要写在 worktree 自己的 `.claude/` 目录下

4. 示例里的路径都是机器相关的。
   - 迁移时必须按目标机器实际路径修改

---

## 适用场景

适合这类用户：
- 在 Windows 上高频使用 Claude Code
- 依赖 non-git worktree hooks
- 想避免误复制导致磁盘爆掉
- 想要自动清理，但又不想冒误删 dirty worktree 的风险

---

## License

按你的发布方式补充对应的 license。
