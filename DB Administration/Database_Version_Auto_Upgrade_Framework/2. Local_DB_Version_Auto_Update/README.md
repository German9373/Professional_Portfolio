# Local DB Version Auto Update Framework

## Action
Built an automated database upgrade engine capable of bringing any target database to the latest approved schema version through sequential version application.

---

## Problem / Opportunity
For the Quality Assurance Team, there was a need to keep all members' databases up-to-date with the latest schema version to ensure that testing was performed against the most current schema.
The updates were not structured and caused major schema differences which would require manual updates to the databases. 

This created the following concerns:
- While testing, if a tester's database schema was behind the most current, then they could get completely difference results versus what a client who is using the latest version might get, which could lead to inaccurate testing and missed bugs.
- Missing schema would create SQL errors when queries would attempt to be made against missing tables/columns, which would require manual updates to the database to resolve.
- Overhead in attempting to identify the missing schema and then manually applying the updates to the database, which were time-consuming and error-prone.

---

## Solution and Technologies Used
The framework uses a version-aware upgrade engine that:

1. Reads the current schema version of a target database
2. Retrieves the latest approved version from a control database's table that is located in a different SQL Server instance via Linked Server
3. Determines all missing intermediate versions
4. Applies upgrades sequentially (and enables tables to be part of data syncing if new ones are being added)
5. Logs success/failure for auditing and safety


***
- SQL Server
- T-SQL (dynamic SQL, stored procedures)
- SQL Server Agent
- Version tracking tables

---


## Business Impact

QA's database quality and consistency improved significantly, as all testers' databases were now automatically updated to the latest schema version.
The framework eliminated schema drift between test environments by ensuring all databases converged on the same approved schema version.
This method also allowed the ability to test data syncing as a unintended by-product since QA's databases were now constantly matching the master table; accurate schema and version was a requirement.
The overhead was practically eliminated, as the process was automated and required minimal manual intervention. This improved overall efficiency and reduced the risk of human error in maintaining database schema consistency across multiple tenants.