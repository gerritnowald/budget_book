"""Streamlit overview for the precomputed household finance datasets."""

import json
import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
import yaml

import functions


HOUSEHOLD_DIR = Path(__file__).resolve().parent
DATA_DIR = HOUSEHOLD_DIR / "data" / "dashboard"
CONFIG_PATH = HOUSEHOLD_DIR / "config.ini"
MANIFEST_PATH = DATA_DIR / "manifest.json"
MONTH_COLUMN = re.compile(r"\d{4}-\d{2}\Z")


st.set_page_config(page_title="Budget overview", layout="wide")


def load_config():
    with CONFIG_PATH.open("r") as config_file:
        return yaml.safe_load(config_file)


def check_freshness():
    if not MANIFEST_PATH.is_file():
        st.error(
            "Dashboard data has no freshness manifest. "
            "Run `python prepare_dashboard_data.py` from the src folder."
        )
        st.stop()

    try:
        with MANIFEST_PATH.open("r", encoding="utf-8") as file:
            manifest = json.load(file)
    except json.JSONDecodeError as error:
        st.error(f"Dashboard freshness manifest is invalid: {error}")
        st.stop()
    if not isinstance(manifest, dict) or not manifest.get("generated_at"):
        st.error("Dashboard freshness manifest is missing required metadata.")
        st.stop()

    current_fingerprint = functions.get_dashboard_input_fingerprint(CONFIG_PATH)
    if any(manifest.get(key) != value for key, value in current_fingerprint.items()):
        st.error(
            "Dashboard data is stale because config.ini or the source transaction CSV changed. "
            "Run `python prepare_dashboard_data.py` from the src folder."
        )
        st.stop()


def load_dataset(name):
    path = DATA_DIR / f"{name}.parquet"
    if not path.is_file():
        st.error(
            f"Missing precomputed data: {path.name}. "
            "Run `python prepare_dashboard_data.py` from the src folder first."
        )
        st.stop()
    return pd.read_parquet(path)


def filter_dashboard_transactions(
    transactions,
    category=None,
    subcategory=None,
    month=None,
    negative_only=False,
    excluded_category=None,
):
    """Filter dashboard transactions by category hierarchy and optional month."""
    filtered = transactions
    if category is not None:
        filtered = filtered.loc[filtered["top_category"].eq(category)]
    if subcategory is not None:
        filtered = filtered.loc[filtered["subcategory"].eq(subcategory)]
    if month is not None:
        filtered = filtered.loc[filtered["date"].dt.strftime("%Y-%m").eq(month)]
    if negative_only:
        filtered = filtered.loc[filtered["amount"] < 0]
    if excluded_category is not None:
        filtered = filtered.loc[filtered["top_category"].ne(excluded_category)]
    return filtered


def sunburst_reset_to_root(previous_point, current_point, top_categories):
    if previous_point is None or current_point is None:
        return False

    previous_percent_entry = previous_point.get("percent_entry")
    return (
        current_point.get("current_path") == "/"
        and current_point.get("id") in top_categories
        and previous_point.get("id") == current_point.get("id")
        and previous_point.get("current_path") == "/"
        and isinstance(previous_percent_entry, (int, float))
        and previous_percent_entry < 1
        and current_point.get("percent_entry") == 1
    )


def summary_row(dataframe, label, label_name):
    matches = dataframe.loc[
        dataframe["category"].eq(label)
        & dataframe["subcategory"].fillna("").eq("")
    ]
    if len(matches) != 1:
        st.error(f"Expected one '{label_name}' summary row in sum_cat_month.parquet.")
        st.stop()
    return matches.iloc[0]


def top_category_from_selection(points, figure, top_categories):
    if not points:
        return None

    point = points[-1]
    point_id = point.get("id")
    if isinstance(point_id, str):
        category = point_id.split("/", 1)[0]
        if category in top_categories:
            return category

    for key in ("label", "parent"):
        category = point.get(key)
        if category in top_categories:
            return category

    point_number = point.get("point_number", point.get("pointNumber"))
    if isinstance(point_number, int) and 0 <= point_number < len(figure.data[0].ids):
        category = figure.data[0].ids[point_number].split("/", 1)[0]
        if category in top_categories:
            return category
    return None


