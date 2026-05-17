# MADO — Multi-Agent Dev Orchestrator

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![MiMo Orbit](https://img.shields.io/badge/MiMo-Orbit%20100T-orange)](https://100t.xiaomimimo.com/)

> 🚀 面向 **Xiaomi MiMo Orbit 百亿 Token 创造者激励计划** 的多 Agent 协作代码审查系统。
>
> 3 个专业化 Agent 并行协作：代码分析 → 安全扫描 → 重构规划，模拟真实 AI Agent 工作流。

## ✨ 核心特性

- **多 Agent 协作** — CodeAnalyzer + SecurityScanner + Refactor 三 Agent 流水线
- **长链推理** — Agent 间传递上下文，支持 50+ 轮推理
- **并行执行** — 独立 Agent 并发运行，缩短总耗时
- **Token 追踪** — 实时统计 Token 消耗，可视化仪表盘
- **多模型适配** — 支持 MiMo、Claude、GPT、DeepSeek 等
- **Web 可视化** — Flask 仪表盘，实时查看分析结果

## 🏗 架构

```
┌─────────────────────────────────────────┐
│              Orchestrator               │
│         (主控 Agent · 任务调度)          │
└──────┬──────────┬──────────┬───────────┘
       │          │          │
       ▼          ▼          ▼
┌──────────┐ ┌────────┐ ┌──────────┐
│ Analyzer │ │Security│ │ Refactor │
│ 代码分析  │ │安全扫描 │ │ 重构建议  │
└──────────┘ └────────┘ └──────────┘
       │          │          │
       └──────────┴──────────┘
                  │
                  ▼
        ┌─────────────────┐
        │  Consolidated   │
        │   Action Plan   │
        └─────────────────┘
```

## 🚀 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 设置 API Key
set ANTHROPIC_API_KEY=your-key-here
# 或使用 MiMo:
set MADO_PROVIDER=mimo
set MADO_MODEL=mimo-v2.5-pro
set ANTHROPIC_BASE_URL=https://your-mimo-endpoint
set ANTHROPIC_API_KEY=your-mimo-api-key

# 3. 命令行演示
python examples/run_demo.py

# 4. Web 可视化 (http://localhost:5000)
python -m src.web.app
```

## 📊 Token 消耗估算

| 场景 | 文件数 | 单文件 Token | 总消耗 |
|------|--------|-------------|--------|
| 单文件分析 | 1 | ~15,000-30,000 | 30K |
| 小型项目 | 10 | ~20,000 | 200K |
| 中型项目 | 50 | ~25,000 | 1.25M |
| 大型项目 | 200+ | ~30,000 | 6M+ |

> 实测基于 Claude Sonnet 4.6 API，MiMo-V2.5 上下文窗口更大，效率更高。

## 🔧 配置 MiMo

编辑 `config.yaml` 或设置环境变量：

```yaml
llm:
  provider: mimo
  model: mimo-v2.5-pro
  base_url: https://your-mimo-endpoint
```

## 📁 项目结构

```
mado/
├── src/
│   ├── orchestrator.py     # 主控 Agent
│   ├── llm.py              # 多模型 LLM 客户端
│   ├── agents/
│   │   └── __init__.py     # 3 个专项 Agent
│   └── web/
│       ├── app.py           # Flask Web 服务
│       └── templates/
│           └── index.html   # 可视化仪表盘
├── examples/
│   └── run_demo.py          # 一键演示
├── config.yaml
└── requirements.txt
```

## 🎯 适用场景

- 代码审查自动化
- 安全漏洞扫描
- 技术债量化评估
- 多 Agent 协作研究
- Token 消耗基准测试

## 🌐 在线演示

启动 Web 服务后访问 `http://localhost:5000`：

1. 粘贴代码（已预填漏洞示例）
2. 点击"启动多 Agent 分析"
3. 查看 3 个 Agent 的协作结果和 Token 统计

## 📄 License

MIT © 2026
