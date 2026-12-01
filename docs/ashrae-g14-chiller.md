# 冰水主機 M&V（ASHRAE Guideline 14-2002）

模組：`pygreenbuild.metrics.ashrae_g14_chiller`

```python
from pygreenbuild.metrics import ashrae14_2002_table, ashrae14_2002_model
```

本模組採用 **ASHRAE Guideline 14-2002** 算法。

若想使用 ASHRAE Guideline 14-2014 或最新 ASHRAE Guideline 14-2023，請期待後續推出。

公開函數：

- `ashrae14_2002_table`：由運轉檔產出表 1（Qevap、COP、絕對溫度等）
- `ashrae14_2002_model`：由表 1 檔算出 α、β、A0、A1、A2，可選畫圖 1、圖 2

節能量計算將於後續推出。

---

## `ashrae14_2002_table`

讀取冰水主機運轉檔（CSV 或 Parquet），挑出指定的日期時間、溫度、耗電與流量，計算參考文件「表 1：試算範例表」的量測欄位，寫出新檔並回傳相同內容的 DataFrame。α、β 與 A0、A1、A2 不在此函數輸出，請接著呼叫 `ashrae14_2002_model`。

輸入的日期時間必須是**單一欄位**。若該欄無法解析為日期時間，函數會丟出錯誤，請先改成可解析格式（例如 `2024-01-01 12:17:44`）再執行。

### 輸入參數

| 參數 | 型別 | 單位 | 意義 |
|------|------|------|------|
| `input_path` | `str` 或 `Path` | 不適用 | 輸入檔（`.csv` 或 `.parquet`） |
| `output_path` | `str` 或 `Path` | 不適用 | 輸出檔（`.csv` 或 `.parquet`） |
| `datetime_col` | `str` | 不適用 | 日期時間欄名（單一欄位） |
| `tcwrt_col` | `str` | 不適用 | 冷卻水進水溫度欄名（℃）。現場「冷卻水回水」通常即進入冷凝器的進水溫度 |
| `tchwst_col` | `str` | 不適用 | 冰水出水溫度欄名（℃） |
| `tchwrt_col` | `str` | 不適用 | 冰水回水溫度欄名（℃） |
| `power_col` | `str` | 不適用 | 總耗電欄名（kW） |
| `flow_lpm` | `float` 或 `str` | L/min（數值）或不適用（欄名） | 流量常數，或流量欄名 |
| `drop_invalid` | `bool` | 不適用 | `True`（預設）時只保留 Qevap、COP 有效的列 |

### 回傳值

| 型別 | 單位 | 意義 |
|------|------|------|
| `pd.DataFrame` | 見輸出欄位表 | 與輸出檔相同的表 1 資料 |

### 使用範例

```python
from pathlib import Path
import pandas as pd
from pygreenbuild.metrics import ashrae14_2002_table

src = Path("chiller_raw.csv")
pd.DataFrame(
    {
        "日期時間": ["2005-02-08 12:17:44", "2005-02-08 12:22:44"],
        "Tcwrt": [21.06, 21.56],
        "Tchwst": [6.72, 6.44],
        "Tchwrt": [9.22, 8.94],
        "Vchw": [3210, 3210],
        "Pchiller": [127.0, 119.0],
    }
).to_csv(src, index=False)

table = ashrae14_2002_table(
    src,
    "chiller_g14_table1.csv",
    datetime_col="日期時間",
    tcwrt_col="Tcwrt",
    tchwst_col="Tchwst",
    tchwrt_col="Tchwrt",
    power_col="Pchiller",
    flow_lpm="Vchw",
)
```

`tests/data/CH01.csv` 可用 `YmdHM` 作為日期時間欄。該檔沒有流量欄，須另外提供實測流量：

```python
from pygreenbuild.metrics import ashrae14_2002_table

df = ashrae14_2002_table(
    "tests/data/CH01.csv",
    "CH01_g14_table1.csv",
    datetime_col="YmdHM",
    tcwrt_col="CH01_冷卻水回水溫度",
    tchwst_col="CH01_冰水出水溫度",
    tchwrt_col="CH01_冰水回水溫度",
    power_col="CH01_耗電量",
    flow_lpm=4500.0,  # 範例常數；請改為實際 Vchw（L/min）
)
```