def transaction_filter_from_sunburst(points, figure, top_categories):
    if not points:
        return None

    point = points[-1]
    point_id = point.get("id")
    if not isinstance(point_id, str):
        point_id = point.get("label")
    if not isinstance(point_id, str):
        point_number = point.get("point_number", point.get("pointNumber"))
        if isinstance(point_number, int) and 0 <= point_number < len(figure.data[0].ids):
            point_id = figure.data[0].ids[point_number]
    if not isinstance(point_id, str):
        return None

    category, separator, subcategory = point_id.partition("/")
    if category not in top_categories:
        return None
    return {
        "category": category,
        "subcategory": subcategory if separator and subcategory else None,
        "month": None,
        "negative_only": False,
    }


def transaction_filter_from_table_row(
    row,
    category_column,
    subcategory_column,
    top_categories,
    month=None,
    selected_column=None,
    summary_categories=None,
    expenses_label=None,
    sum_label=None,
):
    category = row[category_column]
    if category == sum_label:
        return None
    if category == expenses_label:
        return {
            "category": None,
            "subcategory": None,
            "month": month,
            "negative_only": True,
        }
    if summary_categories and category in summary_categories:
        category = summary_categories[category]
    if category not in top_categories:
        return None

    subcategory = None
    if selected_column != category_column:
        subcategory = row[subcategory_column]
        if pd.isna(subcategory) or not subcategory:
            subcategory = None
    return {
        "category": category,
        "subcategory": subcategory,
        "month": month,
        "negative_only": False,
    }


def format_table_number(value):
    if pd.isna(value) or value == 0:
        return ""
    return f"{value:,.0f}"


def monthly_category_chart_data(
    category_data,
    month_columns,
    top_categories,
    selected_category=None,
    selected_subcategory=None,
    negative_only=False,
    excluded_category=None,
):
    chart_categories = category_data.loc[
        category_data["category"].isin(top_categories)
    ].copy()
    if excluded_category is not None:
        chart_categories = chart_categories.loc[
            chart_categories["category"].ne(excluded_category)
        ]

    if selected_category is None:
        group_column = "category"
        chart_label = "Category"
    elif selected_subcategory is not None:
        chart_categories = chart_categories.loc[
            chart_categories["category"].eq(selected_category)
            & chart_categories["subcategory"].fillna("").eq(selected_subcategory)
        ].copy()
        chart_categories["chart_category"] = selected_subcategory
        group_column = "chart_category"
        chart_label = "Subcategory"
    else:
        chart_categories = chart_categories.loc[
            chart_categories["category"].eq(selected_category)
        ].copy()
        chart_categories["chart_category"] = (
            chart_categories["subcategory"]
            .fillna("")
            .replace("", selected_category)
        )
        group_column = "chart_category"
        chart_label = "Subcategory"

    if chart_categories.empty:
        return pd.DataFrame(columns=["Month", chart_label, "Amount"])

    monthly_totals = (
        chart_categories.groupby(group_column, as_index=False)[month_columns]
        .sum()
        .melt(
            id_vars=group_column,
            value_vars=month_columns,
            var_name="Month",
            value_name="amount",
        )
        .rename(columns={group_column: chart_label})
    )
    monthly_totals["Amount"] = monthly_totals["amount"]
    if negative_only:
        monthly_totals = monthly_totals.loc[monthly_totals["Amount"] < 0]
    return monthly_totals[["Month", chart_label, "Amount"]]


def monthly_sum_chart_data(summary, month_columns, sum_label):
    return pd.DataFrame(
        {
            "Month": month_columns,
            "Category": sum_label,
            "Amount": summary[month_columns].to_numpy(),
        }
    )


config = load_config()
check_freshness()
category_data = load_dataset("sum_cat_month")
sunburst_data = load_dataset("sunburst")
transactions_data = load_dataset("transactions")

