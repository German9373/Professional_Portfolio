# DB Administration
Database Versioning and Auto Updating was my biggest project and one where I had the most learning experience. 

However, I do have some smaller instances that am unable to really share due to proprietary information, but I can state the following: 
Using Query Store and its Top Resource Consuming Queries report, I was able to ID a query in the software that was creating a new version of itself for every new record added to the table. 
This query also was being generated with literal values instead of parameters, which was causing plan cache bloat, memory spikes, and creating bad plans and statistics. 

Once the query was parameterized, the query performed much better. 

Most of my knowledge/ training and exposure is Performance Tuning; love the knitty gritty internals of SQL Server. 
