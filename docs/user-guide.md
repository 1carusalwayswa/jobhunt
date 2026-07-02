# JobHunt 使用指南

> 本地求职自动化平台 — 建档、扫描、打分、投递一站式搞定

## 快速开始

### 安装

```bash
# 从源码安装(仓库已包含前端构建产物,无需 Node.js)
cd ~/Projects/jobhunt
pip install -e .
```

> 仅当要改前端代码时才需要 `cd frontend && npm install && npm run build`。

### 首次配置

```bash
# 交互式配置向导
jobhunt setup

# 或非交互式
jobhunt setup --provider claude --api-key sk-ant-xxx
```

配置文件保存在 `~/.jobhunt/config.toml`，数据库在 `~/.jobhunt/data.db`。

### 启动

```bash
# 启动服务（自动打开浏览器）
jobhunt serve

# 指定端口 / 不打开浏览器 / 开发模式
jobhunt serve --port 8580 --no-open --dev
```

访问 `http://localhost:8580` 即可使用。

---

## 四个模块

### 1. Profile — 个人建档

**路径：** 首页 `/`

在这里录入你的个人资料，供后续打分和生成简历使用。

| 字段 | 说明 |
|------|------|
| **基本信息** | 姓名、邮箱、所在地、工作许可、工作年限 |
| **工作经历** | 公司、职位、时间段、工作要点、使用技能 |
| **技能矩阵** | 技能名 + 熟练度（`experienced` / `working_knowledge` / `learning`） |
| **教育背景** | 院校、学位、相关课程 |

页面会实时显示 **完整度评分**（0-100），确保信息齐全后再开始扫描。

**导入 CV：** 你也可以把 PDF/文本格式的简历通过 Profile 页面的聊天功能导入——LLM 会自动解析结构化数据。

---

### 2. Scanner — 职位扫描与打分

**路径：** `/scanner`

#### 手动扫描

点击「Manual Scan」，填入职位信息：

- **Title**：职位名称
- **Company**：公司名
- **Location**：地点
- **JD Text**：完整的职位描述

提交后系统自动执行 **三阶段打分流程**：

```
Gate（门控） → Cap（加分上限） → Tier（LLM 综合评分）
```

1. **Gate** — 硬性筛选：如 JD 是纯瑞典语则直接排除（score = 0）
2. **Cap** — 技能匹配上限：如纯 C 主栈的岗位打分不超过 55
3. **Tier** — LLM 综合评分：结合 Profile 和 JD，输出 0-100 分 + 评价理由

#### 打分规则编辑

点击「Scoring Rules」可查看和编辑所有规则：

| 类型 | 作用 | 示例 |
|------|------|------|
| `gate` | 不满足则直接 0 分 | 瑞典语检测 |
| `cap` | 限制最高得分 | 纯 C 岗 ≤ 55 |
| `tier` | 影响 LLM 打分参考 | 自定义评分维度 |

每条规则可以独立启用/禁用、编辑配置、或删除（内置规则不可删）。

#### 职位管理

扫描结果以列表展示，支持按状态筛选：

| 状态 | 含义 |
|------|------|
| `new` | 新扫描的职位 |
| `shortlisted` | 入围候选 |
| `applied` | 已投递 |
| `ignored` | 已忽略 |

点击任意职位打开详情侧边栏，查看完整 JD、打分详情和匹配技能。

#### 自动扫描

在页面底部可以开启/关闭自动扫描和设置间隔时间。

---

### 3. Apply — 投递材料生成

**路径：** `/apply`

#### 流程

1. 在 Scanner 页找到目标职位，记住 Job ID
2. 进入 Apply 页面，点击「Create Application」，输入 Job ID
3. 点击「Generate Resume」— LLM 根据你的 Profile 和目标 JD 生成 LaTeX 简历
4. 点击「Generate Cover Letter」— 同理生成求职信
5. 在线编辑 LaTeX 源码（如需微调）
6. 导出为 PDF（需要本地安装 TeX）

