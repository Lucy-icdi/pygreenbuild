"""冰水主機節能績效量測與驗證（ASHRAE Guideline 14-2002）。

本模組依參考文件「冰水主機節能績效量測與驗證方法（參考 ASHRAE
Guideline 14-2002）」實作。公開函數：``ashrae14_2002_table``、
``ashrae14_2002_model``；節能量計算將於後續公開。

演算法版本
----------
採用 **ASHRAE Guideline 14-2002** 之冰水主機基準線 COP 方程式。
若需 ASHRAE Guideline 14-2014 或 2023 版，請期待後續推出。
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

__all__ = ["ashrae14_2002_table", "ashrae14_2002_model"]

WATER_DENSITY_KG_PER_L: float = 1.0
WATER_SPECIFIC_HEAT_KJ_PER_KG_C: float = 4.186
KELVIN_OFFSET: float = 273.15
SECONDS_PER_MINUTE: float = 60.0

_TABLE_COLUMNS: tuple[str, ...] = (
    "日期時間",
    "Tcwrt",
    "Tchwst",
    "Tchwrt",
    "Vchw",
    "Pchiller",
    "Qevap",
    "COP",
    "Tcwrt_K",
    "Tchwst_K",
    "Tcwrt/Tchwst",
)
_MODEL_EXTRA_COLUMNS: tuple[str, ...] = ("alpha", "beta", "A0", "A1", "A2")
_MODEL_REQUIRED_COLUMNS: tuple[str, ...] = (
    "Qevap",
    "COP",
    "Tcwrt_K",
    "Tchwst_K",
    "Tcwrt/Tchwst",
)
_TABLE_ROUND2_COLUMNS: tuple[str, ...] = (
    "Qevap",
    "COP",
    "Tcwrt_K",
    "Tchwst_K",
)
_TABLE_ROUND4_COLUMNS: tuple[str, ...] = ("Tcwrt/Tchwst",)
_COMPACT_YMDHM = r"^\d{12}$"


def _as_float(value: Any) -> float:
    """將輸入轉成 float；無法轉換時回傳 NaN。"""
    if value is None:
        return float("nan")
    try:
        if pd.isna(value):
            return float("nan")
    except (TypeError, ValueError):
        pass
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _celsius_to_kelvin(temp_c: float) -> float:
    """攝氏溫度轉絕對溫度。

    Parameters
    ----------
    temp_c :
        攝氏溫度（℃）。

    Returns
    -------
    float
        絕對溫度（K）。輸入為 NaN 時回傳 NaN。
    """
    temp_c = _as_float(temp_c)
    if math.isnan(temp_c):
        return float("nan")
    return temp_c + KELVIN_OFFSET


def _temp_ratio(tcwrt_k: float, tchwst_k: float) -> float:
    """計算 Tcwrt／Tchwst（皆為絕對溫度）。"""
    tcwrt_k = _as_float(tcwrt_k)
    tchwst_k = _as_float(tchwst_k)
    if math.isnan(tcwrt_k) or math.isnan(tchwst_k) or tchwst_k == 0.0:
        return float("nan")
    return tcwrt_k / tchwst_k


def _g14_q_evap(flow_lpm: float, tchwrt_c: float, tchwst_c: float) -> float:
    """計算基準線／改善後蒸發器冷凍能力 Qevap（kW）。

    Qevap = Vchw × (Tchwrt − Tchwst) × ρw × Cpw / 60

    Parameters
    ----------
    flow_lpm :
        冰水主幹管流量 Vchw（L/min）。
    tchwrt_c :
        冰水回水溫度 Tchwrt（℃）。
    tchwst_c :
        冰水出水溫度 Tchwst（℃）。

    Returns
    -------
    float
        冷凍能力（kW）。流量非正或溫度為 NaN 時回傳 NaN。
    """
    flow_lpm = _as_float(flow_lpm)
    tchwrt_c = _as_float(tchwrt_c)
    tchwst_c = _as_float(tchwst_c)
    if math.isnan(flow_lpm) or math.isnan(tchwrt_c) or math.isnan(tchwst_c):
        return float("nan")
    if flow_lpm <= 0.0:
        return float("nan")
    return (
        flow_lpm
        * (tchwrt_c - tchwst_c)
        * WATER_DENSITY_KG_PER_L
        * WATER_SPECIFIC_HEAT_KJ_PER_KG_C
        / SECONDS_PER_MINUTE
    )


def _g14_cop_measured(q_evap: float, power_kw: float) -> float:
    """計算實測性能係數 COP = Qevap／Pchiller。

    Parameters
    ----------
    q_evap :
        冷凍能力（kW）。
    power_kw :
        冰水主機總耗電 Pchiller（kW）。

    Returns
    -------
    float
        實測 COP（無因次）。Qevap 或耗電非正時回傳 NaN。
    """
    q_evap = _as_float(q_evap)
    power_kw = _as_float(power_kw)
    if (
        math.isnan(q_evap)
        or math.isnan(power_kw)
        or q_evap <= 0.0
        or power_kw <= 0.0
    ):
        return float("nan")
    return q_evap / power_kw


def _g14_eq1_inv_cop(
    tcwrt_k: float,
    tchwst_k: float,
    q_evap: float,
    a0: float,
    a1: float,
    a2: float,
) -> float:
    """式 1：基準線 1／COP。

    1/COP = -1 + Tcwrt/Tchwst
            + [-A0 + A1×Tcwrt − A2×(Tcwrt/Tchwst)] / Qevap

    ``Tcwrt``、``Tchwst`` 為絕對溫度（K）。

    Parameters
    ----------
    tcwrt_k :
        冷卻水進水絕對溫度 Tcwrt（K）。
    tchwst_k :
        冰水出水絕對溫度 Tchwst（K）。
    q_evap :
        冷凍能力 Qevap（kW）。
    a0, a1, a2 :
        基準線係數（單位：不適用）。

    Returns
    -------
    float
        1／COP（無因次）。輸入無效或 Qevap 非正時回傳 NaN。
    """
    ratio = _temp_ratio(tcwrt_k, tchwst_k)
    q_evap = _as_float(q_evap)
    a0 = _as_float(a0)
    a1 = _as_float(a1)
    a2 = _as_float(a2)
    tcwrt_k = _as_float(tcwrt_k)
    if (
        math.isnan(ratio)
        or math.isnan(q_evap)
        or math.isnan(a0)
        or math.isnan(a1)
        or math.isnan(a2)
        or math.isnan(tcwrt_k)
        or q_evap == 0.0
    ):
        return float("nan")
    return -1.0 + ratio + (-a0 + a1 * tcwrt_k - a2 * ratio) / q_evap


def _g14_eq2_alpha(
    cop: float,
    tcwrt_k: float,
    tchwst_k: float,
    q_evap: float,
) -> float:
    """式 2：α = (1／COP + 1 − Tcwrt／Tchwst) × Qevap。

    Parameters
    ----------
    cop :
        實測 COP（無因次）。
    tcwrt_k :
        冷卻水進水絕對溫度（K）。
    tchwst_k :
        冰水出水絕對溫度（K）。
    q_evap :
        冷凍能力（kW）。

    Returns
    -------
    float
        α（kW）。COP 非正或輸入為 NaN 時回傳 NaN。
    """
    cop = _as_float(cop)
    q_evap = _as_float(q_evap)
    ratio = _temp_ratio(tcwrt_k, tchwst_k)
    if math.isnan(cop) or math.isnan(q_evap) or math.isnan(ratio) or cop == 0.0:
        return float("nan")
    return (1.0 / cop + 1.0 - ratio) * q_evap


def _g14_eq3_beta(
    alpha: float,
    a2: float,
    tcwrt_k: float,
    tchwst_k: float,
) -> float:
    """式 3：β = α + A2 × (Tcwrt／Tchwst)。

    Parameters
    ----------
    alpha :
        式 2 的 α（kW）。
    a2 :
        圖 1 迴歸斜率 A2（單位：不適用）。
    tcwrt_k :
        冷卻水進水絕對溫度（K）。
    tchwst_k :
        冰水出水絕對溫度（K）。

    Returns
    -------
    float
        β（kW）。輸入為 NaN 時回傳 NaN。
    """
    alpha = _as_float(alpha)
    a2 = _as_float(a2)
    ratio = _temp_ratio(tcwrt_k, tchwst_k)
    if math.isnan(alpha) or math.isnan(a2) or math.isnan(ratio):
        return float("nan")
    return alpha + a2 * ratio


def _g14_eq4_cop_base(
    tcwrt_k: float,
    tchwst_k: float,
    q_evap: float,
    a0: float,
    a1: float,
    a2: float,
) -> float:
    """式 4：將 A0、A1、A2 代入式 1，得到基準線 COP。

    Parameters
    ----------
    tcwrt_k :
        冷卻水進水絕對溫度（K）。
    tchwst_k :
        冰水出水絕對溫度（K）。
    q_evap :
        冷凍能力（kW）。
    a0, a1, a2 :
        迴歸求得之基準線係數（單位：不適用）。

    Returns
    -------
    float
        基準線 COP（無因次）。1／COP 非正時回傳 NaN。
    """
    inv_cop = _g14_eq1_inv_cop(tcwrt_k, tchwst_k, q_evap, a0, a1, a2)
    if math.isnan(inv_cop) or inv_cop <= 0.0:
        return float("nan")
    return 1.0 / inv_cop


def _fit_line(x: np.ndarray, y: np.ndarray, *, what: str) -> tuple[float, float]:
    """最小平方直線迴歸，回傳（斜率, 截距）。"""
    mask = np.isfinite(x) & np.isfinite(y)
    xx = np.asarray(x[mask], dtype=float)
    yy = np.asarray(y[mask], dtype=float)
    if xx.size < 2:
        raise ValueError(f"至少需要 2 筆有效資料才能迴歸{what}。")
    slope, intercept = np.polyfit(xx, yy, 1)
    return float(slope), float(intercept)


def _read_table(path: Path) -> pd.DataFrame:
    """依副檔名讀取 CSV 或 Parquet。"""
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix in {".xlsx", ".xls"}:
        raise ValueError("目前僅支援 CSV／Parquet 輸入，請先另存為 .csv。")
    return pd.read_csv(path, encoding="utf-8-sig")


def _round_columns(
    df: pd.DataFrame, columns: tuple[str, ...], ndigits: int
) -> None:
    """將指定欄位四捨五入至 ``ndigits`` 位小數（就地修改）。"""
    present = [col for col in columns if col in df.columns]
    if present:
        df[present] = df[present].round(ndigits)


def _write_table(df: pd.DataFrame, path: Path) -> None:
    """依副檔名寫出 CSV 或 Parquet。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        df.to_parquet(path, index=False)
        return
    df.to_csv(path, index=False, encoding="utf-8-sig")


