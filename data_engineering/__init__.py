"""Data-engineering tools for the eye clinic database.

* synthetic.py  - fake but realistic data (patients, visits, invoices, payments)
* loadtest.py   - times the queries the program runs, finds slow ones
* warehouse.py  - incremental star-schema warehouse in the ``analytics`` schema
* quality.py    - data-quality checks with a readable report

Everything here is meant for a TEST or DEMO database. The generator refuses
to run on a database that contains real patients.
"""
