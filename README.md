# introduction

Banking transactions are stored into a csv database, categorized and analyzed using an interactive dashboard.  
The dashboard provides KPI cards, an interactive sunburst chart, a category-by-month table, a monthly bar chart and filtered transaction details.

![](https://raw.githubusercontent.com/gerritnowald/budget_book/main/dashboard_screenshot.png)

Two independent scripts are used to manage the banking transactions:
- `transaction_importer` imports new transactions into the database (*comdirect bank*, *Norisbank* or from csv file).  
They are categorized based on their description text using Machine Learning.
- `transaction_editor` is a console user interface to modify transactions, most importantly to correct wrong categories.  

The interactive dashboard is displayed in the browser using:
```
python -m streamlit run src/dashboard.py
```
On Windows, `show_dashboard.bat` starts the Streamlit dashboard.

# disclaimer

This is not a professional and easy to use budget planer and requires some programming knowledge and adaptation to cater to your individual needs.

# contents

- [initial setup](#initial-setup)
  * [transactions database](#transactions-database)
  * [account balance](#account-balance)
  * [categorization](#categorization)
  * [comdirect API](#comdirect-api)
- [how to use](#how-to-use)
  * [managing banking transactions](#managing-banking-transactions)
    + [import & categorization](#import---categorization)
    + [console user interface](#console-user-interface)
    + [generate dashboard data](#generate-dashboard-data)
  * [backup](#backup)
- [dependencies](#dependencies)
- [contributions](#contributions)
- [history](#history)
- [acknowledgements](#acknowledgements)

<small><i><a href='http://ecotrust-canada.github.io/markdown-toc/'>Table of contents generated with markdown-toc</a></i></small>

# initial setup

General settings such as file names & column names have to be set in `config.ini`.

## transactions database

Initially, transactions (e.g. from the last year) are exported from online banking as a csv file.  
These form the database, stored locally on your hard drive.  
The minimal required columns are
- date
- amount
- description

As an example for transactions, see
https://github.com/gerritnowald/budget_book/blob/main/src/data/transactions.csv
(only placeholder for description text)

## account balance

The account balance over time has to calculated **once** using
```
python calculate_balance FINAL_BALANCE
```
For Windows, the batch script `start_calculate_balance.bat` can be used (the final balance has to be set in the file).

## categorization

The transactions have to be categorized for detailed analysis.  
Two layers of categories can be used, separated with / (e.g. *living expenses/groceries*).  
This has to be done manually in the beginning, e.g. using a spreadsheet software.  
Later, Machine Learning is used to automatically categorize new transactions.

Use `src/categorization/categorizer_training.ipynb` to train a machine learning model on your transactions with your categories, see also this blog post:
https://gerritnowald.wordpress.com/2025/12/16/revisiting-categorization-of-banking-transactions/  
A list of all currently used categories is stored in `src/categorization/categories.csv`.
My current model `src/categorization/categorizer.joblib` is also provided, but it will use my categories.

## comdirect API

For the API import for the German *comdirect bank*, the user has to [register](https://www.comdirect.de/cms/kontakt-zugaenge-api.html) and insert the credentials into `config_comdirectAPI.json`.

[back to contents](#contents)


# how to use

## managing banking transactions

New transactions are merged to the database & categorized using two standalone scripts.  
They can be used independently or in sequence (e.g. by calling `start_transaction_importer.bat`).

### import & categorization

New transactions are appended to the database using
```
python transaction_importer
```
which is using the *comdirect bank* API.  
New transactions are downloaded based on the last date in the database. Some overlap is considered and removed using a merge to make the import more robust.  
Also the balance over time is updated.  
**This import functionality is no longer actively maintained.**

For the German *Norisbank*, bank transactions can be downloaded on a monthly basis as pdf bank report.  
The report can be parsed using
```
python transaction_importer_Norisbank -p [PDF ...]
```
for a specific pdf report. Omitting the arguments parses all pdf reports in the current folder.

The transactions are categorized based on their description text using Machine Learning, see also this blog post:  
https://gerritnowald.wordpress.com/2023/04/05/categorize-banking-transactions-with-machine-learning/  

Alternatively, they can also be read from an exported csv file.  
A code example is provided in `test_import_transactions.ipynb`, which can be adapted in the interactive Jupyter environment.  
The final code can then be inserted into the function `def transactions_CSV()` in `transaction_importer.py`.

### console user interface

Since the accuracy of the categoriziation is not perfect, wrong categories should be corrected.  
For this, a console user interface is available, which can be run with
```
python transaction_editor
```
see also this blog post:  
https://gerritnowald.wordpress.com/2024/02/26/creating-a-command-line-interface-with-python/

It can also be used to split transactions, e.g. for cash withdrawal at the supermarket.

The console user interface is automatically run after `transaction_importer`.  
The pre-selected line highlights the last previously appended transaction.

### generate dashboard data

The dashboard reads precomputed Parquet files in `src/data/dashboard`, which are generated using 
```
python prepare_dashboard_data.py
```
Saving transactions in `transaction_editor.py` also regenerates the dashboard data.

## backup

Git can be used as backup.  
If an online repo is used, it is **strongly** recommended to make it private and to exclude `config_comdirectAPI.json`.

[back to contents](#contents)


# dependencies

- Pandas
- Streamlit (for the dashboard)
- plotly (for sunburst diagram)
- sklearn (for ML categorization)
- curses (for console user interface)
- pypdf (for PDF bank statements)
- PyArrow (for precomputed dashboard data)
- rapidfuzz (for text normalization)

On Windows, use `install_dependencies.bat` to install the required packages.

# contributions

Contributions are welcome, especially regarding import functionalities for additional banks.

# history

I started this personal project as the German *comdirect bank* abolished their online budget planer *Finanzmanager*. It aims to reproduce this functionality while being as simple and understandable as possible. In principle this project is applicable to every bank, which allows to export transactions as csv files. I decided to publish this project, since I thought that it might be useful to others.

# acknowledgements

thanks to Philipp Panhey for the comdirect API access:  
https://github.com/phpanhey/comdirect_financialreport  

[back to contents](#contents)
