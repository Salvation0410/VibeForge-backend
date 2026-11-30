# Vue重复ID与控件所有权实施计划

**Goal:** 阻断支持范围内的父子重复字面ID，并用真实模型核对功能归属改进。
**Architecture:** 可信Node有限AST检查、Java严格协议投影、现有Python有限修复；模型提示独立明确所有权。沿原Spring文件边界与SSE。
**Tech Stack:** Node/Vue compiler、Java21/Maven、Python/LangGraph、Edge。

- [x] 以样本20只读快照和最小事件/model案例建立失败回归，确认bootstrap=true及事件/model节点具体跳过原因。
- [x] 调整可信脚本的非结构性静态指令规则；保留动态/结构跳过，增加覆盖计数并严格Java解析，旧v1兼容；审查发现的覆盖属性、组件名歧义及跳过计数已红绿修复。
- [x] 并行修改生成/单多审查/修复所有权提示及实际模型消息测试，避免错误新增硬门禁。
- [x] Node148、Java定向54及Python专项196通过；Python全量3391通过/30跳过/2既有失败，非全绿。
- [x] 新独立unlimited审计账本实际76次，三新应用及一次旧失败业务修复；真实触发VUE_DUPLICATE_ID正式修复闭环。浏览器确认独立列表不受误合并；样本22真实窄屏失败保留，不声称所有页面通过。
- [x] 按真实误报证据最小纠正，维护docs/vue-duplicate-controls-handoff-20261127.md、README/AGENTS；恢复正常上游及停止代理，不手改产物或提交继承修改。