required_category_columns = {
    "category",
    "subcategory",
    "total",
    "monthly_average",
}
required_sunburst_columns = {"category", "subcategory", "value"}
required_transaction_columns = {
    "date",
    "description",
    "amount",
    "category",
    "top_category",
    "subcategory",
}
month_columns = [
    column for column in category_data.columns
    if isinstance(column, str) and MONTH_COLUMN.fullmatch(column)
]
if (
    not required_category_columns.issubset(category_data.columns)
    or not month_columns
    or not required_sunburst_columns.issubset(sunburst_data.columns)
    or not required_transaction_columns.issubset(transactions_data.columns)
):
    st.error("Dashboard data has an unexpected schema. Regenerate the Parquet files.")
    st.stop()

top_categories = set(transactions_data["top_category"].dropna())
st.session_state.setdefault("sunburst_chart_version", 0)
st.session_state.setdefault("category_table_version", 0)
st.session_state.setdefault("sunburst_selection_signature", ())
st.session_state.setdefault("category_table_selection_signature", ())
st.session_state.setdefault("sunburst_selected_category", None)
st.session_state.setdefault("sunburst_last_point", None)
st.session_state.setdefault("monthly_chart_mode", "categories")
st.session_state.setdefault(
    "transaction_filter",
    {
        "category": None,
        "subcategory": None,
        "month": None,
        "negative_only": False,
    },
)

names = config["names result table"]
income = summary_row(category_data, names["income_rs"], "income")
expenses = summary_row(category_data, names["expenses"], "expenses")
savings = summary_row(category_data, names["savings_rs"], "savings")
total = summary_row(category_data, names["sum"], "sum")

st.title("Budget overview")
st.caption(f"Period: {month_columns[0]} to {month_columns[-1]}")

metric_columns = st.columns(4)
with metric_columns[0]:
    st.metric("Income / month", f"{income['monthly_average']:,.0f} €")
with metric_columns[1]:
    st.metric("Expenses / month", f"{abs(expenses['monthly_average']):,.0f} €")
with metric_columns[2]:
    st.metric("Savings / month", f"{abs(savings['monthly_average']):,.0f} €")
with metric_columns[3]:
    income_total = float(income["total"])
    if income_total == 0:
        st.metric("Savings rate", "N/A")
        st.caption("No income in the selected period.")
    else:
        savings_rate = abs(float(savings["total"])) / income_total * 100
        st.metric("Savings rate", f"{savings_rate:.0f} %")

sunburst_column, table_column = st.columns([1, 1.2], gap="medium")

with sunburst_column:
    st.subheader("Expenses by category")
    figure = px.sunburst(
        sunburst_data,
        path=["category", "subcategory"],
        values="value",
        labels={
            "category": "Category",
            "subcategory": "Type",
            "value": "Average per month",
        },
    )
    figure.update_layout(height=570, margin=dict(t=10, r=10, b=10, l=10))
    chart_event = st.plotly_chart(
        figure,
        theme="streamlit",
        width="stretch",
        key=f"category_sunburst_{st.session_state['sunburst_chart_version']}",
        on_select="rerun",
        selection_mode="points",
        alt="Interactive sunburst chart with expenses by category and subcategory",
    )
    selected_points = chart_event.selection.points
    selection_signature = tuple(
        (
            point.get("id"),
            point.get("current_path"),
            point.get("point_number"),
            point.get("percent_entry"),
        )
        for point in selected_points
    )
    if selection_signature != st.session_state.get("sunburst_selection_signature"):
        previous_point = st.session_state["sunburst_last_point"]
        current_point = selected_points[-1] if selected_points else None
        reset_to_root = sunburst_reset_to_root(
            previous_point,
            current_point,
            top_categories,
        )
        if reset_to_root:
            st.session_state["sunburst_selected_category"] = None
            st.session_state["transaction_filter"] = {
                "category": None,
                "subcategory": None,
                "month": None,
                "negative_only": False,
            }
            st.session_state["monthly_chart_mode"] = "categories"
        else:
            st.session_state["sunburst_selected_category"] = top_category_from_selection(
                selected_points,
                figure,
                set(category_data["category"].dropna()),
            )
            st.session_state["transaction_filter"] = (
                transaction_filter_from_sunburst(
                    selected_points,
                    figure,
                    top_categories,
                )
                or {
                    "category": None,
                    "subcategory": None,
                    "month": None,
                    "negative_only": False,
                }
            )
            st.session_state["monthly_chart_mode"] = "categories"
        st.session_state["category_table_version"] += 1
        st.session_state["category_table_selection_signature"] = ()
        st.session_state["sunburst_selection_signature"] = selection_signature
        st.session_state["sunburst_last_point"] = current_point
    selected_category = st.session_state.get("sunburst_selected_category")