def _require_column(df: pd.DataFrame, col: str, role: str) -> None:
    """確認欄位存在。"""
    if col not in df.columns:
        raise ValueError(f"找不到{role}欄位 {col!r}。現有欄位：{list(df.columns)}")


def _parse_datetime_column(series: pd.Series, col: str) -> pd.Series:
    """將單一欄位解析為日期時間；無法解析時要求呼叫端改正格式。"""
    if pd.api.types.is_datetime64_any_dtype(series):
        parsed = pd.to_datetime(series, errors="coerce")
    else:
        text = series.map(lambda value: "" if pd.isna(value) else str(value).strip())
        parsed = pd.to_datetime(text, errors="coerce")
        compact = text.str.match(_COMPACT_YMDHM)
        retry = parsed.isna() & compact.fillna(False)
        if retry.any():
            parsed = parsed.copy()
            parsed.loc[retry] = pd.to_datetime(
                text.loc[retry], format="%Y%m%d%H%M", errors="coerce"
            )

    bad = parsed.isna()
    if bad.any():
        examples = [str(value) for value in series.loc[bad].head(5).tolist()]
        raise ValueError(
            f"欄位 {col!r} 不是日期時間格式。請將該欄改成可解析的日期時間"
            f"（例如 2024-01-01 12:17:44）後再執行。無法解析的例值：{examples}"
        )
    return parsed


