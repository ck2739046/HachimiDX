# V5 代码可读性与个人编码风格

按业务执行的顺序写代码。读者从上到下看一遍，应该能说清楚每一步拿到了什么、接下来做什么，以及哪里可能提前结束。

## 表达式与控制流

- 一行尽量只表达一个主要操作。嵌套调用、单位换算和有业务含义的计算结果可以单独命名，即使变量只用一次。
- 简单的推导式和条件表达式可以保留。当一段代码同时遍历、筛选、取值和转换类型时，展开为普通 `for` 循环。多个业务分支用 `if / elif / else`。
- 判断条件尽量贴近业务含义。先处理退出、取消和失败，让正常流程往下读。注意区分 `None`、`False` 和索引 `0`。

例如，[翻译函数](src/installer/cli/menu.py) 先确定英文备用模板，再查当前语言，最后填入参数。每一步都能单独查看结果。

```python
fallback_template = en_us.TEXT.get(key, key)
template = self.text.get(key, fallback_template)
return template.format(**params)
```

## 命名与类型

- 函数名写明动作和对象。用 `ask_open_app()` 询问用户，用 `launch()` 启动程序。
- 变量名交代用途、状态或单位。用 `enable_mirrors` 表示开关，用 `completed_bytes` 和 `completed_mib` 区分换算前后的下载量。
- 函数标明返回类型。只执行操作的函数写 `-> None`，允许取消的选择写 `-> Choice | None`。返回 `OpResult` 时写清成功值的类型，必要时给关键中间变量补上类型。
- 分开命名操作结果和成功值。例如 `version_result` 保存读取结果，检查 `is_ok` 后再把 `version_result.value` 命名为 `app_info`。

## 注释

- 中文为主。用简短注释标出主要阶段，让读者能快速浏览流程。
- 解释业务规则、边界和执行顺序。比如重装须先检查本地文件，避免卸载后才发现补丁缺失。
- 对容易误解的特殊值、字段和 Python 写法给出例子。注释可以解释执行过程，重点写读者无法从语法直接判断的信息。修改代码时同步检查注释。

例如，[`_yes_no()`](src/installer/cli/menu.py) 的返回类型为 `bool | None`。菜单显示的编号从 1 开始，程序拿到的索引从 0 开始。

```python
if answer is None:  # 用户输入 0，退出菜单
    return None
return answer == 0  # 第一个选项是“是”，第二个选项是“否”
```

## 排版

- 用空行分隔不同阶段。把判断、对应的错误处理和紧随其后的取值放在一起。
- 命令行选项和值放在同一行。需要保留参数分组或注释对齐时，可以用一对 `# fmt: off` 和 `# fmt: on` 包住最小范围，参见 [FFmpeg 试编码](src/shared/encoder.py)。
- 不以减少行数为目标。简单的代码保持简短，复杂的地方给出足够的阅读线索。
