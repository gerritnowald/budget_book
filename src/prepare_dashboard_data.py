"""Generate and validate the Parquet datasets consumed by the dashboard."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import functions


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = SCRIPT_DIR / "config.ini"
DEFAULT_OUTPUT_DIR = SCRIPT_DIR / "data" / "dashboard"
MANIFEST_NAME = "manifest.json"
MONTH_COLUMN = re.compile(r"\d{4}-\d{2}\Z")


def get_sum_cat_month(transactions, clm):
    """creates a table of spendings per month and category"""

    # group by month and category
    sum_cat_month = ( transactions
        .groupby([ clm['category'] ,
            pd.Grouper(key=clm['date'], freq='ME') ])[clm['amount']]
        .sum().unstack(level=0, fill_value=0).T )

    # prettier column titles
    sum_cat_month.columns = sum_cat_month.columns.strftime('%Y-%m')

    # split categories into a MultiIndex
    sum_cat_month[ [ clm['category'] , clm['cat_fine'] ] ] = sum_cat_month.index.to_series().str.split('/', expand=True).fillna('')
    sum_cat_month = sum_cat_month.set_index([ clm['category'] , clm['cat_fine'] ])

    df_sunburst = sum_cat_month.mean(axis=1)
    df_sunburst.name = clm['sum']
    df_sunburst = df_sunburst[ df_sunburst < 0].abs().reset_index()

    # additional rows
    income_array  = sum_cat_month.xs(clm['income' ], level=0).sum()
    savings_array = sum_cat_month.xs(clm['savings'], level=0).sum()
    balance_array = sum_cat_month.sum()

    sum_cat_month.loc[(clm['income_rs' ], ''), :] = income_array
    sum_cat_month.loc[(clm['savings_rs'], ''), :] = savings_array
    sum_cat_month.loc[(clm['expenses'  ], ''), :] = balance_array - income_array - savings_array
    sum_cat_month.loc[(clm['sum'       ], ''), :] = balance_array

    # additional columns
    sum_cat_month[clm['sum']] = sum_cat_month.sum(axis=1)   # sum per category
    sum_cat_month[clm['mean_month']] = (sum_cat_month.iloc[:,:-1].sum(axis=1)  /
            ( sum_cat_month.shape[1] - 1 )).round(2)  # mean/month (including current month)

    return sum_cat_month, df_sunburst


def build_datasets(config_path):
    _, clm, transactions = functions.load_transactions(config_path)
    sum_cat_month, sunburst = get_sum_cat_month(transactions, clm)

    month_columns = [
        column for column in sum_cat_month.columns
        if isinstance(column, str) and MONTH_COLUMN.fullmatch(column)
    ]
    if not month_columns or month_columns != sorted(month_columns):
        raise ValueError("Monthly columns in sum_cat_month are missing or out of order")

    category_table = sum_cat_month.reset_index().rename(
        columns={
            clm["category"]: "category",
            clm["cat_fine"]: "subcategory",
            clm["sum"]: "total",
            clm["mean_month"]: "monthly_average",
        }
    )
    expected_category_columns = [
        "category",
        "subcategory",
        *month_columns,
        "total",
        "monthly_average",
    ]
    if category_table.columns.tolist() != expected_category_columns:
        raise ValueError("Unexpected sum_cat_month table schema")

    sunburst_table = sunburst.rename(
        columns={
            clm["category"]: "category",
            clm["cat_fine"]: "subcategory",
            clm["sum"]: "value",
        }
    )[["category", "subcategory", "value"]]

    source_category = transactions[clm["category"]].fillna("").astype(str)
    category_parts = source_category.str.partition("/")
    transaction_details = pd.DataFrame(
        {
            "source_row": transactions.index.to_numpy(),
            "date": transactions[clm["date"]].to_numpy(),
            "description": transactions[clm["text"]].to_numpy(),
            "amount": transactions[clm["amount"]].to_numpy(),
            "category": source_category.to_numpy(),
            "top_category": category_parts[0].to_numpy(),
            "subcategory": category_parts[2].to_numpy(),
        }
    )

    datasets = {
        "sum_cat_month": category_table,
        "sunburst": sunburst_table,
        "transactions": transaction_details,
    }
    validate_datasets(datasets, month_columns)
    return datasets, month_columns


def validate_datasets(datasets, month_columns):
    expected_columns = {
        "sunburst": ["category", "subcategory", "value"],
        "transactions": [
            "source_row",
            "date",
            "description",
            "amount",
            "category",
            "top_category",
            "subcategory",
        ],
    }
    for name, columns in expected_columns.items():
        if datasets[name].columns.tolist() != columns:
            raise ValueError(f"Unexpected {name} schema")

    transaction_rows = datasets["transactions"]["source_row"]
    if not transaction_rows.is_monotonic_increasing or not transaction_rows.is_unique:
        raise ValueError("Transaction details no longer follow unique source CSV row order")

    if datasets["sum_cat_month"].columns.tolist() != [
        "category",
        "subcategory",
        *month_columns,
        "total",
        "monthly_average",
    ]:
        raise ValueError("Unexpected sum_cat_month schema")


def write_datasets(datasets, month_columns, output_dir, config_path, input_fingerprint):
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / MANIFEST_NAME
    if manifest_path.exists():
        manifest_path.unlink()

    for name, dataframe in datasets.items():
        path = output_dir / f"{name}.parquet"
        dataframe.to_parquet(path, index=False, engine="pyarrow")
        restored = pd.read_parquet(path, engine="pyarrow")
        if restored.columns.tolist() != dataframe.columns.tolist():
            raise RuntimeError(f"Parquet columns changed after writing {path}")
        if not restored.dtypes.equals(dataframe.dtypes):
            raise RuntimeError(f"Parquet dtypes changed after writing {path}")
        datasets[name] = restored

    validate_datasets(datasets, month_columns)

    current_fingerprint = functions.get_dashboard_input_fingerprint(config_path)
    if current_fingerprint != input_fingerprint:
        raise RuntimeError("Source CSV or config.ini changed during Parquet generation; run the command again")

    manifest = {
        **input_fingerprint,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    temporary_manifest = output_dir / f"{MANIFEST_NAME}.tmp"
    with temporary_manifest.open("w", encoding="utf-8") as file:
        json.dump(manifest, file, indent=2)
        file.write("\n")
    temporary_manifest.replace(manifest_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    input_fingerprint = functions.get_dashboard_input_fingerprint(args.config)
    datasets, month_columns = build_datasets(args.config)
    if functions.get_dashboard_input_fingerprint(args.config) != input_fingerprint:
        raise RuntimeError("Source CSV or config.ini changed during Parquet preparation; run the command again")
    write_datasets(datasets, month_columns, args.output_dir, args.config, input_fingerprint)

    print(f"Generated and validated {len(datasets)} Parquet datasets in {args.output_dir}")
    print(f"Freshness manifest: {args.output_dir / MANIFEST_NAME}")
    for name, dataframe in datasets.items():
        print(f"  {name}: {len(dataframe)} rows x {len(dataframe.columns)} columns")


if __name__ == "__main__":
    main()
