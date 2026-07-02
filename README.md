# JobHunt

本地求职自动化平台 — 建档、扫描、打分、投递一站式搞定。

四个模块:**Profile**(引导式建档)→ **Scanner**(职位抓取 + Gate/Cap/Tier 三阶段打分)→ **Apply**(策略预览 + LaTeX 简历/求职信生成 + HR 审查)→ **Settings**。

## 环境要求

- Python 3.11+
- LLM 三选一:Claude API key / OpenAI API key / 本地 Ollama(Claude Max 订阅用户无需 key,见下)
- 可选:TeX(PDF 导出用)、Node.js(仅前端开发需要,仓库已带构建产物)

## 快速开始

```bash
# 1. 安装
pip install -e .

# 2. 首次配置(交互式,约 30 秒)
jobhunt setup

# 3. 启动(自动打开浏览器)
jobhunt serve
```

访问 http://localhost:8580。配置存于 `~/.jobhunt/config.toml`,数据库为 `~/.jobhunt/data.db`(SQLite,自动初始化)。

### Claude Max 用户(无 API key)

一条命令同时启动本地反代和应用,首次运行会自动写好配置:

```bash
./scripts/start.sh
```

反代通过 `claude -p` CLI 转发请求,需已安装并登录 [Claude Code](https://claude.com/claude-code)。也可在 Settings 页面手动配置:Provider 选 Claude,API Key 填 `proxy`,Claude API URL 填 `http://localhost:8900`。

### PDF 导出(可选)

```bash
brew install --cask mactex-no-gui   # macOS
sudo apt install texlive-latex-base # Ubuntu
```

## 文档

完整使用指南见 [docs/user-guide.md](docs/user-guide.md),领域术语表见 [CONTEXT.md](CONTEXT.md)。

## 开发

```bash
pip install -e ".[dev]"
pytest tests/ --ignore=tests/test_e2e_proxy.py   # 单元测试,~2 秒

cd frontend && npm install
npm run dev     # Vite dev server,代理 /api → :8580
npm run build   # 构建产物输出到 jobhunt/static/
```
