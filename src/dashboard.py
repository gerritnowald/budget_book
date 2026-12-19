"""Streamlit overview for household finance datasets prepared in memory."""

import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
import yaml

HOUSEHOLD_DIR = Path(__file__).resolve().parent
CONFIG_PATH = HOUSEHOLD_DIR / "config.ini"
MONTH_COLUMN = re.compile(r"\d{4}-\d{2}\Z")

def load_config():
    with CONFIG_PATH.open("r") as config_file:
        return yaml.safe_load(config_file)


@st.cache_data
def prepare_dashboard_datasets(transactions_fingerprint, config_fingerprint):
    del transactions_fingerprint, config_fingerprint
    cfg = load_config()
    clm = cfg["column names database"] | cfg["category names"] | cfg["names result table"]
    months_to_include = cfg.get("analysis months", 12)
    if (
        isinstance(months_to_include, bool)
        or not isinstance(months_to_include, int)
        or months_to_include <= 0
    ):
        raise ValueError("'analysis months' must be a positive integer in config.ini")

    transactions_path = HOUSEHOLD_DIR / (cfg["CSV filenames"]["database"] + ".csv")
    transactions = pd.read_csv(
        transactions_path,
        encoding="ISO-8859-1",
        parse_dates=[clm["date"]],
        date_format=cfg["date format"],
    )
    if transactions.empty or transactions[clm["date"]].notna().sum() == 0:
        raise ValueError(f"No valid transactions found in {transactions_path}")

    latest_month = transactions[clm["date"]].max().to_period("M")
    start_date = (latest_month - (months_to_include - 1)).start_time
    transactions = transactions[transactions[clm["date"]] >= start_date].copy()

    sum_cat_month = (
        transactions
        .groupby([clm["category"], pd.Grouper(key=clm["date"], freq="ME")])[clm["amount"]]
        .sum()
        .unstack(level=0, fill_value=0)
        .T
    )
    sum_cat_month.columns = sum_cat_month.columns.strftime("%Y-%m")
    sum_cat_month[[clm["category"], clm["cat_fine"]]] = (
        sum_cat_month.index.to_series().str.split("/", expand=True).fillna("")
    )
    sum_cat_month = sum_cat_month.set_index([clm["category"], clm["cat_fine"]])

    sunburst = sum_cat_month.mean(axis=1)
    sunburst.name = clm["sum"]
    sunburst = sunburst[sunburst < 0].abs().reset_index()

    income_array = sum_cat_month.xs(clm["income"], level=0).sum()
    savings_array = sum_cat_month.xs(clm["savings"], level=0).sum()
    balance_array = sum_cat_month.sum()

    sum_cat_month.loc[(clm["income_rs"], ""), :] = income_array
    sum_cat_month.loc[(clm["savings_rs"], ""), :] = savings_array
    sum_cat_month.loc[(clm["expenses"], ""), :] = (
        balance_array - income_array - savings_array
    )
    sum_cat_month.loc[(clm["sum"], ""), :] = balance_array
    sum_cat_month[clm["sum"]] = sum_cat_month.sum(axis=1)
    sum_cat_month[clm["mean_month"]] = (
        sum_cat_month.iloc[:, :-1].sum(axis=1)
        / len([column for column in sum_cat_month.columns if MONTH_COLUMN.fullmatch(str(column))])
    ).round(2)

    month_columns = [
        column for column in sum_cat_month.columns
        if isinstance(column, str) and MONTH_COLUMN.fullmatch(column)
    ]
    if not month_columns or month_columns != sorted(month_columns):
        raise ValueError("Monthly columns are missing or out of order")

    category_data = sum_cat_month.reset_index().rename(
        columns={
            clm["category"]: "category",
            clm["cat_fine"]: "subcategory",
            clm["sum"]: "total",
            clm["mean_month"]: "monthly_average",
        }
    )
    category_data = category_data[
        ["category", "subcategory", *month_columns, "total", "monthly_average"]
    ]

    sunburst_data = sunburst.rename(
        columns={
            clm["category"]: "category",
            clm["cat_fine"]: "subcategory",
            clm["sum"]: "value",
        }
    )[["category", "subcategory", "value"]]

    source_category = transactions[clm["category"]].fillna("").astype(str)
    category_parts = source_category.str.partition("/")
    transaction_data = pd.DataFrame(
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

    return category_data, sunburst_data, transaction_data, month_columns, clm


TEXT = {
    "English": {
        "page_title": "Budget overview",
        "data_error": "Dashboard data could not be prepared",
        "unexpected_schema": "Dashboard data has an unexpected schema.",
        "missing_summary_row": "Expected one summary row for",
        "title": "Budget overview",
        "period": "Period",
        "to": "to",
        "per_month": "per month",
        "savings_rate": "Savings rate",
        "no_income": "No {income} in the selected period.",
        "expenses_by": "{expenses} by {category}",
        "average_per_month": "Average per month",
        "sunburst_alt": "Interactive sunburst chart with expenses by category and subcategory",
        "category_per_month": "{category} per month",
        "table_caption": "Select a category in the sunburst or click in the table.",
        "filter_caption": "Filter",
        "table_alt": "Table of category expenses per month, with totals and monthly averages",
        "clear_filter": "Clear filter",
        "negative_caption": "Only negative transactions outside the {savings} category in the selected period.",
        "month": "Month",
        "all_transactions": "All transactions in the selected period, in import order.",
        "sum_per_month": "{sum} per month",
        "expenses_per_category": "{expenses} per month by {category}",
        "category_subcategory_per_month": "{category} / {subcategory} per month",
        "category_by_subcategory": "{category} per month by subcategory",
        "no_monthly_expenses": "No monthly {expenses} are available for this selection.",
        "monthly_alt": "Monthly amounts by {chart_label}, with {income} positive and {expenses} negative",
        "transactions": "Transactions",
        "no_transactions": "No transactions were found for this selection.",
        "transaction_alt": "Transaction table with {date}, {text}, {amount} and {category}",
        "filter": "Filter",
    },
    "German": {
        "page_title": "Haushaltsbuch",
        "data_error": "Dashboard-Daten konnten nicht vorbereitet werden",
        "unexpected_schema": "Das Dashboard-Datum hat ein unerwartetes Schema.",
        "missing_summary_row": "Erwartet wird genau eine Zusammenfassungszeile für",
        "title": "Haushaltsbuch - Übersicht",
        "period": "Auswertung",
        "to": "bis",
        "per_month": "pro Monat",
        "savings_rate": "Sparquote",
        "no_income": "Keine {income} im gewählten Zeitraum.",
        "expenses_by": "{expenses} nach {category}",
        "average_per_month": "Durchschnitt pro Monat",
        "sunburst_alt": "Interaktives Sunburst-Diagramm mit Ausgaben nach Haupt- und Unterkategorie",
        "category_per_month": "{category} pro Monat",
        "table_caption": "Wähle eine Kategorie im Sunburst oder klicke in die Tabelle.",
        "filter_caption": "Filter",
        "table_alt": "Tabelle mit Kategorieausgaben je Monat sowie Summe und Monatsdurchschnitt",
        "clear_filter": "Filter aufheben",
        "negative_caption": "Nur negative Buchungen außerhalb der Kategorie {savings} im ausgewerteten Zeitraum.",
        "month": "Monat",
        "all_transactions": "Alle Buchungen im ausgewerteten Zeitraum, in ursprünglicher Importreihenfolge.",
        "sum_per_month": "{sum} pro Monat",
        "expenses_per_category": "{expenses} pro Monat nach {category}",
        "category_subcategory_per_month": "{category} / {subcategory} pro Monat",
        "category_by_subcategory": "{category} pro Monat nach Unterkategorie",
        "no_monthly_expenses": "Für diese Auswahl sind keine monatlichen {expenses} verfügbar.",
        "monthly_alt": "Monatliche Beträge nach {chart_label}, mit {income} positiv und {expenses} negativ",
        "transactions": "Einzelne Buchungen",
        "no_transactions": "Für diese Auswahl wurden keine Buchungen gefunden.",
        "transaction_alt": "Buchungstabelle mit {date}, {text}, {amount} und {category}",
        "filter": "Filter",
    },
}


config = load_config()
language = str(config.get("language", "English")).strip().capitalize()
if language not in TEXT:
    st.error("Config parameter 'language' must be 'German' or 'English'.")
    st.stop()
t = TEXT[language]
st.set_page_config(page_title=t["page_title"], layout="wide")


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
        st.error(f"{t['missing_summary_row']} '{label_name}'.")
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
    category_label=None,
    subcategory_label=None,
    amount_label=None,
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
        chart_label = category_label
    elif selected_subcategory is not None:
        chart_categories = chart_categories.loc[
            chart_categories["category"].eq(selected_category)
            & chart_categories["subcategory"].fillna("").eq(selected_subcategory)
        ].copy()
        chart_categories["chart_category"] = selected_subcategory
        group_column = "chart_category"
        chart_label = subcategory_label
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
        chart_label = subcategory_label

    if chart_categories.empty:
        return pd.DataFrame(columns=[t["month"], chart_label, amount_label])

    monthly_totals = (
        chart_categories.groupby(group_column, as_index=False)[month_columns]
        .sum()
        .melt(
            id_vars=group_column,
            value_vars=month_columns,
            var_name=t["month"],
            value_name="amount",
        )
        .rename(columns={group_column: chart_label})
    )
    monthly_totals[amount_label] = monthly_totals["amount"]
    if negative_only:
        monthly_totals = monthly_totals.loc[monthly_totals[amount_label] < 0]
    return monthly_totals[[t["month"], chart_label, amount_label]]


def monthly_sum_chart_data(summary, month_columns, sum_label, category_label, amount_label):
    return pd.DataFrame(
        {
            t["month"]: month_columns,
            category_label: sum_label,
            amount_label: summary[month_columns].to_numpy(),
        }
    )


try:
    transactions_path = HOUSEHOLD_DIR / (load_config()["CSV filenames"]["database"] + ".csv")
    transactions_fingerprint = (
        transactions_path.stat().st_mtime_ns,
        transactions_path.stat().st_size,
    )
    config_fingerprint = (
        CONFIG_PATH.stat().st_mtime_ns,
        CONFIG_PATH.stat().st_size,
    )
    (
        category_data,
        sunburst_data,
        transactions_data,
        month_columns,
        clm,
    ) = prepare_dashboard_datasets(transactions_fingerprint, config_fingerprint)
except (OSError, KeyError, ValueError, pd.errors.ParserError) as error:
    st.error(f"{t['data_error']}: {error}")
    st.stop()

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
if (
    not required_category_columns.issubset(category_data.columns)
    or not month_columns
    or not required_sunburst_columns.issubset(sunburst_data.columns)
    or not required_transaction_columns.issubset(transactions_data.columns)
):
    st.error(t["unexpected_schema"])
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
income = summary_row(category_data, names["income_rs"], config["category names"]["income"])
expenses = summary_row(category_data, names["expenses"], names["expenses"])
savings = summary_row(category_data, names["savings_rs"], config["category names"]["savings"])
total = summary_row(category_data, names["sum"], "sum")

st.title(t["title"])
st.caption(f"{t['period']}: {month_columns[0]} {t['to']} {month_columns[-1]}")

metric_columns = st.columns(4)
with metric_columns[0]:
    st.metric(f"{names['income_rs']} / {t['per_month']}", f"{income['monthly_average']:,.0f} €")
with metric_columns[1]:
    st.metric(f"{names['expenses']} / {t['per_month']}", f"{abs(expenses['monthly_average']):,.0f} €")
with metric_columns[2]:
    st.metric(f"{names['savings_rs']} / {t['per_month']}", f"{abs(savings['monthly_average']):,.0f} €")
with metric_columns[3]:
    income_total = float(income["total"])
    if income_total == 0:
        st.metric(t["savings_rate"], "N/A")
        st.caption(t["no_income"].format(income=config["category names"]["income"]))
    else:
        savings_rate = abs(float(savings["total"])) / income_total * 100
        st.metric(t["savings_rate"], f"{savings_rate:.0f} %")

sunburst_column, table_column = st.columns([1, 1.2], gap="medium")

with sunburst_column:
    st.subheader(t["expenses_by"].format(expenses=names["expenses"], category=clm["category"]))
    figure = px.sunburst(
        sunburst_data,
        path=["category", "subcategory"],
        values="value",
        labels={
            "category": clm["category"],
            "subcategory": names["cat_fine"],
            "value": t["average_per_month"],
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
        alt=t["sunburst_alt"],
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
    st.subheader(t["category_per_month"].format(category=clm["category"]))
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
        st.caption(f"{t['filter_caption']}: {selected_category}")
    else:
        st.caption(t["table_caption"])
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
        alt=t["table_alt"],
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
        if st.button(t["clear_filter"]):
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
        t["negative_caption"].format(savings=config["category names"]["savings"])
    )
    if active_filter["month"]:
        transaction_caption += f" {t['month']}: {active_filter['month']}."
elif active_filter["category"] is None:
    transaction_caption = t["all_transactions"]
else:
    filter_description = active_filter["category"]
    if active_filter["subcategory"]:
        filter_description += f" / {active_filter['subcategory']}"
    if active_filter["month"]:
        filter_description += f" · {active_filter['month']}"

    transaction_caption = f"{t['filter_caption']}: {filter_description}"

monthly_chart_column, transaction_column = st.columns([1, 1.2], gap="medium")
with monthly_chart_column:
    chart_mode = st.session_state["monthly_chart_mode"]
    if chart_mode == "sum":
        st.subheader(t["sum_per_month"].format(sum=names["sum"]))
        chart_label = clm["category"]
        chart_data = monthly_sum_chart_data(
            total,
            month_columns,
            names["sum"],
            clm["category"],
            clm["amount"],
        )
    else:
        chart_category = active_filter["category"] or selected_category
        chart_subcategory = active_filter["subcategory"]
        if chart_category is None:
            st.subheader(t["expenses_per_category"].format(expenses=names["expenses"], category=clm["category"]))
            chart_label = clm["category"]
        elif chart_subcategory is not None:
            st.subheader(t["category_subcategory_per_month"].format(category=chart_category, subcategory=chart_subcategory))
            chart_label = names["cat_fine"]
        else:
            st.subheader(t["category_by_subcategory"].format(category=chart_category))
            chart_label = names["cat_fine"]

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
            clm["category"],
            names["cat_fine"],
            clm["amount"],
        )
    if chart_data.empty:
        st.info(t["no_monthly_expenses"].format(expenses=names["expenses"].lower()))
    else:
        monthly_figure = px.bar(
            chart_data,
            x=t["month"],
            y=clm["amount"],
            color=chart_label,
            barmode="relative",
            labels={
                t["month"]: t["month"],
                clm["amount"]: f"{clm['amount']} (€)",
                chart_label: chart_label,
            },
            category_orders={t["month"]: month_columns},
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
            alt=t["monthly_alt"].format(
                chart_label=chart_label.lower(),
                income=config["category names"]["income"],
                expenses=names["expenses"].lower(),
            ),
        )

with transaction_column:
    st.subheader(t["transactions"])
    st.caption(transaction_caption)
    if filtered_transactions.empty:
        st.info(t["no_transactions"])
    else:
        transaction_display = filtered_transactions[
            ["date", "description", "amount", "category"]
        ].rename(
            columns={
                "date": clm["date"],
                "description": clm["text"],
                "amount": clm["amount"],
                "category": clm["category"],
            }
        )
        transaction_display[clm["date"]] = pd.to_datetime(transaction_display[clm["date"]])
        transaction_display[clm["category"]] = transaction_display[clm["category"]].fillna("")
        st.dataframe(
            transaction_display,
            hide_index=True,
            height="auto",
            width="stretch",
            column_config={
                clm["date"]: st.column_config.DateColumn(
                    width=85,
                    format="DD.MM.YYYY",
                ),
                clm["text"]: st.column_config.TextColumn(width=400),
                clm["amount"]: st.column_config.NumberColumn(
                    width=100,
                    format="%,.2f €",
                ),
                clm["category"]: st.column_config.TextColumn(width=110),
            },
            alt=(
                t["transaction_alt"].format(
                    date=clm["date"],
                    text=clm["text"],
                    amount=clm["amount"],
                    category=clm["category"],
                )
            ),
        )