with table_column:
    st.subheader("Category per month")
    table_labels = {
        "category": config["column names database"]["category"],
        "subcategory": names["cat_fine"],
        "total": names["sum"],
        "monthly_average": names["mean_month"],
    }
    display_data = category_data.rename(columns=table_labels)
    if selected_category is not None:
        display_data = display_data.loc[
            display_data[table_labels["category"]].eq(selected_category)
        ]
        st.caption(f"Filter: {selected_category}")
    else:
        st.caption("Select a category in the sunburst or click in the table.")
    numeric_columns = display_data.select_dtypes(include="number").columns
    formatted_data = display_data.style.format(
        {column: format_table_number for column in numeric_columns},
        na_rep="",
    )
    category_table_event = st.dataframe(
        formatted_data,
        hide_index=True,
        height=570,
        width="stretch",
        key=f"category_month_table_{st.session_state['category_table_version']}",
        on_select="rerun",
        selection_mode="single-cell",
        alt="Table of category expenses per month, with totals and monthly averages",
    )
    selection = category_table_event.selection
    selected_rows = tuple(selection.rows)
    selected_cells = tuple(
        (cell[0], cell[1]) for cell in selection.cells
    )
    table_selection_signature = (selected_rows, selected_cells)
    if table_selection_signature != st.session_state["category_table_selection_signature"]:
        selected_row_index = None
        selected_column = None
        if selected_cells:
            selected_row_index, selected_column = selected_cells[-1]
        elif selected_rows:
            selected_row_index = selected_rows[-1]

        if selected_row_index is not None and 0 <= selected_row_index < len(display_data):
            selected_row = display_data.iloc[selected_row_index]
            selected_category_label = selected_row[table_labels["category"]]
            month = (
                selected_column
                if selected_column in month_columns
                else None
            )
            if selected_category_label == names["sum"]:
                st.session_state["monthly_chart_mode"] = "sum"
            else:
                st.session_state["monthly_chart_mode"] = (
                    "expenses"
                    if selected_category_label == names["expenses"]
                    else "categories"
                )
            table_filter = transaction_filter_from_table_row(
                selected_row,
                table_labels["category"],
                table_labels["subcategory"],
                top_categories,
                month,
                selected_column,
                {
                    names["income_rs"]: config["category names"]["income"],
                    names["savings_rs"]: config["category names"]["savings"],
                },
                names["expenses"],
                names["sum"],
            )
            if table_filter is not None:
                st.session_state["transaction_filter"] = table_filter
            elif selected_category_label == names["sum"]:
                st.session_state["transaction_filter"] = {
                    "category": None,
                    "subcategory": None,
                    "month": None,
                    "negative_only": False,
                }
        st.session_state["category_table_selection_signature"] = table_selection_signature

    active_filter = st.session_state["transaction_filter"]
    if (
        selected_category is not None
        or active_filter["category"] is not None
        or active_filter["subcategory"] is not None
        or active_filter["month"] is not None
        or active_filter.get("negative_only", False)
        or st.session_state["monthly_chart_mode"] != "categories"
    ):
        if st.button("Clear filter"):
            st.session_state["sunburst_chart_version"] += 1
            st.session_state["category_table_version"] += 1
            st.session_state["sunburst_selected_category"] = None
            st.session_state["sunburst_selection_signature"] = ()
            st.session_state["sunburst_last_point"] = None
            st.session_state["category_table_selection_signature"] = ()
            st.session_state["transaction_filter"] = {
                "category": None,
                "subcategory": None,
                "month": None,
                "negative_only": False,
            }
            st.session_state["monthly_chart_mode"] = "categories"
            st.rerun()