### 可能引發的例外

| 例外 | 發生條件 |
|------|----------|
| `FileNotFoundError` | `input_path` 不存在 |
| `ValueError` | 指定欄位不在檔內；日期時間無法解析；輸入為 Excel；沒有有效運轉列 |

### 使用限制、資料前提與注意事項

- 日期與時間須寫在同一欄。請勿拆成日期、時、分三欄。
- 可解析的例子：`2024-01-01 12:17:44`、`2005/2/8 12:17:44`、`202401011217`（12 碼 `YYYYMMDDHHMM`）。
- 停機（耗電 ≤ 0）或冷凍能力 ≤ 0 的列，預設會被 `drop_invalid=True` 排除。
- `Qevap` 使用「回水 − 出水」，不用絕對值；出水高於回水時該列無效。
- `tests/data/CH01.csv` 沒有冰水流量欄；未提供實測 `Vchw` 時不可把範例常數當成真實負荷。
- `Qevap`、`COP`、`Tcwrt_K`、`Tchwst_K` 寫入前四捨五入至小數點後 2 位；`Tcwrt/Tchwst` 至小數點後 4 位。後續 `ashrae14_2002_model` 會讀這些已捨入的數值。

### 輸出欄位

輸出列依 `日期時間` 由早到晚排序。

| 欄名 | 型別 | 單位 | 意義 |
|------|------|------|------|
| `日期時間` | `str` | 不適用 | 來源時間戳，格式 `YYYY-MM-DD HH:MM:SS` |
| `Tcwrt` | `float` | ℃ | 冷卻水進水溫度 |
| `Tchwst` | `float` | ℃ | 冰水出水溫度 |
| `Tchwrt` | `float` | ℃ | 冰水回水溫度 |
| `Vchw` | `float` | L/min | 冰水主幹管流量；`flow_lpm` 若為數字，每一列都是該常數 |
| `Pchiller` | `float` | kW | 冰水主機總耗電 |
| `Qevap` | `float` | kW | 蒸發器冷凍能力（小數點後 2 位） |
| `COP` | `float` | 無因次 | 實測性能係數（小數點後 2 位） |
| `Tcwrt_K` | `float` | K | 冷卻水進水絕對溫度（小數點後 2 位） |
| `Tchwst_K` | `float` | K | 冰水出水絕對溫度（小數點後 2 位） |
| `Tcwrt/Tchwst` | `float` | 無因次 | 絕對溫度比（小數點後 4 位） |

### 計算公式

水的密度 ρw = 1 kg/L，比熱 Cp,w = 4.186 kJ/(kg·℃)。分母 60 把 L/min 換成對應的秒，使 `Qevap` 為 kW。`Tcwrt_K`、`Tchwst_K` 用絕對溫度。

$$
Q_{\mathrm{evap}} = \frac{V_{\mathrm{chw}} (t_{\mathrm{chwrt}} - t_{\mathrm{chwst}}) \rho_{w} C_{p,w}}{60}
$$

$$
\mathrm{COP} = \frac{Q_{\mathrm{evap}}}{P_{\mathrm{chiller}}}
$$

$$
T_{\mathrm{cwrt}} = t_{\mathrm{cwrt}} + 273.15
$$

$$
T_{\mathrm{chwst}} = t_{\mathrm{chwst}} + 273.15
$$

$$
\frac{T_{\mathrm{cwrt}}}{T_{\mathrm{chwst}}}
$$

---

## `ashrae14_2002_model`

讀取 `ashrae14_2002_table` 產出的檔，計算 α、β、A0、A1、A2 五欄並寫出新檔。A0、A1、A2 由全表迴歸得到，每一列寫入同一組係數。

`plot=True` 時另存兩張 PNG（需安裝 matplotlib，例如 `pip install matplotlib`）：

- `*_fig1.png`：A2 係數迴歸分析圖（橫軸 `Tcwrt/Tchwst`，縱軸 α）
- `*_fig2.png`：A0 及 A1 係數迴歸分析圖（橫軸 `Tcwrt`（K），縱軸 β）

