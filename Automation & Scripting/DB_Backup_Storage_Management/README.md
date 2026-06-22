# DB Old Backup Cleanup

## Action
Developed an automated backup retention solution that identifies and removes expired database backups from shared storage based on configurable retention policies.

---

## Problem / Opportunity
There was a need to constantly obtain backups of the clients' databases for bug testing and QA purposes, but the storage drive would fill up within 2 weeks if the old backups were not deleted often enough.
The process of manually checking the storage folder and deleting old backups was time-consuming and a script that could be executed by other team members was needed so to not have only one person know how to do so. 

## Solution and Technologies Used
The solution automated backup retention management and was scheduled through SQL Server Agent to ensure storage cleanup occurred without manual intervention.

1. Check the storage folder where the backups are being stored and determine the age of each backup folder.
2. Determing if the age is over the specified threshold for deletion.
3. Delete the backup folder if it is over the specified threshold for deletion, move on to the next otherwise; ignore specified folders. 

***
- Python
- SQL Server Agent
---

## Business Impact

Storage no longer reached capacity due to accumulated backup files, meaning that the need for manual maintenance was practically deleted and saving individuals anywhere from 15-30 minutes depending on the number of backups one had to scan through.
Team members no longer needed to manually review and delete expired backups.
The cleanup process became standardized and executable by any team member, eliminating reliance on a single individual.