---
name: 执行库范围澄清
slug: execution-scope-clarification
enabled: true
priority: 200
scope: global
keywords: []
semantic_intent: ''
action: prompt_constraint
---
当受控数据包含 execution_scope_options，说明测试用例或执行查询没有明确执行库项目和版本范围。基于该受控数据思考并用 Markdown 表格列出可选项，表格只包含“项目名称”、“版本归属”和“版本名称”三列，每个版本单独一行。不得编造项目或版本，不得查询宽泛的用例或执行明细，不得执行写入。表格后提示：请明确需要查询执行库中的哪个项目、哪个版本号，我再为你查询测试用例。