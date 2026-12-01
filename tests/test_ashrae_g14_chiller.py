"""ASHRAE Guideline 14-2002 冰水主機表 1 試算函數測試。"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest

from pygreenbuild.metrics import ashrae14_2002_model, ashrae14_2002_table
from pygreenbuild.metrics.ashrae_g14_chiller import (
    _g14_cop_measured,
    _g14_eq1_inv_cop,
    _g14_eq2_alpha,
    _g14_eq3_beta,
    _g14_eq4_cop_base,
    _g14_q_evap,
)

# 參考文件表 1 第一列（四捨五入後的文件值）
_ROW1 = {
    "tcwrt_c": 21.06,
    "tchwst_c": 6.72,
    "tchwrt_c": 9.22,
    "flow": 3210.0,
    "power": 127.0,
    "qevap": 559.9,
    "cop": 4.41,
    "tcwrt_k": 294.2,
    "tchwst_k": 279.9,
    "ratio": 1.0512,
    "alpha": 98.3,
    "beta": 1501.0,
    "a2_doc": 1334.8,
}

_TABLE1_SOURCE = pd.DataFrame(
    {
        "日期時間": [
            "2005/2/8 12:17:44",
            "2005/2/8 12:22:44",
            "2005/2/8 12:27:44",
            "2005/2/8 12:32:44",
            "2005/2/8 12:37:44",
            "2005/2/8 12:42:44",
        ],
        "Tcwrt": [21.06, 21.56, 21.94, 21.39, 21.83, 21.06],
        "Tchwst": [6.72, 6.44, 6.50, 6.61, 6.44, 6.50],
        "Tchwrt": [9.22, 8.94, 8.72, 9.06, 8.83, 9.17],
        "Vchw": [3210] * 6,
        "Pchiller": [127.0, 119.0, 126.0, 126.0, 122.0, 118.0],
    }
)

_CH01 = Path(__file__).resolve().parent / "data" / "CH01.csv"


def _assert_rounded(series: pd.Series, ndigits: int) -> None:
    numeric = pd.to_numeric(series, errors="raise")
    pd.testing.assert_series_equal(numeric, numeric.round(ndigits))


_TABLE_KWARGS = {
    "datetime_col": "日期時間",
    "tcwrt_col": "Tcwrt",
    "tchwst_col": "Tchwst",
    "tchwrt_col": "Tchwrt",
    "power_col": "Pchiller",
    "flow_lpm": "Vchw",
}


class TestG14Formulas:
    def test_q_evap_matches_table1_row1(self) -> None:
        q = _g14_q_evap(_ROW1["flow"], _ROW1["tchwrt_c"], _ROW1["tchwst_c"])
        assert q == pytest.approx(_ROW1["qevap"], abs=0.1)

    def test_cop_matches_table1_row1(self) -> None:
        q = _g14_q_evap(_ROW1["flow"], _ROW1["tchwrt_c"], _ROW1["tchwst_c"])
        cop = _g14_cop_measured(q, _ROW1["power"])
        assert cop == pytest.approx(_ROW1["cop"], abs=0.01)

    def test_alpha_matches_table1_row1(self) -> None:
        q = _g14_q_evap(_ROW1["flow"], _ROW1["tchwrt_c"], _ROW1["tchwst_c"])
        cop = _g14_cop_measured(q, _ROW1["power"])
        alpha = _g14_eq2_alpha(
            cop,
            _ROW1["tcwrt_c"] + 273.15,
            _ROW1["tchwst_c"] + 273.15,
            q,
        )
        assert alpha == pytest.approx(_ROW1["alpha"], abs=0.1)

    def test_beta_with_document_a2(self) -> None:
        q = _g14_q_evap(_ROW1["flow"], _ROW1["tchwrt_c"], _ROW1["tchwst_c"])
        cop = _g14_cop_measured(q, _ROW1["power"])
        tcwrt_k = _ROW1["tcwrt_c"] + 273.15
        tchwst_k = _ROW1["tchwst_c"] + 273.15
        alpha = _g14_eq2_alpha(cop, tcwrt_k, tchwst_k, q)
        beta = _g14_eq3_beta(alpha, _ROW1["a2_doc"], tcwrt_k, tchwst_k)
        assert beta == pytest.approx(_ROW1["beta"], abs=1.0)

    def test_eq4_cop_base_finite_with_table2_coefficients(self) -> None:
        q = _g14_q_evap(_ROW1["flow"], _ROW1["tchwrt_c"], _ROW1["tchwst_c"])
        cop_base = _g14_eq4_cop_base(
            _ROW1["tcwrt_c"] + 273.15,
            _ROW1["tchwst_c"] + 273.15,
            q,
            a0=291.96,
            a1=6.0759,
            a2=1334.8,
        )
        assert cop_base > 1.0
        inv = _g14_eq1_inv_cop(
            _ROW1["tcwrt_c"] + 273.15,
            _ROW1["tchwst_c"] + 273.15,
            q,
            291.96,
            6.0759,
            1334.8,
        )
        assert inv == pytest.approx(1.0 / cop_base)

    def test_zero_power_cop_is_nan(self) -> None:
        assert math.isnan(_g14_cop_measured(500.0, 0.0))

    def test_non_positive_flow_q_evap_is_nan(self) -> None:
        assert math.isnan(_g14_q_evap(0.0, 9.22, 6.72))


class TestAshrae142002Table:
    def test_table1_source_writes_expected_columns(
        self, tmp_path: Path
    ) -> None:
        src = tmp_path / "raw.csv"
        dst = tmp_path / "table1.csv"
        _TABLE1_SOURCE.to_csv(src, index=False, encoding="utf-8-sig")

        out = ashrae14_2002_table(src, dst, **_TABLE_KWARGS)
        assert dst.exists()
        assert list(out.columns) == [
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
        ]
        assert len(out) == 6
        assert out["日期時間"].iloc[0] == "2005-02-08 12:17:44"
        assert out["Qevap"].iloc[0] == pytest.approx(559.88, abs=0.005)
        assert out["COP"].iloc[0] == pytest.approx(4.41, abs=0.005)
        assert out["Tcwrt_K"].iloc[0] == pytest.approx(294.21, abs=0.005)
        for col in ("Qevap", "COP", "Tcwrt_K", "Tchwst_K"):
            _assert_rounded(out[col], 2)
        _assert_rounded(out["Tcwrt/Tchwst"], 4)
        assert "alpha" not in out.columns
        assert "beta" not in out.columns
        reloaded = pd.read_csv(dst, encoding="utf-8-sig")
        assert len(reloaded) == 6

    def test_constant_flow_and_drop_invalid(self, tmp_path: Path) -> None:
        src = tmp_path / "mixed.csv"
        dst = tmp_path / "out.csv"
        df = _TABLE1_SOURCE.copy()
        df.loc[0, "Pchiller"] = 0.0
        df.to_csv(src, index=False)

        out = ashrae14_2002_table(
            src,
            dst,
            datetime_col="日期時間",
            tcwrt_col="Tcwrt",
            tchwst_col="Tchwst",
            tchwrt_col="Tchwrt",
            power_col="Pchiller",
            flow_lpm=3210.0,
            drop_invalid=True,
        )
        assert len(out) == 5
        assert (out["Pchiller"] > 0).all()
        assert (out["Vchw"] == 3210.0).all()

    def test_invalid_datetime_raises(self, tmp_path: Path) -> None:
        src = tmp_path / "bad.csv"
        dst = tmp_path / "out.csv"
        df = _TABLE1_SOURCE.copy()
        df.loc[0, "日期時間"] = "不是日期時間"
        df.to_csv(src, index=False)
        with pytest.raises(ValueError, match="不是日期時間格式"):
            ashrae14_2002_table(src, dst, **_TABLE_KWARGS)

    def test_missing_column_raises(self, tmp_path: Path) -> None:
        src = tmp_path / "raw.csv"
        dst = tmp_path / "out.csv"
        _TABLE1_SOURCE.to_csv(src, index=False)
        kwargs = dict(_TABLE_KWARGS)
        kwargs["power_col"] = "missing"
        with pytest.raises(ValueError, match="耗電"):
            ashrae14_2002_table(src, dst, **kwargs)

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            ashrae14_2002_table(
                tmp_path / "no.csv",
                tmp_path / "out.csv",
                **_TABLE_KWARGS,
            )

    @pytest.mark.skipif(not _CH01.exists(), reason="本機測試資料 CH01.csv 不存在")
    def test_ch01_sample_file(self, tmp_path: Path) -> None:
        dst = tmp_path / "CH01_g14_table1.csv"
        out = ashrae14_2002_table(
            _CH01,
            dst,
            datetime_col="YmdHM",
            tcwrt_col="CH01_冷卻水回水溫度",
            tchwst_col="CH01_冰水出水溫度",
            tchwrt_col="CH01_冰水回水溫度",
            power_col="CH01_耗電量",
            flow_lpm=4500.0,
        )
        assert dst.exists()
        assert len(out) >= 2
        assert out["Qevap"].gt(0).all()
        assert out["COP"].gt(0).all()
        assert "alpha" not in out.columns
        assert out["日期時間"].str.match(r"\d{4}-\d{2}-\d{2} ").all()


class TestAshrae142002Model:
    def test_adds_alpha_beta_and_coefficients(self, tmp_path: Path) -> None:
        src = tmp_path / "raw.csv"
        table_path = tmp_path / "table1.csv"
        model_path = tmp_path / "model.csv"
        _TABLE1_SOURCE.to_csv(src, index=False, encoding="utf-8-sig")
        ashrae14_2002_table(src, table_path, **_TABLE_KWARGS)
        out = ashrae14_2002_model(table_path, model_path)

        assert model_path.exists()
        assert list(out.columns[-5:]) == ["alpha", "beta", "A0", "A1", "A2"]
        assert out["alpha"].notna().all()
        assert out["beta"].notna().all()
        _assert_rounded(out["alpha"], 3)
        _assert_rounded(out["beta"], 3)
        for col in ("A0", "A1", "A2"):
            _assert_rounded(out[col], 2)
            assert (out[col] == out[col].iloc[0]).all()

    def test_plot_writes_two_pngs(self, tmp_path: Path) -> None:
        pytest.importorskip("matplotlib")
        src = tmp_path / "raw.csv"
        table_path = tmp_path / "table1.csv"
        model_path = tmp_path / "model.csv"
        _TABLE1_SOURCE.to_csv(src, index=False, encoding="utf-8-sig")
        ashrae14_2002_table(src, table_path, **_TABLE_KWARGS)
        ashrae14_2002_model(table_path, model_path, plot=True)
        assert (tmp_path / "model_fig1.png").exists()
        assert (tmp_path / "model_fig2.png").exists()

    def test_missing_required_column_raises(self, tmp_path: Path) -> None:
        src = tmp_path / "bad.csv"
        dst = tmp_path / "out.csv"
        pd.DataFrame({"Qevap": [1.0, 2.0]}).to_csv(src, index=False)
        with pytest.raises(ValueError, match="COP"):
            ashrae14_2002_model(src, dst)
