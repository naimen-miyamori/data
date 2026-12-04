# Sample Superstore 销售业绩仪表板

[English](README.md) | **简体中文**

这是一个根据 **Sample - Superstore** Excel 工作簿生成的单文件交互式 HTML 仪表板，复刻了 Pradeep Kumar G 在 Tableau Public 上发布的作品 [Sample Superstore - Sales Performance](https://public.tableau.com/app/profile/pradeepkumar.g/viz/SampleSuperstore-SalesPerformance/viz_) 的版式和交互。项目还附带一套独立核对工具，用来证明页面上的每个数字都与工作簿一致。

![仪表板预览](dashboard_preview.png)

用任意浏览器打开 `dashboard.html` 即可。它不依赖任何外部资源，离线也能使用。

## 仪表板内容

| 板块 | 内容 |
|---|---|
| 顶部横幅 | 当前筛选条件下的每周销售额 |
| 按区域（Region） | 销售总额、与上一年相比的变化，以及标出最低月和最高月的月度迷你图 |
| 按州/省（State） | 美国各州和加拿大各省按销售额着色并按气泡大小显示；下方列出前 4 名 |
| 按品类（Category） | 排序条形图，含占比和同比变化 |
| 品类销售趋势 | 各品类的月度销售额，各行使用同一刻度；每个品类的峰值月份高亮显示 |
| 按子品类（Sub-Category） | 逐月点阵图加排序总额 |
| 按客户细分（Segment） | 总计及三个细分市场的销售额、占比和同比变化 |
| 制造商前十 | 销售额排名前 10 的制造商 |

## 交互（与 Tableau 原作一致）

| Tableau 功能 | 本仪表板中的实现 |
|---|---|
| 年份按钮 | 单击某一年只显示该年；按住 Ctrl/⌘ 单击可增加或去掉年份；再次单击唯一选中的年份则显示全部年份。 |
| 筛选动作（Filter actions） | 单击任意区域、州、品类、子品类、客户细分、制造商、月份或周，即可筛选**其他所有图表**。被单击的图表保留全部标记，未选中的标记变淡。按住 Ctrl/⌘ 单击可多选。单击图表空白处、按 Esc 或使用筛选标签即可清除。 |
| 提示框内嵌图表（Viz in tooltip） | 悬停在某个州上可看到销售额前 5 的城市，悬停在某个制造商上可看到销售额前 5 的产品，均以小条形图显示。 |
| 可折叠容器（Collapsible container） | 列表按钮打开 **Order Details（订单明细）**：显示当前筛选条件下的全部订单明细，最新的在前，支持搜索客户、翻页和下载 CSV（即交叉表下载）。 |
| 下载按钮 | 图片按钮把仪表板保存为 PNG；PDF 按钮打开打印对话框，可在其中另存为 PDF。 |
| 信息图标 | 说明各控件的用法，并链接到原作。 |

另外：

- 页脚的 **Table view（表格视图）** 以表格列出页面上的全部数字，无需悬停也能读到每个值。
- 支持直接链接到某个筛选状态，例如 `dashboard.html#years=2025,2026&tables=1&orders=1&sel={"state":[{"state":"California"}]}`，其中 `sel` 的值是经过 URL 编码的 JSON。
- 页面上所有百分比变化，都是用**所选年份中最晚的一年**与其前一个自然年比较。计算时应用除日期以外的全部筛选条件，因此选中某个月或某一周不会把它变成环比数字。如果数据中没有前一年，页面会显示 "no prior year"（无上一年数据）。

### 与 Tableau 原作的不同之处

- 原作的百分比变化固定为数据中最新一年与前一年比较，不随所选年份变化；本仪表板跟随所选年份中最晚的一年。
- 工作簿包含加拿大订单，因此地图也绘制了加拿大各省。
- 原作右下角链接到作者个人主页的 Twitter 和 LinkedIn 图标没有保留；信息图标改为链接到原作。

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
checks      columns, missing values, types, dates, key consistency, exact row export: all passed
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

1. `tools/render_check.mjs` 在 jsdom 中加载 `dashboard.html`，针对 **130 种筛选场景**渲染页面：
   - 每一种年份组合；
   - 每一个区域、品类、子品类、客户细分、州，以及排名靠前的每个制造商；
   - 月份和周的选择、多选，以及跨图表的组合筛选；
   - 客户搜索、翻页、没有结果的筛选组合，以及无效输入。

   它会触发所有悬停事件，记录页面实际显示的内容，页面脚本一旦报错即失败。它还用真实的点击和按键事件操作各控件（年份按钮、单击标记、Ctrl 多选、清除、Esc、筛选标签、客户搜索、翻页），并检查 19 个操作后的状态。
2. `tools/verify_dashboard.py` 用 pandas 重新读取工作簿，独立地重新实现筛选规则，并用精确的整数运算重新计算每个数字。对每个场景比较：
   - 嵌入页面的订单明细，逐行比较；
   - 页面计算出的数字；
   - 页面显示的标签、表格、订单明细行和 CSV；
   - 标记数量以及哪些标记被淡化。

这套核对与生成脚本和页面代码完全独立，不共用任何代码。当前版本核对了 **762,033 个数值，0 处不一致**。

作为反向验证：只改动一条销售额就会被发现；故意做一个让每个图表也被自身选择筛选的错误版本，点击检查和数值核对都会失败（2,169 处不一致）。

### 生成时执行的检查

- `Orders` 工作表恰好包含预期的 21 列，没有缺失单元格，也没有 Excel 错误值。
- 销售额为正数，数量为正整数，折扣在 0 到 1 之间。
- 日期是整日序列号；发货日期不早于订单日期；订单编号（Order ID）中的年份与订单日期一致。
- 行编号（Row ID）唯一。每个州只对应一个区域和一个国家，每个子品类只对应一个品类；同一名称不会出现两种大小写写法。
- 销售额以 1/100 美分为单位的整数导出，因此页面上的所有加总都是精确的。生成时会检查没有任何销售额超过 4 位小数，并检查导出的明细加总后与工作簿总计一致。
- 每个有销售额的州或省在地图上都有对应的形状。

## 数据说明

- **年份范围：** 工作簿中的订单日期从 2023-01-03 到 2026-12-30。
- **加拿大：** 工作簿包含 200 条加拿大订单明细（$29.3K）。这些数据都计入统计，因此地图也显示了加拿大各省。
- **重复行：** 有两行除行编号外与另一行完全相同。它们是公开样例数据本身的一部分，予以**保留**，没有删除。
- **制造商：** 工作簿没有制造商字段。仪表板使用 Tableau 原作工作簿中的制造商分组（`assets/manufacturer_groups.json`），它把 1,871 个产品名称归入 173 个组，其中一个组是 "Other"。本工作簿中有 10 个产品名称不在该分组中：如果产品名称的第一个单词正好是某个组名，就归入该组（"Xerox 1971" → Xerox），否则归入 "Other"。生成脚本会列出这些名称。
- **页面中的数据：** 为了在浏览器中筛选，`dashboard.html` 包含全部订单明细：订单编号、客户姓名、客户细分、日期、州、城市、邮编、子品类、产品、数量和销售额。分享时请像对待工作簿本身一样对待它。
- 不做任何过滤、去重或补值：每一行源数据都恰好计入一次。

## 仓库结构

```
build_dashboard.py         读取工作簿、校验、导出订单明细并写出 dashboard.html（仅用标准库）
dashboard_template.html    页面布局、筛选/计算和渲染代码；生成时注入数据
dashboard.html             生成好的仪表板（单文件）
dashboard_preview.png      仪表板截图
assets/na_map.json         预先投影好的美国各州和加拿大各省地图形状
assets/manufacturer_groups.json  产品名称 -> 制造商，来自 Tableau 原作工作簿
verify.sh                  重新生成并完整核对
tools/
  render_check.mjs         在 jsdom 中针对 130 种筛选场景渲染页面并测试各控件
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

- 版式、交互和制造商分组来自 Pradeep Kumar G 在 Tableau Public 上发布的作品 "Sample Superstore - Sales Performance"，作者允许下载该工作簿。
- 地图数据来自 [Natural Earth](https://www.naturalearthdata.com/)，属于公有领域。
- 数据来自 Sample - Superstore 数据集。
