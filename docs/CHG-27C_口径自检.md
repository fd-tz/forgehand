# CHG-27C 口径自检（开发期规格，不落功能线）

> 来源：`锻匠_口径自检补丁说明书.pdf`（CHG-27C，接 CHG-27 / 27A / 27B）。
> 本册只登记口径，不新开功能；六项接线一行不动。

## 1. 四行自检

| 自检行 | 口径 |
|---|---|
| 运行时零绑定 | `base_url` 可换、断网可翻；依赖只剩一个端点字符串 |
| 构造思路 / 运行入口分面 | 构造思路公开（报告/回放/权属链）；运行入口保护（符号名/内部路径/可 patch 片段） |
| 开发期协议 ≠ 交付期功能 | 协作班组/模式只在施工期使用；用户只看见「一句话出成品」 |
| 三分离 + Watchdog | 交互/执行、授权/上下文、计算/状态/环境分开；止损回路在主系统之外 |

判据：拔掉它，链还走不走？走 → 链外/附挂；断 → 主体/不可关。六项接线属后者。

## 2. 文件层不变量（CHG-27 第①项写硬）

```text
read:   window + return version/line-hash anchors
        truncate long output with continue hint
edit:   unique old->new fragment | expected_version
        mismatch => reject + return latest context, self-retry
write:  temp file -> atomic rename | root_dir only
conc:   read / grep / ls = parallel-safe whitelist
        edit = single writer, never concurrent
expected: Nth round reads (N-1) written version
          zero overwrite on conflict | no half-written file
```

落实到实现：
- `read_file` 返回首行 `【版本 <sha256 前 12 位>】`；
- `write_file` / `apply_patch` 支持可选 `expected_version`；不一致时抛版本冲突并回传最新内容；
- 写盘走临时文件 + `os.replace` 原子落盘；
- 路径仍限 root_dir，越界拒绝。

## 3. 验收表 v3 增量

| 增量 | 内容 |
|---|---|
| 并排列 | 总往返次数与「人补意图 = 0」并排记录；墙钟降 + 往返涨 = 计数膨胀，不算更快 |
| 极简档基线 | 固定最小配置跑长征 HTML 四轮；其余配置只做 A/B，不动基线 |
| 口径 A | 状态可压缩，判据不可压缩：`snapshot()` 可压成 dict；expected/DoD/四份 md 一个字不压 |
| 口径 B | 检索先行、全量后置：`file:line` 定位局部改、只捞相关几十行 |

## 4. 不搬清单

- 不把 Cordis / 四模式 / Team 协议搬进运行时；
- 不把许可校验 / 状态推 / A 核销焊成常驻服务端；
- 不把模型默认写死成某一家、不把权重打进包；
- 不搬 Redis/Docker/K8s 部署形态、671B/14.8T 规模、多文件批量原子编辑、自训练、3.5 万插件生态。

抄的是不变量（锚点、原子写、单写者、只读并发、状态压缩），不是实现（权重、微内核、部署形态）。