active_filter = st.session_state["transaction_filter"]
filtered_transactions = filter_dashboard_transactions(
    transactions_data,
    category=active_filter["category"],
    subcategory=active_filter["subcategory"],
    month=active_filter["month"],
    negative_only=active_filter.get("negative_only", False),
    excluded_category=(
        config["category names"]["savings"]
        if active_filter.get("negative_only", False)
        else None
    ),
)
if active_filter["category"] is None and active_filter.get("negative_only", False):
    transaction_caption = (
        "Only negative transactions outside the savings category "
        "in the selected period."
    )
    if active_filter["month"]:
        transaction_caption += f" Month: {active_filter['month']}."
elif active_filter["category"] is None:
    transaction_caption = (
        "All transactions in the selected period, in import order."
    )
else:
    filter_description = active_filter["category"]
    if active_filter["subcategory"]:
        filter_description += f" / {active_filter['subcategory']}"
    if active_filter["month"]:
        filter_description += f" · {active_filter['month']}"

    transaction_caption = f"Filter: {filter_description}"

monthly_chart_column, transaction_column = st.columns([1, 1.2], gap="medium")
with monthly_chart_column:
    chart_mode = st.session_state["monthly_chart_mode"]
    if chart_mode == "sum":
        st.subheader(f"{names['sum']} per month")
        chart_label = "Category"
        chart_data = monthly_sum_chart_data(total, month_columns, names["sum"])
    else:
        chart_category = active_filter["category"] or selected_category
        chart_subcategory = active_filter["subcategory"]
        if chart_category is None:
            st.subheader("Expenses per month by category")
            chart_label = "Category"
        elif chart_subcategory is not None:
            st.subheader(f"{chart_category} / {chart_subcategory} per month")
            chart_label = "Subcategory"
        else:
            st.subheader(f"{chart_category} per month by subcategory")
            chart_label = "Subcategory"

        chart_data = monthly_category_chart_data(
            category_data,
            month_columns,
            top_categories,
            chart_category,
            chart_subcategory,
            chart_mode == "expenses",
            (
                config["category names"]["savings"]
                if chart_mode == "expenses"
                else None
            ),
        )
    if chart_data.empty:
        st.info("No monthly expenses are available for this selection.")
    else:
        monthly_figure = px.bar(
            chart_data,
            x="Month",
            y="Amount",
            color=chart_label,
            barmode="relative",
            labels={
                "Month": "Month",
                "Amount": "Amount (€)",
                chart_label: chart_label,
            },
            category_orders={"Month": month_columns},
        )
        monthly_figure.update_layout(
            height=420,
            margin=dict(t=10, r=10, b=10, l=10),
            legend_title_text=chart_label,
        )
        monthly_figure.update_yaxes(zeroline=True)
        st.plotly_chart(
            monthly_figure,
            theme="streamlit",
            width="stretch",
            alt=(
                f"Monthly amounts by {chart_label.lower()}, "
                "with income positive and expenses negative"
            ),
        )

with transaction_column:
    st.subheader("Transactions")
    st.caption(transaction_caption)
    if filtered_transactions.empty:
        st.info("No transactions were found for this selection.")
    else:
        transaction_display = filtered_transactions[
            ["date", "description", "amount", "category"]
        ].rename(
            columns={
                "date": "Date",
                "description": "Description",
                "amount": "Amount",
                "category": "Category",
            }
        )
        transaction_display["Date"] = pd.to_datetime(transaction_display["Date"])
        transaction_display["Category"] = transaction_display["Category"].fillna("")
        st.dataframe(
            transaction_display,
            hide_index=True,
            height="auto",
            width="stretch",
            column_config={
                "Date": st.column_config.DateColumn(
                    width=85,
                    format="DD.MM.YYYY",
                ),
                "Description": st.column_config.TextColumn(width=400),
                "Amount": st.column_config.NumberColumn(
                    width=100,
                    format="%,.2f €",
                ),
                "Category": st.column_config.TextColumn(width=110),
            },
            alt="Transaction table with date, description, amount and category",
        )
