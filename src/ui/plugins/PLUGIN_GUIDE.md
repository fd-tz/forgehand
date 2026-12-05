# 锻匠插件开发说明（v2.0 只读插件）

插件 = **一个目录 + 一份 `index.json`**。主包不 import、不预装、不执行插件代码；
只有你在「资源库 → 接入目录」点那一下才读一次 manifest。

## 一、目录形状

```
我的插件/
  index.json
  README.md          （建议：许可 / 作者 / 用法）
  任意素材文件...     （仅 assets 类型需要）
```

## 二、两种插件

### 1) 补全插件 `type: "snippets"`

```json
{
  "id": "python-libs",
  "name": "Python 库补充",
  "type": "snippets",
  "language": "python",
  "license": "MIT",
  "origin": "local",
  "owner": "你的名字",
  "items": [
    {"trigger": "pathlib", "insert": "from pathlib import Path\n", "detail": "路径库"},
    {"trigger": "dataclass", "insert": "@dataclass\nclass X:\n    pass\n", "detail": "数据类"}
  ]
}
```

- `language`：`python` / `cpp` / `html` / `js`；
- `trigger`：在编辑器里输入它时出现；`insert`：采纳后插入的文本；
- `detail`：下拉里的一行说明；
- 不需要任何素材文件，`missing` 永远为 0。

### 2) 素材插件 `type: "assets"`（默认）

```json
{
  "id": "icon-pack",
  "name": "图标包",
  "type": "assets",
  "license": "MIT",
  "origin": "local",
  "owner": "你的名字",
  "items": [
    {"path": "icons/a.png", "name": "图标 A"}
  ]
}
```

- `items[].path` 必须是目录内的真实文件，禁止 `..`；
- **拒绝** `.py/.exe/.dll/.bat/.cmd/.ps1/.js` 等可执行/脚本文件，只收纯文本与图片。

## 三、接入与移除

1. 打开工作台 → 侧栏「资源库（插件）」→「接入目录」→ 选你的插件目录；
2. 补全插件会立即出现在对应语言的补全里（重新打开文件即可加载）；
3. 「移除」只删登记，不动你的文件；作品与回放不受影响。

## 四、命名与冲突

- `id` 必须唯一；重复接入同 id 会覆盖旧登记；
- 同一语言下 `trigger` 重复时，先接入的优先；
- 插件不进入 system prompt，不影响缓存命中。

## 五、安全边界

- 主包只做**契约校验**（id/language/items/路径）与**只读登记**；
- 插件不执行代码；能力插件（LSP/编译器/补全端点）将来单独做，仍不随主包附带；
- 官方源插件与第三方插件走同一套校验，不豁免。

## 六、调试

- 插件不生效：先看「资源库」是否显示「补全 · 语言 · N 项」，`missing` 应为 0；
- 触发器不出现：确认当前文件语言匹配（`.py/.cpp/.html/.js`），再重新打开文件；
- 校验失败：`index.json` 报错会直接显示原因（缺 id / 语言不支持 / 条目缺 trigger）。


## 四、语言包插件 `type: "locale"`

插件目录下放 `locales/<code>.json`，即可在工作台「语言」下拉里多一种语言：

```json
{
  "code": "it",
  "name": "Italiano",
  "messages": {
    "pause": "Pausa",
    "continue": "Continua",
    "stop": "Ferma"
  }
}
```

- `<code>` 建议 BCP-47（如 `it`、`pt-BR`）；`messages` 只需写要覆盖的词条，缺省回退简体中文；
- 主包只读 JSON，不执行插件代码；同 code 后加载覆盖内置；
- 内置 7 种：`zh-CN` / `en` / `ja` / `ko` / `es` / `fr` / `de`。