def _load_pyplot():
    """延遲載入 matplotlib；僅在 ``plot=True`` 時需要。"""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise ImportError(
            "畫圖需要 matplotlib。請執行：pip install matplotlib"
        ) from exc
    plt.rcParams["font.sans-serif"] = [
        "Microsoft JhengHei",
        "Microsoft YaHei",
        "Noto Sans CJK TC",
        "SimHei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def _plot_regression(
    x: np.ndarray,
    y: np.ndarray,
    slope: float,
    intercept: float,
    *,
    xlabel: str,
    ylabel: str,
    title: str,
    path: Path,
) -> None:
    """畫散點與迴歸直線，寫成 PNG。"""
    plt = _load_pyplot()
    mask = np.isfinite(x) & np.isfinite(y)
    xx = np.asarray(x[mask], dtype=float)
    yy = np.asarray(y[mask], dtype=float)
    fig, ax = plt.subplots()
    ax.scatter(xx, yy)
    x_line = np.linspace(float(np.min(xx)), float(np.max(xx)), 50)
    ax.plot(x_line, slope * x_line + intercept)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.text(
        0.05,
        0.95,
        f"y = {slope:.4g}x {intercept:+.4g}",
        transform=ax.transAxes,
        va="top",
    )
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def ashrae14_2002_table(
    input_path: str | Path,
    output_path: str | Path,
    *,
    datetime_col: str,
    tcwrt_col: str,
    tchwst_col: str,
    tchwrt_col: str,
    power_col: str,
    flow_lpm: float | str,
    drop_invalid: bool = True,
) -> pd.DataFrame:
    """由運轉檔挑出指定欄位，計算表 1 欄位並寫出新檔。

    對齊參考文件表 1：試算範例表（不含 α、β）。日期時間須為單一欄位；
    另新增 ``Qevap``、``COP``、``Tcwrt_K``、``Tchwst_K``、
    ``Tcwrt/Tchwst``。α、β、A0、A1、A2 請用 ``ashrae14_2002_model``。

    採用 ASHRAE Guideline 14-2002 算法；2014／2023 版尚未提供。

    Parameters
    ----------
    input_path :
        輸入檔路徑（.csv 或 .parquet）。單位：不適用。
    output_path :
        輸出檔路徑（.csv 或 .parquet）。單位：不適用。
    datetime_col :
        日期時間欄名。須為可解析的日期時間（例如 ``2024-01-01 12:17:44``）。
        單位：不適用。
    tcwrt_col :
        冷卻水進水溫度欄名（℃）。對應文件 Tcwrt；現場「冷卻水回水」
        通常即進入冷凝器的進水溫度。
    tchwst_col :
        冰水出水溫度欄名（℃）。對應文件 Tchwst。
    tchwrt_col :
        冰水回水溫度欄名（℃）。對應文件 Tchwrt。
    power_col :
        冰水主機總耗電欄名（kW）。對應文件 Pchiller。
    flow_lpm :
        冰水流量 Vchw。若為數字，視為全表常數（L/min）；
        若為字串，視為流量欄名（L/min）。
    drop_invalid :
        ``True``（預設）時只保留 Qevap、COP 皆有效的列。

    Returns
    -------
    pd.DataFrame
        與輸出檔相同內容的表 1 資料。``日期時間`` 為日期時間字串；溫度欄
        ``Tcwrt``／``Tchwst``／``Tchwrt`` 單位為 ℃；``Tcwrt_K``／
        ``Tchwst_K`` 為 K；``Qevap``、``Pchiller`` 為 kW；``Vchw`` 為
        L/min；``COP`` 與 ``Tcwrt/Tchwst`` 無因次。``Qevap``、``COP``、
        ``Tcwrt_K``、``Tchwst_K`` 四捨五入至小數點後 2 位；``Tcwrt/Tchwst``
        四捨五入至小數點後 4 位。

    Raises
    ------
    FileNotFoundError
        輸入檔不存在。
    ValueError
        缺少指定欄位、日期時間格式無法解析，或沒有有效運轉列。
    """
    input_path = Path(input_path)
    output_path = Path(output_path)
    if not input_path.exists():
        raise FileNotFoundError(f"找不到輸入檔：{input_path}")

    source = _read_table(input_path)
    _require_column(source, datetime_col, "日期時間")
    _require_column(source, tcwrt_col, "冷卻水進水溫度 Tcwrt")
    _require_column(source, tchwst_col, "冰水出水溫度 Tchwst")
    _require_column(source, tchwrt_col, "冰水回水溫度 Tchwrt")
    _require_column(source, power_col, "耗電 Pchiller")
    timestamps = _parse_datetime_column(source[datetime_col], datetime_col)

    if isinstance(flow_lpm, str):
        _require_column(source, flow_lpm, "冰水流量 Vchw")
        flow = pd.to_numeric(source[flow_lpm], errors="coerce")
    else:
        flow = pd.Series(float(flow_lpm), index=source.index, dtype=float)

    tcwrt_c = pd.to_numeric(source[tcwrt_col], errors="coerce")
    tchwst_c = pd.to_numeric(source[tchwst_col], errors="coerce")
    tchwrt_c = pd.to_numeric(source[tchwrt_col], errors="coerce")
    power = pd.to_numeric(source[power_col], errors="coerce")

    q_evap = (
        flow
        * (tchwrt_c - tchwst_c)
        * WATER_DENSITY_KG_PER_L
        * WATER_SPECIFIC_HEAT_KJ_PER_KG_C
        / SECONDS_PER_MINUTE
    )
    q_evap = q_evap.where(flow > 0.0)

    cop = q_evap / power
    cop = cop.where((q_evap > 0.0) & (power > 0.0))

    tcwrt_k = tcwrt_c + KELVIN_OFFSET
    tchwst_k = tchwst_c + KELVIN_OFFSET
    ratio = tcwrt_k / tchwst_k
    ratio = ratio.where(tchwst_k != 0.0)

    out = pd.DataFrame(
        {
            "日期時間": timestamps,
            "Tcwrt": tcwrt_c,
            "Tchwst": tchwst_c,
            "Tchwrt": tchwrt_c,
            "Vchw": flow,
            "Pchiller": power,
            "Qevap": q_evap,
            "COP": cop,
            "Tcwrt_K": tcwrt_k,
            "Tchwst_K": tchwst_k,
            "Tcwrt/Tchwst": ratio,
        }
    )

    if drop_invalid:
        valid = out["Qevap"].gt(0) & out["COP"].gt(0)
        out = out.loc[valid]
        if out.empty:
            raise ValueError("沒有有效運轉列（需 Qevap > 0 且 COP > 0）。")

    out = out.sort_values("日期時間", kind="mergesort").reset_index(drop=True)
    out["日期時間"] = out["日期時間"].dt.strftime("%Y-%m-%d %H:%M:%S")

    ordered = [col for col in _TABLE_COLUMNS if col in out.columns]
    extra = [col for col in out.columns if col not in ordered]
    out = out.loc[:, ordered + extra]
    _round_columns(out, _TABLE_ROUND2_COLUMNS, 2)
    _round_columns(out, _TABLE_ROUND4_COLUMNS, 4)

    _write_table(out, output_path)
    return out


