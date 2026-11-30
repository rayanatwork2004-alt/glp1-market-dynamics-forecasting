"""Explore how chosen assumptions change a synthetic forecast."""

import pandas as pd

from glp1_market.metrics import calculate_monthly_market_share


def build_scenario(forecasts, pharma, lag_months, volume=0, shift=0, price=0, response=0):
    """Apply assumed changes to prescriptions, manufacturer share, price and nutrition.

    Inputs use decimals. For example, volume=0.10 means 10% more prescriptions,
    while shift=0.04 moves four percentage points of share toward Lilly.
    """
    manufacturer_by_brand = (
        pharma.drop_duplicates("Brand_Name")
        .set_index("Brand_Name")["Manufacturer"]
    )
    base_prescriptions = (
        forecasts.query("Metric == 'TRx'")
        .pivot(index="Month", columns="Segment", values="Forecast")
        .sort_index()
    )
    base_revenue = (
        forecasts.query("Metric == 'Gross_Revenue_USD'")
        .pivot(index="Month", columns="Segment", values="Forecast")
        .reindex_like(base_prescriptions)
    )

    base_total = base_prescriptions.sum(axis=1)
    base_shares = base_prescriptions.div(
        base_total.where(base_total > 0), axis=0
    ).fillna(0)
    lilly_brands = base_shares.columns.map(manufacturer_by_brand) == "Eli Lilly"
    base_lilly_share = base_shares.loc[:, lilly_brands].sum(axis=1)

    # Transfer share only when both manufacturers already have prescriptions.
    both_manufacturers_active = base_lilly_share.between(0, 1, inclusive="neither")
    new_lilly_share = (base_lilly_share + shift).clip(0, 1)
    new_lilly_share = new_lilly_share.where(
        both_manufacturers_active, base_lilly_share
    )

    # Keep the relative brand shares within each manufacturer's group.
    lilly_multiplier = new_lilly_share.div(
        base_lilly_share.where(base_lilly_share > 0)
    ).fillna(0)
    other_multiplier = (1 - new_lilly_share).div(
        (1 - base_lilly_share).where(base_lilly_share < 1)
    ).fillna(0)

    new_shares = base_shares.copy()
    new_shares.loc[:, lilly_brands] = base_shares.loc[:, lilly_brands].mul(
        lilly_multiplier, axis=0
    )
    new_shares.loc[:, ~lilly_brands] = base_shares.loc[:, ~lilly_brands].mul(
        other_multiplier, axis=0
    )
    new_prescriptions = new_shares.mul(base_total * (1 + volume), axis=0)

    brand_rows = (
        new_prescriptions.rename_axis(columns="Brand_Name")
        .stack()
        .rename("TRx")
        .reset_index()
    )
    share_table = calculate_monthly_market_share(brand_rows)
    share_table["Manufacturer"] = share_table["Brand_Name"].map(
        manufacturer_by_brand
    )

    # HHI adds up squared manufacturer shares on a 0 to 10,000 scale.
    manufacturer_shares = share_table.groupby(
        ["Month", "Manufacturer"]
    )["TRx_Market_Share"].sum()
    manufacturer_hhi = manufacturer_shares.pow(2).groupby("Month").sum() * 10_000

    base_nutrition = (
        forecasts.query("Metric == 'Total_Sales_USD'")
        .groupby("Month")["Forecast"]
        .sum()
    )
    # The nutrition response is assumed. Add only the scenario's extra effect
    # after the chosen delay, since the base already includes a relationship.
    delayed_volume_change = pd.Series(volume, index=base_total.index).shift(
        lag_months, fill_value=0
    )
    revenue_per_prescription = base_revenue.div(
        base_prescriptions.where(base_prescriptions > 0)
    ).fillna(0)
    new_revenue = (new_prescriptions * revenue_per_prescription).sum(axis=1)
    new_revenue = new_revenue * (1 + price)
    new_nutrition = base_nutrition * (1 + delayed_volume_change * response)

    result = pd.DataFrame({
        "Base_TRx": base_total,
        "TRx": new_prescriptions.sum(axis=1),
        "Lilly_Share": new_lilly_share,
        "Manufacturer_HHI": manufacturer_hhi,
        "Base_Gross_USD": base_revenue.sum(axis=1),
        "Gross_USD": new_revenue,
        "Base_Nutrition_USD": base_nutrition,
        "Nutrition_USD": new_nutrition,
        "Data_Type": "Synthetic scenario",
    }).reset_index()
    return result, share_table
