# New DB From Backup Setup

## Action
Developed an automated database provisioning procedure that restores a baseline backup, applies all required schema upgrades, and performs the configuration steps necessary to deliver a fully initialized environment.

---

## Problem / Opportunity
Provisioning new testing databases required restoring a baseline backup, executing multiple configuration steps, validating the setup, and ensuring the latest schema version was applied.
The process was repetitive, time-consuming, and vulnerable to missed steps or configuration inconsistencies.

## Solution and Technologies Used
The script creates a stored procedure that does the following:

1. Restore a baseline database backup
2. Reset the DB logins
3. Reset the application/ software user to a master password
4. Configured mock site settings
5. Apply all required schema upgrades to reach the latest approved version
6. Enable Change Tracking on all eligivle tables 

***
- SQL Server
- Stored Procedures
- TSQL
---

## Business Impact

The time required to set up a new blank databse dropped significantly, which allowed for more time to be spent on testing and less time on setup.
The average time spent on setup was ~45-75 minutes; whereas with this automated script, it was reduced to less than 5 minutes.
The procedure also standardized the provisioning process by ensuring all required configuration steps were executed consistently, eliminating the need for manual setup checklists.