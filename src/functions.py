# -*- coding: utf-8 -*-
"""
@author: Gerrit Nowald
"""

import hashlib
import re
from itertools import combinations
from pathlib import Path

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

import numpy as np
import pandas as pd
import yaml

from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.utils.validation import check_is_fitted


DASHBOARD_DATA_SCHEMA_VERSION = 2


def get_dashboard_input_fingerprint(config_path=None):
    """Return content hashes used to determine whether dashboard data is current."""
    config_path = Path(config_path) if config_path is not None else Path(__file__).with_name("config.ini")
    config_path = config_path.resolve()

    config_bytes = config_path.read_bytes()
    cfg = yaml.safe_load(config_bytes)
    transactions_path = config_path.parent / (cfg["CSV filenames"]["database"] + ".csv")

    def sha256_file(path):
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    return {
        "schema_version": DASHBOARD_DATA_SCHEMA_VERSION,
        "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
        "source_csv": transactions_path.name,
        "source_csv_sha256": sha256_file(transactions_path),
    }


def load_transactions(config_path=None):
    """Load configured transactions and retain the configured number of months."""
    config_path = Path(config_path) if config_path is not None else Path(__file__).with_name("config.ini")

    with config_path.open("r") as config_file:
        cfg = yaml.safe_load(config_file)
    clm = cfg["column names database"] | cfg["category names"] | cfg["names result table"]
    months_to_include = cfg.get("analysis months", 12)
    if (
        isinstance(months_to_include, bool)
        or not isinstance(months_to_include, int)
        or months_to_include <= 0
    ):
        raise ValueError("'analysis months' must be a positive integer in config.ini")

    transactions_path = config_path.parent / (cfg["CSV filenames"]["database"] + ".csv")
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
    transactions = transactions[transactions[clm["date"]] >= start_date]

    return cfg, clm, transactions


class CleanTexts(BaseEstimator, TransformerMixin):
    """replace umlauts, remove non-alphabetical characters,
       find word replacements based on similarity """
    def __init__(self, threshold = 85, max_edits = 1):  # no *args or **kwargs!
        self.threshold = threshold  # 0 - 100
        self.max_edits = max_edits  # int

    def Umlaut(self, str):
        """custom text preprocessor necessary for ß --> ss, ä --> ae"""
        str = str.lower()
        str = str.replace('ä','ae')
        str = str.replace('ö','oe')
        str = str.replace('ü','ue')
        str = str.replace('ß','ss')
        str = re.sub(r'[^a-z\s]+', ' ', str)
        return str

    def replace_words(self, text, mapping):
        tokens = text.split()
        new_tokens = [mapping.get(t, t) for t in tokens] # .get(t,t) returns mapping[t] if t is a key, else t
        return " ".join(new_tokens)

    def fit(self, X, y=None):  # y is required even though we don't use it
        vectorizer = CountVectorizer(
            preprocessor  = self.Umlaut,   # overwrites all build in preprocessing (strip_accents, lowercase)
            token_pattern = r"(?u)\b\w{4,}\b" )
        vectorizer.fit(X)
        vocabulary = vectorizer.get_feature_names_out()

        conversions = dict()
        for s1, s2 in combinations(vocabulary, 2):
            score = fuzz.ratio(s1, s2)
            distance = Levenshtein.distance(s1, s2)
            if distance <= self.max_edits and score >= self.threshold:
                if len(s2) > len(s1):
                    conversions[s1] = s2
                else:
                    conversions[s2] = s1

        # apply conversions iteratively to catch multi-step conversions
        for _ in range(2):
            for key, value in conversions.items():
                if value in conversions.keys():
                    conversions[key] = conversions[value]

        # replace words in vocabulary
        for i in range(len(vocabulary)):
            if vocabulary[i] in conversions:
                vocabulary[i] = conversions[vocabulary[i]]
        self.vocabulary_ = list(set(vocabulary))  # remove duplicates

        self.conversions_ = conversions
        self.n_features_in_ = X.shape[0]  # every estimator stores this in fit()
        return self  # always return self!

    def transform(self, X):
        check_is_fitted(self)  # looks for learned attributes (with trailing _)
        
        X = X.apply(self.Umlaut)
        X = X.apply(lambda x: self.replace_words(x, self.conversions_))
        return X
    

class CyclicalEncoder(BaseEstimator, TransformerMixin):
    """encode cyclical features using sine and cosine transformations"""
    def __init__(self, periods):
        self.periods = periods

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X_new = X.copy()
        for col, period in zip(X_new.columns, self.periods):
            angle = 2 * np.pi * X_new[col] / period
            X_new[col + "_sin"] = np.sin(angle)
            X_new[col + "_cos"] = np.cos(angle)
            X_new.drop(columns=[col], inplace=True)
        return X_new


class DayMonth(BaseEstimator, TransformerMixin):
    """extract day and month from date column"""
    def __init__(self, col, format):
        self.col = col
        self.format = format
        pass

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X = X.copy()
        X[self.col] = pd.to_datetime( X[self.col] , format = self.format )
        X['day']   = X[self.col].dt.day
        X['month'] = X[self.col].dt.month
        return X