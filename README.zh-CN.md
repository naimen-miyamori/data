# Sample Superstore 销售业绩仪表板

[English](README.md) | **简体中文**

这是一个根据 **Sample - Superstore** Excel 工作簿生成的单文件交互式 HTML 仪表板。项目还附带一套独立核对工具，用来证明页面上的每个数字都与工作簿一致。

![仪表板预览](dashboard_preview.png)

用任意浏览器打开 `dashboard.html` 即可。它不依赖任何外部资源，离线也能使用。

## 仪表板内容

| 板块 | 内容 |
|---|---|
| 顶部横幅 | 全时段每周销售额 |
| 按区域（Region） | 销售总额、与上一年相比的变化，以及标出最低月和最高月的月度迷你图 |
| 按州/省（State） | 美国各州和加拿大各省按销售额着色并按气泡大小显示；悬停可查看销售额最高的城市；下方列出前 4 名 |
| 按品类（Category） | 排序条形图，含占比和同比变化 |
| 品类销售趋势 | 各品类的月度销售额，三行使用同一刻度；每个品类的峰值月份高亮显示 |
| 按子品类（Sub-Category） | 逐月点阵图加排序总额 |
| 按客户细分（Segment） | 总计及三个细分市场的销售额、占比和同比变化 |
| 制造商前十 | 销售额排名前 10 的制造商 |

交互控件：

- **Order year（订单年份）** 按钮会同时筛选所有板块，可选择任意年份组合。
- **Table view（表格视图）** 以表格列出页面上的全部数字，无需悬停也能读到每个值。
- **Print / PDF** 打印页面或另存为 PDF。
- 支持直接链接到某个筛选状态，例如 `dashboard.html#years=2025,2026&tables=1`。

页面上所有百分比变化，都是用**所选年份中最晚的一年**与其前一个自然年比较。如果数据中没有前一年，页面会显示 "no prior year"（无上一年数据）。

## 快速开始

本仓库**不包含**工作簿文件。请把你的工作簿放在：

```
data/Sample - Superstore.xlsx
```

然后生成仪表板：

```bash
python3 build_dashboard.py
```

只需要 Python 3 标准库。可选参数：

```bash
python3 build_dashboard.py --xlsx path/to/workbook.xlsx --out dashboard.html
```

生成前会先校验数据。只要发现任何会导致数字出错的问题，脚本就会停止，不会写出仪表板。正常运行时会打印类似下面的摘要：

```
rows        10,194  (Canada 200, United States 9,994)
order dates 2023-01-03 .. 2026-12-30
total sales $2,326,534.35
checks      columns, missing values, types, dates, key consistency, 9 reconciliations: all passed
```

## 核对数字

`verify.sh` 会重新生成仪表板并进行端到端核对：

```bash
# 首次准备环境
python3 -m venv tools/.venv
tools/.venv/bin/pip install -r tools/requirements.txt
(cd tools/node_env && npm ci)

# 重新生成并核对
./verify.sh                              # 或：./verify.sh path/to/workbook.xlsx
```

核对分两步进行：

1. `tools/render_check.mjs` 在 jsdom 中加载 `dashboard.html`，针对**每一种年份组合**（四个年份共 15 种）渲染页面，并触发所有悬停事件。它记录页面实际显示的文字；页面脚本一旦报错，核对即失败。
2. `tools/verify_dashboard.py` 用 pandas 重新读取工作簿，以精确的十进制运算重新计算每个数字，并在每种年份组合下比较三类内容：
   - 嵌入页面的数据；
   - 页面计算出的数字；
   - 页面实际渲染的标签和表格。

这套核对与生成脚本和页面代码完全独立，不共用任何代码。当前版本核对了 **62,349 个数值，0 处不一致**。

### 生成时执行的检查

- `Orders` 工作表恰好包含预期的 21 列，没有缺失单元格，也没有 Excel 错误值。
- 销售额为正数，数量为正整数，折扣在 0 到 1 之间。
- 日期是整日序列号；发货日期不早于订单日期；订单编号（Order ID）中的年份与订单日期一致。
- 行编号（Row ID）唯一。每个州只对应一个区域和一个国家，每个子品类只对应一个品类；同一名称不会出现两种大小写写法。
- 所有汇总（区域、品类、子品类、客户细分、州、城市、制造商、每周）加总后都与总计一致，误差不超过半美分。子品类每月都能对上其所属品类，城市每年都能对上其所属州。
- 每个有销售额的州或省在地图上都有对应的形状。

## 数据说明

- **年份范围：** 工作簿中的订单日期从 2023-01-03 到 2026-12-30。
- **加拿大：** 工作簿包含 200 条加拿大订单明细（$29.3K）。这些数据都计入统计，因此地图也显示了加拿大各省。
- **重复行：** 有两行除行编号外与另一行完全相同。它们是公开样例数据本身的一部分，予以**保留**，没有删除。
- **制造商：** 工作簿没有制造商字段。制造商取产品名称的第一个单词，不区分大小写；"HP"、"Hewlett Packard" 和 "Hewlett-Packard" 合并为 Hewlett-Packard。少数在名称后部才出现品牌的产品（例如 "… Covers by GBC"）因此不计入该品牌。
- 不做任何过滤、去重或补值：每一行源数据都恰好计入一次。

## 仓库结构

```
build_dashboard.py         读取工作簿、校验、汇总并写出 dashboard.html（仅用标准库）
dashboard_template.html    页面布局、样式和渲染代码；生成时注入数据
dashboard.html             生成好的仪表板（单文件）
dashboard_preview.png      仪表板截图
assets/na_map.json         预先投影好的美国各州和加拿大各省地图形状
verify.sh                  重新生成并完整核对
tools/
  render_check.mjs         在 jsdom 中针对每种年份组合渲染页面
  verify_dashboard.py      独立的 pandas 核对脚本
  make_map.mjs             重新生成 assets/na_map.json
  requirements.txt         核对所需的 Python 包
  node_env/                核对和地图生成所需的 Node 包
```

## 重新生成地图

`assets/na_map.json` 已提交到仓库，只有在需要修改地图时才要执行这一步。它使用 Natural Earth 1:50m 一级行政区（州/省）数据，属于公有领域：

```bash
mkdir -p tools/geo
curl -L -o tools/geo/ne_50m_admin_1_states_provinces.geojson \
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_1_states_provinces.geojson
(cd tools/node_env && npm ci)
node tools/make_map.mjs tools/geo/ne_50m_admin_1_states_provinces.geojson assets/na_map.json
```

阿拉斯加和夏威夷在数据中没有销售额，因此没有绘制。

## 致谢

- 版式参考了 Pradeep Kumar G 设计的 Tableau 作品 "Sample Superstore – Sales Performance"。
- 地图数据来自 [Natural Earth](https://www.naturalearthdata.com/)，属于公有领域。
- 数据来自 Sample - Superstore 数据集。
