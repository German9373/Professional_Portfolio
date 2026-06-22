# Database Version Auto Upgrade Framework

This project consists of two complementary components that work together to automate database version management and schema upgrades across multiple environments.

The first component automatically extracts version and schema information from source-controlled application code and stores it in a Master Table. 
The second component uses that Master Table to automatically upgrade target databases to the latest approved schema version.


Workflow:

Source Code Repository
      ↓
Version Parser extracts version and schema metadata
      ↓
Master Version Table is automatically updated
      ↓
Upgrade Engine retrieves approved version information
      ↓
Target Databases are upgraded sequentially