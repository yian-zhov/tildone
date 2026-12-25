Include the last day in reports

Users expect `report(records, since, until)` to include records dated `until`, but it leaves them out. Fix
that, and add a test for it. What we bill must not change.