預設圖檔與輸出檔同資料夾：`{輸出檔主檔名}_fig1.png`、`{輸出檔主檔名}_fig2.png`。可用 `plot_dir` 改存放位置。

### 輸入參數

| 參數 | 型別 | 單位 | 意義 |
|------|------|------|------|
| `input_path` | `str` 或 `Path` | 不適用 | 第一個函數產出的檔 |
| `output_path` | `str` 或 `Path` | 不適用 | 輸出檔 |
| `plot` | `bool` | 不適用 | `True` 時畫圖 1、圖 2；預設 `False` |
| `plot_dir` | `str`、`Path` 或 `None` | 不適用 | 圖檔資料夾；`None` 時與輸出檔同一層 |

### 回傳值

| 型別 | 單位 | 意義 |
|------|------|------|
| `pd.DataFrame` | 見輸出欄位表 | 輸入表加上 α、β、A0、A1、A2 |

### 使用範例

```python
from pygreenbuild.metrics import ashrae14_2002_table, ashrae14_2002_model

table = ashrae14_2002_table(
    "chiller_raw.csv",
    "chiller_g14_table1.csv",
    datetime_col="日期時間",
    tcwrt_col="Tcwrt",
    tchwst_col="Tchwst",
    tchwrt_col="Tchwrt",
    power_col="Pchiller",
    flow_lpm="Vchw",
)

model = ashrae14_2002_model(
    "chiller_g14_table1.csv",
    "chiller_g14_model.csv",
    plot=True,  # 可省略；預設不畫圖
)
```

### 可能引發的例外

| 例外 | 發生條件 |
|------|----------|
| `FileNotFoundError` | `input_path` 不存在 |
| `ValueError` | 缺少 `Qevap`、`COP`、`Tcwrt_K`、`Tchwst_K`、`Tcwrt/Tchwst`；或有效列少於 2 筆 |
| `ImportError` | `plot=True` 但未安裝 matplotlib |

### 使用限制、資料前提與注意事項

- 輸入須為 `ashrae14_2002_table` 的輸出格式。
- 參考文件表 1 只列出 6 筆作為格式範例；該表印刷的 β、A2 來自完整資料集（A2 = 1334.8），不是這 6 筆自行迴歸的結果。
- 圖檔標題為「A2 係數迴歸分析圖」「A0 及 A1 係數迴歸分析圖」；斜率分別為 A2 與 A1，圖 2 截距為 −A0。
- 迴歸使用寫入前的全精度 α、β；輸出檔的 α、β 與 A0、A1、A2 再四捨五入。

### 輸出欄位

在輸入檔既有欄位之後新增：

| 欄名 | 型別 | 單位 | 意義 |
|------|------|------|------|
| `alpha` | `float` | kW | 式 2 的 α（小數點後 3 位） |
| `beta` | `float` | kW | 式 3 的 β（小數點後 3 位） |
| `A0` | `float` | 無因次 | 圖 2 截距取負（小數點後 2 位） |
| `A1` | `float` | 無因次 | 圖 2 斜率（小數點後 2 位） |
| `A2` | `float` | 無因次 | 圖 1 斜率（小數點後 2 位） |

### 計算公式

$$
\alpha = \left( \frac{1}{\mathrm{COP}} + 1 - \frac{T_{\mathrm{cwrt}}}{T_{\mathrm{chwst}}} \right) Q_{\mathrm{evap}}
$$

以 α 對 `Tcwrt/Tchwst` 做線性迴歸，斜率即 A2，再代入：

$$
\beta = \alpha + A_{2} \frac{T_{\mathrm{cwrt}}}{T_{\mathrm{chwst}}}
$$

以 β 對 `Tcwrt`（K）做線性迴歸：斜率為 A1，截距為 −A0。後續節能量函數會把 A0、A1、A2 代入基準線方程式（式 1／式 4）：

$$
\frac{1}{\mathrm{COP}} = -1 + \frac{T_{\mathrm{cwrt}}}{T_{\mathrm{chwst}}} + \frac{-A_{0} + A_{1} T_{\mathrm{cwrt}} - A_{2} (T_{\mathrm{cwrt}} / T_{\mathrm{chwst}})}{Q_{\mathrm{evap}}}
$$
