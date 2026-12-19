# -*- coding: utf-8 -*-
"""
@author: Gerrit Nowald
"""

import re
from itertools import combinations

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

import numpy as np
import pandas as pd

from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.utils.validation import check_is_fitted


class CleanTexts(BaseEstimator, TransformerMixin):
    """replace umlauts, remove non-alphabetical characters,
       find word replacements based on similarity """
    def __init__(self, threshold=85, max_edits=1):  # no *args or **kwargs!
        self.threshold = threshold
        self.max_edits = max_edits

    def Umlaut(self, text):
        """custom text preprocessor necessary for ß --> ss, ä --> ae"""
        text = text.lower()
        text = text.replace('ä', 'ae')
        text = text.replace('ö', 'oe')
        text = text.replace('ü', 'ue')
        text = text.replace('ß', 'ss')
        return re.sub(r'[^a-z\s]+', ' ', text)

    def replace_words(self, text, mapping):
        tokens = text.split()
        new_tokens = [mapping.get(token, token) for token in tokens]
        return " ".join(new_tokens)

    def fit(self, X, y=None):
        vectorizer = CountVectorizer(
            preprocessor=self.Umlaut,
            token_pattern=r"(?u)\b\w{4,}\b",
        )
        vectorizer.fit(X)
        vocabulary = vectorizer.get_feature_names_out()

        conversions = {}
        for s1, s2 in combinations(vocabulary, 2):
            score = fuzz.ratio(s1, s2)
            distance = Levenshtein.distance(s1, s2)
            if distance <= self.max_edits and score >= self.threshold:
                if len(s2) > len(s1):
                    conversions[s1] = s2
                else:
                    conversions[s2] = s1

        for _ in range(2):
            for key, value in conversions.items():
                if value in conversions:
                    conversions[key] = conversions[value]

        for i in range(len(vocabulary)):
            if vocabulary[i] in conversions:
                vocabulary[i] = conversions[vocabulary[i]]
        self.vocabulary_ = list(set(vocabulary))
        self.conversions_ = conversions
        self.n_features_in_ = X.shape[0]
        return self

    def transform(self, X):
        check_is_fitted(self)
        X = X.apply(self.Umlaut)
        X = X.apply(lambda text: self.replace_words(text, self.conversions_))
        return X


class CyclicalEncoder(BaseEstimator, TransformerMixin):
    """Encode cyclical features using sine and cosine transformations."""
    def __init__(self, periods):
        self.periods = periods

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X_new = X.copy()
        for column, period in zip(X_new.columns, self.periods):
            angle = 2 * np.pi * X_new[column] / period
            X_new[column + "_sin"] = np.sin(angle)
            X_new[column + "_cos"] = np.cos(angle)
            X_new.drop(columns=[column], inplace=True)
        return X_new


class DayMonth(BaseEstimator, TransformerMixin):
    """Extract day and month from date column."""
    def __init__(self, col, format):
        self.col = col
        self.format = format

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X = X.copy()
        X[self.col] = pd.to_datetime(X[self.col], format=self.format)
        X['day'] = X[self.col].dt.day
        X['month'] = X[self.col].dt.month
        return X