def ashrae14_2002_model(
    input_path: str | Path,
    output_path: str | Path,
    *,
    plot: bool = False,
    plot_dir: str | Path | None = None,
) -> pd.DataFrame:
    """由 ``ashrae14_2002_table`` 產出檔計算 α、β、A0、A1、A2 並寫出新檔。

    可選 ``plot=True`` 另存圖 1（A2 迴歸）與圖 2（A0、A1 迴歸）。

    採用 ASHRAE Guideline 14-2002 算法；2014／2023 版尚未提供。

    Parameters
    ----------
    input_path :
        第一個函數產出的檔（.csv 或 .parquet）。單位：不適用。
    output_path :
        輸出檔路徑（.csv 或 .parquet）。單位：不適用。
    plot :
        ``True`` 時繪製圖 1、圖 2。預設 ``False``。單位：不適用。
    plot_dir :
        圖檔資料夾；``None``（預設）時寫在 ``output_path`` 同一層。
        單位：不適用。

    Returns
    -------
    pd.DataFrame
        輸入表加上 ``alpha``、``beta``、``A0``、``A1``、``A2``。
        ``alpha``、``beta`` 單位 kW，四捨五入至小數點後 3 位；A0、A1、A2
        無因次（全表同一組係數），四捨五入至小數點後 2 位。

    Raises
    ------
    FileNotFoundError
        輸入檔不存在。
    ValueError
        缺少表 1 必要欄位，或有效列少於 2 筆而無法迴歸。
    ImportError
        ``plot=True`` 但未安裝 matplotlib。
    """
    input_path = Path(input_path)
    output_path = Path(output_path)
    if not input_path.exists():
        raise FileNotFoundError(f"找不到輸入檔：{input_path}")

    source = _read_table(input_path)
    for col in _MODEL_REQUIRED_COLUMNS:
        _require_column(source, col, col)

    q_evap = pd.to_numeric(source["Qevap"], errors="coerce")
    cop = pd.to_numeric(source["COP"], errors="coerce")
    tcwrt_k = pd.to_numeric(source["Tcwrt_K"], errors="coerce")
    tchwst_k = pd.to_numeric(source["Tchwst_K"], errors="coerce")
    ratio = pd.to_numeric(source["Tcwrt/Tchwst"], errors="coerce")

    alpha = (1.0 / cop + 1.0 - ratio) * q_evap
    alpha = alpha.where(cop > 0.0)

    a2, a2_intercept = _fit_line(
        ratio.to_numpy(dtype=float),
        alpha.to_numpy(dtype=float),
        what="A2（α 對 Tcwrt/Tchwst）",
    )
    beta = alpha + a2 * ratio
    a1, a0_neg = _fit_line(
        tcwrt_k.to_numpy(dtype=float),
        beta.to_numpy(dtype=float),
        what="A0、A1（β 對 Tcwrt）",
    )
    a0 = -a0_neg

    out = source.copy()
    out["alpha"] = alpha
    out["beta"] = beta
    out["A0"] = a0
    out["A1"] = a1
    out["A2"] = a2

    extra_front = [col for col in out.columns if col not in _MODEL_EXTRA_COLUMNS]
    out = out.loc[:, extra_front + list(_MODEL_EXTRA_COLUMNS)]
    _round_columns(out, ("alpha", "beta"), 3)
    _round_columns(out, ("A0", "A1", "A2"), 2)

    _write_table(out, output_path)

    if plot:
        dest = Path(plot_dir) if plot_dir is not None else output_path.parent
        _plot_regression(
            ratio.to_numpy(dtype=float),
            alpha.to_numpy(dtype=float),
            a2,
            a2_intercept,
            xlabel="Tcwrt/Tchwst",
            ylabel="α",
            title="A2 係數迴歸分析圖",
            path=dest / f"{output_path.stem}_fig1.png",
        )
        _plot_regression(
            tcwrt_k.to_numpy(dtype=float),
            beta.to_numpy(dtype=float),
            a1,
            a0_neg,
            xlabel="Tcwrt (K)",
            ylabel="β",
            title="A0 及 A1 係數迴歸分析圖",
            path=dest / f"{output_path.stem}_fig2.png",
        )

    return out
