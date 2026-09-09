---
name: 执行库范围澄清
slug: execution-scope-clarification
enabled: true
priority: 200
scope: scenario
keywords:
  - 测试用例
  - 执行情况
  - 执行库
semantic_intent: 仅用于测试用例或执行查询缺少项目和版本范围时的范围澄清。
action: prompt_constraint
---
当测试用例或执行查询没有明确执行库项目和版本范围时，先使用 execution_scope_options 获取当前用户可访问的受控选项。不得编造项目或版本，不得查询宽泛的用例或执行明细，不得执行写入。按项目列出项目名称、项目编号和版本名称、版本号，并固定提示：请明确需要查询执行库中的哪个项目、哪个版本号，我再为你查询测试用例。
