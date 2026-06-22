# Connection_Pool_Testing_Stress_Test

## Action
Created a configurable workload generator capable of simulating concurrent database connections.

---

## Problem / Opportunity
A key client experienced application instability when large numbers of database connections were opened simultaneously. Initial investigation suggested connection pooling behavior as a potential root cause.
When QA was tasked with validating a proposed fix, there was no existing method to reliably simulate the required volume of concurrent database connections.
To address this gap, I developed a lightweight stress-testing utility capable of generating controlled database workloads.

---

## Solution and Technologies Used

The powershell script performed the following:
1. Accepted user-defined connection counts and execution duration.
2. Opened multiple concurrent database connections.
3. Executed lightweight queries across each connection to generate realistic workload.
4. Provided real-time feedback regarding active connections and test status.

***
- PowerShell
- SQL Server
- Database Connection Pooling
- Concurrent Connection Simulation
- Performance Testing
---

## Business Impact

Enabled QA to reliably reproduce a production issue that previously could not be simulated in a test environment.
Provided a repeatable method for validating connection pooling fixes before deployment.
Increased confidence in performance-related code changes by allowing developers and testers to observe behavior under concurrent database workloads.
Served as a foundation for future stress-testing and performance-testing initiatives within the team.