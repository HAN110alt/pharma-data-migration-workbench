# 药企数据迁移实施工作台

一个本地运行的数据迁移工作台：把培训台账与医药代表拜访数据从 CSV 读取出来，经过结构校验、业务规则判断和事务写入，迁移到 SQLite，并生成可追溯的异常日志、管理报表和浏览器看板。

> 仓库自带的数据都是合成数据，不连接真实业务系统，也不使用真实个人信息。

![药企数据迁移实施工作台看板](docs/交互看板预览.png)

## 功能概览

- **两个数据域，统一入口**：培训台账包含员工名册和培训记录；医药代表拜访包含医生、代表和拜访三张关联表。
- **规则集中配置**：培训规则 `TR-01`～`TR-06`、拜访规则 `VR-01`～`VR-08` 定义在 `config/rules.json`。
- **异常可追溯**：被拒绝的记录会保留源文件、原始行号、规则编号、原因和原始字段。
- **迁移可重跑**：每个数据集在一个事务内替换目标表并记录迁移运行；重复执行后业务结果一致。
- **多种查看方式**：提供交互看板、可直接打开的静态快照，以及含看板和异常清单的 Excel 总览。

## 处理流程

```text
data/raw/*.csv
      │
      ├─ 结构校验：表头或列数错误直接失败并回滚
      │
      ├─ 业务规则：接收的行写入目标表，拒绝的行写入 migration_log
      │
      └─ 每个数据集一个事务：替换目标表 + 写入 migration_run
                         │
                         ▼
                  data/migration_demo.db
                         │
          ┌──────────────┼──────────────┐
          ▼              ▼              ▼
      本地看板        静态演示       Excel 总览
```

设计上的几个取舍：

- **结构错误直接失败**：表头或列数不对说明源文件本身有问题，不把它当成某一行数据异常。
- **数据质量问题逐行处理**：一条坏数据不会中断整批迁移，但会留下可追踪的日志。
- **重复与冲突规则有明确顺序**：只和已经接收的第一条记录比较，被拒绝的行不进入比较集合。
- **数据库约束作为最后一道检查**：规则表之外，主键、外键和 `CHECK` 约束仍会参与验收。

## 示例数据结果

以下是仓库自带样例的一次迁移结果：

| 数据域 | 原始记录 | 接收 | 拒绝 | 目标表 |
|---|---:|---:|---:|---|
| 培训台账 | 1,000 | 940 | 60 | `employee` 200、`training_record` 940 |
| 医药代表拜访 | 2,225 | 2,110 | 115 | `hcp` 189、`rep` 21、`visit` 1,900 |

- 培训状态按统计日计算。统计日为 2026-12-16 时，已完成 537、逾期 202、待完成 201。
- 培训的 60 条拒绝记录覆盖缺编号、名册外、日期无效、标记无效、重复和冲突六类原因，每类 10 条。
- 拜访数据接收后外键违规 0 条。
- 修改统计日后，逾期和待完成的数量会随之变化。例如使用 `--reference-date 2026-12-17` 时，逾期为 235。

## 快速开始

需要 Python 3.10+。迁移和看板使用标准库，生成工作簿需要 `openpyxl`。

在项目根目录执行：

```bash
pip install -r requirements.txt
python run_all.py
```

`run_all.py` 会依次完成迁移、运行测试、生成总览工作簿与拒绝日志，并更新静态演示。Windows 也可以运行 `run_all.bat`。

启动交互看板：

```bash
python -m pharma_workbench serve
```

浏览器打开 <http://127.0.0.1:8000>。

常用命令：

| 用途 | 命令 |
|---|---|
| 只执行迁移 | `python -m pharma_workbench migrate --dataset all` |
| 查看指定统计日的培训状态 | `python -m pharma_workbench status --reference-date 2026-12-17` |
| 运行验收检查 | `python -m pharma_workbench validate` |
| 运行测试 | `python -m unittest discover -s tests` |

## 主要产物

| 路径 | 内容 |
|---|---|
| [deliverables/实施总览.xlsx](deliverables/实施总览.xlsx) | 总览、培训看板、培训异常、拜访看板、拜访异常、验收用例、规则说明和运行记录 |
| [demo/index.html](demo/index.html) | 可直接打开的静态演示快照 |
| [data/migration_demo.db](data/migration_demo.db) | 迁移后的 SQLite 数据库 |
| [data/migration_log.csv](data/migration_log.csv) | 两个数据集最近一次运行的拒绝明细 |

## 测试与验收

- `python -m unittest discover -s tests`：覆盖培训六类规则、拜访规则、对账恒等式、外键检查、重复执行的一致性、CLI 返回码、看板接口和页面冒烟。
- `python -m pharma_workbench validate`：执行 17 项验收检查，核对数量、规则分布、外键和统计日边界。
- `python scripts/benchmark.py`：临时生成 5 万条培训记录做规模基准，仅在本地验证写入耗时，结果不代表生产性能。

手工核对步骤见 [本地验收清单](docs/验收清单.md)，本地执行结果见 [验证记录](docs/验证记录.md)。

## 目录结构

```text
pharma-data-migration-workbench/
├─ pharma_workbench/           # 迁移、规则、报表、看板和静态演示
├─ config/rules.json           # 规则编号、名称与说明
├─ data/
│  ├─ raw/                     # 合成 CSV
│  ├─ migration_demo.db        # 迁移后的 SQLite 数据库
│  └─ migration_log.csv        # 拒绝明细
├─ deliverables/               # 生成的总览工作簿
├─ demo/index.html             # 静态演示快照
├─ docs/                       # 验收清单、验证记录和界面截图
├─ scripts/                    # 数据生成与规模基准
├─ tests/                      # unittest
├─ wwwroot/                    # 看板前端资源
├─ schema.sql
├─ run_all.py
└─ requirements.txt
```

## 边界与限制

- 数据和业务场景均为合成示例，用于展示数据层迁移与核对流程；不是真实业务系统的产品配置，也不代表真实客户交付。
- 项目使用本机 SQLite，看板默认只监听 `127.0.0.1`，没有登录、权限、HTTPS 或面向公网部署的防护。
- 当前规则和规模基准只针对仓库中的样例数据；接入真实系统需要补充权限、审计、回滚和并发方案，并重新做验收。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
