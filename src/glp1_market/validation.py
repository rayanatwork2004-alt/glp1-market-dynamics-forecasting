"""Test forecasts on synthetic months hidden from the model."""

import numpy as np
import pandas as pd

from glp1_market.forecasting import forecast_series


def backtest(pharma, supplements, horizons=(1, 3, 6), stride=3):
    """Compare SARIMAX with repeating the latest value on the same test months."""
    rows = []
    longest_horizon = max(horizons)
    minimum_training_months = 18

    for frame, segment_key, metric in (
        (pharma, "Brand_Name", "TRx"),
        (supplements, "Supplement_Category", "Total_Sales_USD"),
    ):
        for segment, group in frame.groupby(segment_key):
            series = group.set_index("Month")[metric].sort_index().asfreq("MS")
            if series.isna().any():
                raise ValueError(f"Missing monthly observation for {segment}")

            active_months = np.flatnonzero(series.to_numpy() > 0)
            if not len(active_months):
                continue
            series = series.iloc[active_months[0]:]

            # Leave enough months after each cutoff to check every horizon.
            latest_cutoff = len(series) - longest_horizon
            for cutoff in range(latest_cutoff, minimum_training_months - 1, -stride):
                training_history = series.iloc[:cutoff]
                predictions, model_spec = forecast_series(
                    training_history, longest_horizon, metric, segment
                )

                for horizon in horizons:
                    actual = series.iloc[cutoff + horizon - 1]
                    prediction = predictions.iloc[horizon - 1]
                    test_details = {
                        "Segment": segment,
                        "Metric": metric,
                        "Horizon": horizon,
                        "Origin": training_history.index[-1],
                        "Month": prediction["Month"],
                        "Actual": actual,
                        "Data_Type": "Synthetic",
                    }
                    rows.append({
                        **test_details,
                        "Model": "SARIMAX",
                        "Prediction": prediction["Forecast"],
                        "Covered_80": prediction["Lower_80"] <= actual <= prediction["Upper_80"],
                        "Covered_95": prediction["Lower_95"] <= actual <= prediction["Upper_95"],
                        "Converged": model_spec.converged,
                    })
                    rows.append({
                        **test_details,
                        "Model": "Last value",
                        "Prediction": training_history.iloc[-1],
                        "Covered_80": np.nan,
                        "Covered_95": np.nan,
                        "Converged": pd.NA,
                    })

    return pd.DataFrame(rows, columns=[
        "Segment", "Metric", "Horizon", "Origin", "Month", "Actual", "Data_Type",
        "Model", "Prediction", "Covered_80", "Covered_95", "Converged",
    ])


def summarize_backtest(detail):
    """Calculate forecast errors for each segment, model and number of months ahead."""
    group_columns = ["Metric", "Segment", "Horizon", "Model"]
    rows = []

    for group_values, group in detail.groupby(group_columns):
        errors = group["Prediction"] - group["Actual"]
        actual_total = group["Actual"].abs().sum()

        # WAPE measures total absolute error relative to the actual volume.
        wape = np.nan
        if actual_total:
            wape = errors.abs().sum() / actual_total

        rows.append({
            **dict(zip(group_columns, group_values)),
            "N": len(errors),
            "MAE": errors.abs().mean(),
            "RMSE": np.sqrt(errors.pow(2).mean()),
            "WAPE": wape,
            "Bias": errors.mean(),
            "Coverage_80": group["Covered_80"].mean(),
            "Coverage_95": group["Covered_95"].mean(),
            "Nonconverged": int(group["Converged"].eq(False).sum()),
            "Data_Type": "Synthetic",
        })

    return pd.DataFrame(rows, columns=group_columns + [
        "N", "MAE", "RMSE", "WAPE", "Bias", "Coverage_80", "Coverage_95",
        "Nonconverged", "Data_Type",
    ])