#### LaTeX 编辑

生成的文档以 LaTeX 源码形式展示，你可以直接编辑然后保存。每次保存都会创建新版本。

#### PDF 导出

```bash
# macOS 安装 TeX（如果还没装）
brew install --cask mactex-no-gui
```

安装后即可在 Apply 页面直接导出 PDF。

---

### 4. Settings — 系统设置

**路径：** `/settings`

#### LLM Provider 配置

| Provider | 需要 API Key | 说明 |
|----------|-------------|------|
| **Claude** | 是 | 默认使用 `claude-sonnet-4-6` |
| **OpenAI** | 是 | 兼容 OpenAI API 格式 |
| **Ollama** | 否 | 本地模型，默认 `http://localhost:11434` |

选择 provider → 输入 API Key → 点 Save → 点 Test Connection 验证。

选 Claude 时可填 **Claude API URL**(留空用官方 API;本地反代填 `http://localhost:8900`);选 Ollama 时可填 **Ollama URL**(默认 `http://localhost:11434`)。

---

## Claude Max 用户（无 API Key）

如果你是 Claude Max 订阅用户，没有 API Key，可以使用内置的 **Claude Proxy**。

**推荐：一键启动**（同时启动反代 :8900 和应用 :8580，首次运行自动写好配置）：

```bash
cd ~/Projects/jobhunt
./scripts/start.sh
```

**手动方式**：分别启动反代和应用，然后在 Settings 页面配置：

```bash
# 终端 1：启动反代
python scripts/claude_proxy.py --port 8900

# 终端 2：启动 JobHunt
jobhunt serve
```

- **Provider:** Claude
- **API Key:** `proxy`（任意非空字符串）
- **Claude API URL:** `http://localhost:8900`

等价于直接编辑 `~/.jobhunt/config.toml`：

```toml
[llm]
provider = "claude"
api_key = "proxy"
claude_url = "http://localhost:8900"
```

反代通过 `claude -p` CLI 转发请求，需已安装并登录 Claude Code CLI。

---

## 开发模式

```bash
# 后端（热重载）
jobhunt serve --dev --no-open --port 8580

# 前端（Vite dev server，自动代理 /api → 8580）
cd frontend && npm run dev
```

访问 `http://localhost:5173` 使用前端开发服务器。

### 运行测试

```bash
# 单元测试 + mock E2E（快，~2 秒）
pytest tests/ --ignore=tests/test_e2e_proxy.py

# 反代集成测试（需要 claude CLI，~100 秒）
pytest tests/test_e2e_proxy.py -v -s
```

---

## 数据存储

所有数据保存在 `~/.jobhunt/` 目录：

```
~/.jobhunt/
├── config.toml      # 配置文件
├── data.db          # SQLite 数据库（WAL 模式）
└── exports/         # PDF 导出文件
```

数据库包含 8 张表：

| 表 | 内容 |
|----|------|
| `profiles` | 个人档案（JSON） |
| `jobs` | 扫描到的职位 |
| `scores` | 打分记录 |
| `scoring_rules` | 打分规则 |
| `applications` | 申请记录 |
| `documents` | 生成的文档（LaTeX） |
| `settings` | 系统设置 |
| `calibrations` | 打分校准反馈 |

---

## 常见问题

**Q: 提示 "LLM not configured"？**
Settings 页面配置 provider 和 API Key（或 Claude Proxy），然后 Test Connection 验证。无 LLM 时仍可扫描和管理职位，但评分为 0（仅走 Gate 规则），Scanner 页顶部会显示提示横幅。

**Q: PDF 导出失败？**
需要安装 TeX：`brew install --cask mactex-no-gui`（macOS）或 `apt install texlive-latex-base`（Ubuntu）。

**Q: 如何备份数据？**
拷贝 `~/.jobhunt/data.db` 即可，这是一个标准 SQLite 文件。

**Q: 如何重置所有数据？**
删除 `~/.jobhunt/data.db`，重启服务会自动创建新数据库。
