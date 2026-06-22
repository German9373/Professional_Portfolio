# QA Multi-Tool Project

## Action
Designed and developed a desktop automation platform that consolidated multiple QA and database administration workflows into a single application.

---

## Problem / Opportunity
1. There was zip folder (containing builds that needed testing) corruptions when transferring over VPN. QA performed a lot of transfering and unzipping these folders, but constantly ran into the corrupted folder errors and were forced to try again.
	These transfers were time-consuming and unreliable. Even when testers attempted to transfer multiple builds simultaneously, corrupted archives often required the process to be repeated.
2. The need to streamline or make database schema change testing more efficient became apparent as sometimes these wouldn't get touched for days due to how time consuming they could potentialle be.
3. QA needed a more friendly approach to handling complicated system setups that used SQL scripts. Even if the scripts were provided with guidance, confusion was always present so a GUI might make it easier to perform these tasks.  

---

## Solution and Technologies Used

A desktop application was developed to streamline QA workflows by integrating build management, database validation, and external systems through API-driven automation.
![Main_Dashboard.PNG](https://github.com/German9373/Portfolio/blob/main/QA/QAMultiTool/Screenshots/Main_Dashboard.PNG)

To target problem 1:
1. Use input detection methods to determine if the user wanted a specific directory (folder) to be copied, else if the user had their API settings set, they could enter the target ticket number if they were performing a test tied to a ticket.
2. Copy the folder to the destination directory specified
3. When done copying, compare the origin and the copied folder's hashes to ensure copy integrity before testing begins; 
	if they differ, then the folder was corrupted and it would delete the copied folder and try again up to certain amount of times, which would report to the user if it exceeded
	the max amount of attempts. 
4. Move on to the next folder if needed (based on user input at the time of requesting the folder copy)

![Build_File_Transfer.PNG](https://github.com/German9373/Portfolio/blob/main/QA/QAMultiTool/Screenshots/Build_File_Transfer.png)

To target problem 2:
1. Using API calls integrated with issue-tracking and source-control API and SQL DB connections, the application would detect the current master database version and the next expected version
2. Pull the expected SQL (DDL commands to be executed with the version update) and pull the build that is to be used for testing the schema changes
3. Open the software automatically so as to trigger the database update
4. Perform a query to check if the expected schema is present in the database
5. If deemed to be safe and not cause any major issues, then user can allow the system to then update the master database by bumping the version up one
6. Finally, synchronize additional testing databases to the validated version.

![DB_Ticket_Testing.PNG](https://github.com/German9373/Portfolio/blob/main/QA/QAMultiTool/Screenshots/DB_Ticket_Testing.PNG)

To target problem 3:
1. A completely SQL driven read/write architecture was set up with a GUI
2. Users were able to see and edit the most relevant information. ID values could be read, but could not be written over.
3. A lot of setup and maintenance scripts were added to the application so users did not have to rely on using SQL scripts in SSMS with potential errors.

![Pharmacy_Site_Details.PNG](https://github.com/German9373/Portfolio/blob/main/QA/QAMultiTool/Screenshots/Pharmacy_Site_Details.PNG)

***
- C#
- WinForms
- SQL Server
- SQL Server Agent
- REST APIs
- Database Automation
- Release Management Automation
---


## Business Impact

1. Before this application, users were spending 30+ minutes reattempting at corrupted folders due to VPN connections. Now the average dropped to about 15 minutes per folder on a bad day (when the application really has to reattempt a lot)
	Additionally, users were able to use a more streamlined method of obtaining the desired ticket testing builds using API integration automation and the input detection methods allowed for less thinking/ error proning and more action to get work done.
	Users also did not have to report the issues to infrastructure anymore due to there being a feasible workaround.

2. This was a major improvement to the QA database schema testing workflow. Thanks to the API integrations, the responsible party could now have all the information they needed in one place instead of fetching for the data across multiple platforms.
	This, mixed with the ability to connect and perform the tests on the test database, detect if the schema changes were successful, and report to the user if expected scheme is present all within seconds really sped this section up.
	Where the most proficient users would take an average of 45-60 minutes per version test under perfect conditions, they would now be able to get this done in 20-30 minutes instead. 
	Lastly, updating the master database and the rest of the test databases all within the same screen with success/ failure messages made it possible for just about anyone to be able to pick up database change testing.

3. Giving a GUI to the team so that they could see better what the system tables looked like and how they all tied together improved internal systems understanding.
    This is also reduced the time required for new setups in this internal system due to confusion and misunderstanding of the system tables.
	The average time spent on training and explaining dropped by about 1.5 hours on a day where explanations/ guidance was heavily needed to perform these tasks.
	The average time spent on the DB maintenance aspect dropped by about 1 hour.
	The average time for a complete setup was reduced from about 3 hours to 30 minutes. 
