# TFT DC 数据处理程序

这是一个用于处理氧化物晶体管 DC 测试 CSV raw 数据的本地桌面程序。当前版本针对 Keysight/B1500A 导出的 `SetupTitle`、`TestParameter`、`DataName`、`DataValue` 格式实现。

## 独立 Python 环境

项目使用当前目录下的 `.venv` 作为独立 Python 环境，不依赖系统 Python 包。

首次运行：

```powershell
.\setup_venv.ps1
```

启动程序：

```powershell
.\run_app.ps1
```

运行测试：

```powershell
.\run_tests.ps1
```

`setup_venv.ps1` 会优先使用 Codex bundled Python 创建 `.venv`，如果没有 bundled Python，则尝试使用本机 `py` 或 `python` 创建虚拟环境。后续安装依赖、运行程序和测试都使用 `.venv\Scripts\python.exe`。

## 功能

- 支持拖拽或文件选择一次导入多个 `.csv` 文件。
- 自动识别：
  - `ID-VG Linear`：线性区转移曲线
  - `ID-VG Saturation`：饱和区转移曲线
  - `ID-VD`：输出曲线
- 从 `DataName` 和 `DataValue` 提取有效数据，忽略设备导出的其他参数行。
- 支持 W、L、Ci 单位切换，内部统一换算到 SI 单位。
- 固定电流法提取阈值电压，默认 `Iref = 1e-10 * W/L A`。
- 计算最大跨导和迁移率：
  - 线性区：`mu = L / (W * Ci * VD) * gm`
  - 饱和区：`mu = 2L / (W * Ci) * slope(sqrt(ID)-VG)^2`
- 使用 SQLite 管理批次和历史数据。
- 支持单条/多条曲线绘制、Vth 和迁移率分布图、图像保存。

## 数据导出

程序支持两种导出：

- `导出选中数据`：导出表格中选中的曲线。选择 `.csv` 时只导出曲线点数据；选择 `.zip` 时导出完整处理包。
- `导出全部处理数据`：导出数据库中所有已处理数据，生成一个 `.zip` 文件。

完整处理包包含：

- `curves_summary.csv`：每条曲线的文件、批次、Vth、gm、迁移率、状态等汇总结果。
- `curve_points.csv`：所有提取后的曲线点数据，含正扫/反扫分段和输出曲线 VG 分组。
- `device_parameters.csv`：每条曲线导入时使用的 W、L、Ci、Iref 参数。
- `batches.csv`：批次列表。
- `metadata.json`：设备导出的测试参数元数据和列信息。

程序数据库文件为 `tft_dc_data.sqlite3`，位于项目根目录。
