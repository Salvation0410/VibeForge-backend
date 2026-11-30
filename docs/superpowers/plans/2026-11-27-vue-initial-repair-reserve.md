# Vue 首次生成交验预留实施计划

**目标：** 在正式首次生成已完成写入计划后，避免轮换补读吃光共享工具。

**架构：** 复用首次交验的私有资格，整批执行后检查 12 次修复预留，沿原出口构建/审查。

**技术：** LangGraph 子图、pytest 内存 checkpoint、固定工具轨迹。

- [x] 给 `ai-service/tests/test_vue_initial_handoff.py` 增加固定轮换补读失败用例；确认现状不会在 12/11 处交验。
- [x] 修改 `vue_initial_handoff.py` 和 `vue_tool_loop.py`。增加阈值、晚满足资格、半批、旧字段、图片、无修复机会、失败写入和取消测试。测试进入原构建、Reviewer 及正式修复。
- [x] 运行 Vue/工具契约专项、compileall、离线锁文件和空白检查；不运行真实模型。
- [x] 更新 README、AGENTS 和交接，区分固定轨迹效果与真实线上收益。
