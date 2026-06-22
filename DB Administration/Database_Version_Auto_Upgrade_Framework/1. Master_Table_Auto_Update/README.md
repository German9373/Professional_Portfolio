# Master Table Auto Update Framework

## Action
Built an automated framework that extracts database version and schema update information from source-controlled code and keeps a central version master table up to date.

---

## Problem / Opportunity
The master table needed to be updated manually by DevOps whenever there was a new version of the database schema; this process was error-prone and time-consuming.
Primarly, the reason this table needed to updated was that so that the clients' databases could resume data syncing on the hosted databases.
If the client's database version was higher than the master table (due to the software triggering the version upgrade locally), then the data would stop syncing and the client would have to contact support to resolve the issue.

This created the following concerns:
- Version lag from the master table POV
- Broken deployments
- Data sync issues
- Operational overhead
---

## Solution and Technologies Used
The framework uses a version-aware upgrade engine that:

1. Reads the .vb file to determine the current schema version.
2. Compares to the master table version to determine if an update is needed.
3. For each schema version that needs to be added, it fetches the corresponding DDL information from the .vb file and updates the master table accordingly.
4. Logs the actions taken for auditing and troubleshooting purposes.

***
- SQL Server
- Python
- SQL Server Agent
- Version tracking tables
- API calls
---

## Business Impact

DevOps no longer needs to manually update the master table, which significantly reduced operational overhead and the risk of human error. 
For one particularly large schema release, manually updating the master version table required approximately 2.5 hours of effort. 
	The automation completed the same work in approximately 15 seconds while maintaining consistency and reducing the risk of human error.
The master table is now always up-to-date with the latest schema versions,
ensuring that client databases can sync data without interruption. This has improved deployment reliability and customer satisfaction.