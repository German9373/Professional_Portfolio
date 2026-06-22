import requests
import re
import pyodbc
from datetime import datetime
import keyring

# API Raw File Request ===
api_url = "sample_API_file.vb/raw"
params = {
    "ref": "target_ref"
}

# Retrieve API token from Windows Credential Manager
api_key = keyring.get_password("APITokenforDDLAuto", "Login_User")
if not api_key:
    raise Exception("API token not found in Credential Manager")

# Use token in header for authentication
headers = {
    "Authorization": f"Bearer {api_key}"
}

# Send request
response = requests.get(api_url, headers=headers, params=params)

if response.status_code == 200:
    lines = response.text.splitlines()
else:
    raise Exception(f"Failed to retrieve file: {response.status_code} - {response.text}")

if response.status_code != 200:
    raise Exception(f" API failed: {response.status_code} - {response.text}")

lines = response.text.splitlines()

# Connect to SQL Server and Get MaxMajor/Minor ===
conn = pyodbc.connect(
    "Driver={ODBC Driver 17 for SQL Server};"
    f"Server=Server1;"
    f"Database=ControlDatabase;"
    "Trusted_Connection=yes;"
)

cursor = conn.cursor()

# Helper function to generate command descriptions
def generate_standard_description(command_text):
    command_text = command_text.strip().upper()

    # Example: ALTER TABLE [table] ADD [column]
    if command_text.startswith("ALTER TABLE"):
        match = re.search(r"ALTER TABLE\s+\[?(\w+)\]?\s+ADD\s+\[?(\w+)\]?", command_text, re.IGNORECASE)
        if match:
            table, column = match.groups()
            return f"New {column} column"

    # CREATE TABLE [table]
    elif command_text.startswith("CREATE TABLE"):
        match = re.search(r"CREATE TABLE\s+\[?(\w+)\]?", command_text, re.IGNORECASE)
        if match:
            table = match.group(1)
            return f"New {table} table"

    # DROP TABLE [table]
    elif command_text.startswith("DROP TABLE"):
        match = re.search(r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:\[?\w+\]?\.)?\[?(\w+)\]?", command_text, re.IGNORECASE)
        if match:
            table = match.group(1)
            return f"Dropped {table} table" + (" (if exists)" if "IF EXISTS" in command_text else "")

    # EXECUTE sp_rename N'dbo.Tmp_TABLE', N'TABLE', 'OBJECT'
    elif "SP_RENAME" in command_text:
        match = re.search(r"sp_rename\s+N?'[^']+\.(\w+)',\s*N?'(\w+)'", command_text, re.IGNORECASE)
        if match:
            old_name, new_name = match.groups()
            return f"Renamed table {old_name} → {new_name}"
        return "Renamed object"

    return "DDL command"

# Helper function for logging events to the AutoImportDBInfo.dbo.DDLCommandAutoImportLogs table
def log(message, logType, db_type, major_version=None, minor_version=None):
    columns = ["LogText", "LogTimeStamp", "LogType", "DBType"]
    values = [message, datetime.now(), logType, db_type]

    if major_version is not None:
        columns.append("MajorVersion")
        values.append(major_version)
    if minor_version is not None:
        columns.append("MinorVersion")
        values.append(minor_version)

    sql = f"""
        INSERT INTO AutoImportDBInfo.dbo.DDLCommandAutoImportLogs 
        ({", ".join(columns)})
        VALUES ({", ".join("?" for _ in columns)})
    """

    cursor.execute(sql, values)
    conn.commit()

cursor.execute("""
    SELECT MajorVersionColumn, MinorVersionVersionColumn
    FROM ControlDatabase.dbo.TableContainingVersionInfo
    WHERE DBType = 'Software1' 
""") # There were multiple DB types that served different software products so a where clause was necessary to get the correct version info for the software we are targeting with this importer
     # Different scripts were made for each DBType to have better damage control and more independency.
row = cursor.fetchone()
if not row:
    raise Exception(f"No record found in TableContainingVersionInfo for DBType = 'Software1'")

# --- Batch helpers ----------------------------------------------------------
BATCH_MARKERS = (
    "SET XACT_ABORT ON", "BEGIN TRY", "BEGIN TRAN", "DECLARE @", "CURSOR",
    "END TRY", "END CATCH", "THROW"
)

def is_batch_ddl(sql: str) -> bool:
    """Detect whether a command is a big transactional batch."""
    up = sql.upper()
    return any(marker in up for marker in BATCH_MARKERS)

def wrap_as_exec(sql: str) -> str:
    """
    Wrap a batch in its own dynamic scope to avoid DECLARE collisions.
    Assumes comments are already removed in source code.
    """
    escaped = sql.replace("\r\n", "\n").replace("\r", "\n").replace("'", "''").strip()
    return f"EXEC sp_executesql N'{escaped}';"

def summarize_batch_inner(sql: str) -> str:
    """Return a simple 'Batch DDL affecting N table(s)' summary."""
    body = sql.replace("\r\n", "\n")
    # Try multi-row VALUES(...)
    blocks = re.findall(
        r"INSERT\s+INTO\s+@TABLELIST\b.*?VALUES\s*\((.*?)\);",
        body, flags=re.IGNORECASE | re.DOTALL
    )
    n_tables = sum(len(re.findall(r"'(?:[^']|'')+'", blk)) for blk in blocks)

    # Fallback: multiple single-row INSERTs
    if n_tables == 0:
        singles = re.findall(
            r"INSERT\s+INTO\s+@TABLELIST\b.*?VALUES\s*\(\s*'(?:[^']|'')+'\s*\)\s*;",
            body, flags=re.IGNORECASE | re.DOTALL
        )
        n_tables = len(singles) or 1

    return f"Batch DDL affecting {n_tables} table(s)"
# ---------------------------------------------------------------------------

# Large blocks with multiple lines helper
def split_multi_command_block(command: str) -> list[str]:
    """Split long SQL command block into individual statements."""
    statements = []
    current_stmt = []

    for line in command.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        current_stmt.append(line)
        if stripped.endswith(";") or stripped.upper().startswith(("DROP ", "EXEC", "ALTER ", "CREATE ")):
            # Treat as likely end of a statement (or standalone statement)
            statements.append("\n".join(current_stmt).strip())
            current_stmt = []

    if current_stmt:
        statements.append("\n".join(current_stmt).strip())

    return statements

def has_pk_creation_command(table_name, commands):
    table_name = table_name.strip('[]').lower()
    pattern = re.compile(
        rf"ALTER\s+TABLE\s+(?:\[?dbo\]?\.)?\[?{re.escape(table_name)}\]?\s+ADD\s+CONSTRAINT\s+\[?\w+\]?\s+PRIMARY\s+KEY",
        re.IGNORECASE
    )
    return any(pattern.search(cmd) for cmd in commands)


db_major, db_minor = row
log(f"Version found in server DDL_Commands: {db_major}.{db_minor}", "Hourly/Manual Check", "Software1")


# Extract File_MajorVersion and File_MinorVersion ===
major = minor = None

for line in lines:
    if "Line containing file's Major Version" in line:
        match = re.search(r"=\s*(\d+)", line)
        if match:
            major = int(match.group(1))
    elif "Line containing file's Minor Version" in line:
        match = re.search(r"=\s*(\d+)", line)
        if match:
            minor = int(match.group(1))
    if major is not None and minor is not None:
        break

if major is None or minor is None:
    raise Exception("Could not extract File_MajorVersion or File_MinorVersion.")

log(f"Version extracted from .vb file: {major}.{minor}", "Hourly/Manual Check", "Software1")

# Compare Versions ===
from packaging.version import Version

file_version = Version(f"{major}.{minor}")
db_version = Version(f"{db_major}.{db_minor}")

already_handled_alters = set()

while db_version < file_version:
    already_handled_tables = set()
    seen_sql_commands = set()
    try:
        next_major = db_major
        next_minor = db_minor + 1
        target_version_str = f"{next_major}.{next_minor}"
        target_version_label = f'v{target_version_str}'

        log(f"Looking for Line_In_File_With_DB_Version_Info = \"Updating Database {target_version_label}\"", "Update", "Software1")

        # Locate Line_In_File_Containing_Version_Info and Extract SQL Commands ===
        sql_commands = []
        column_corrections = []
        sanitized_commands = []
        skip_lines = set()
        capture = False

        deferred_tracking_sql = []
        deferred_scope_sql = []

        # === Software1: Look for Line/ Message with version update ("X.Y Update") ===
        for i in range(len(lines)):
            line = lines[i]

            # === Special Case: Conditional ALTER after INFORMATION_SCHEMA.COLUMNS check ===
            if capture and "SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS" in line:
                info_match = re.search(r"TABLE_NAME\s*=\s*'(\w+)'", line, re.IGNORECASE)
                column_match = re.search(r"COLUMN_NAME\s*=\s*'(\w+)'", line, re.IGNORECASE)

                table_name = info_match.group(1) if info_match else "UNKNOWN_TABLE"
                column_name = column_match.group(1) if column_match else None

                for j in range(i + 1, min(i + 7, len(lines))):
                    alter_line = lines[j]
                    if "cmd.DDLText" in alter_line and "ALTER TABLE" in alter_line:
                        match = re.search(r'cmd\.DDLText\s*=\s*"([^"]+)"', alter_line)
                        if match:
                            alter_sql = match.group(1)
                            synthesized = (
                                f"IF NOT EXISTS(SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS "
                                f"WHERE TABLE_NAME = '{table_name}' AND COLUMN_NAME = '{column_name}') {alter_sql}")
                            if synthesized not in sql_commands:
                                sql_commands.append(synthesized)
                                column_corrections.append((table_name, [column_name]))
                                already_handled_alters.add(alter_sql.strip())
                                skip_lines.add(i+1)
                                log(f"Synthesized conditional ALTER for: {synthesized}", "Update", "Software1")
                        break
                continue
            
            # === Start capturing if this is the right version block ===
            if not capture and f'Line_In_File_Containing_Version_Info = "Updating Database {target_version_label}"' in line:
                capture = True
                continue

            if capture:
                # Stop capturing when a new version block is detected
                if 'Line_In_File_Containing_Version_Info = "Updating Database v' in line and target_version_label not in line:
                    break

                if i in skip_lines:
                    continue

                if line.strip().startswith('cmd.DDLText'):
                    command_lines = [line.strip()]
                    j = i + 1
                    while j < len(lines) and not lines[j].strip().startswith('cmd.DDLText') and not lines[j].strip().startswith('Line_In_File_Containing_Version_Info'):
                        command_lines.append(lines[j].strip())
                        j += 1
                    full_cmd = " ".join(command_lines)
                    match = re.search(r'cmd\.DDLText\s*=\s*"([^"]+)"', full_cmd, re.IGNORECASE)
                    if match:
                        sql = match.group(1).strip()
                        if sql in already_handled_alters:
                            continue

                        sql_upper = sql.upper()
                        if (
                            is_batch_ddl(sql)
                            or sql_upper.startswith(('CREATE', 'ALTER', 'DROP'))
                            or "DROP INDEX" in sql_upper
                            or "CREATE INDEX" in sql_upper
                            or ("IF NOT EXISTS" in sql_upper and "CREATE TABLE" in sql_upper)
                            or ("IF NOT EXISTS" in sql_upper and "ALTER TABLE" in sql_upper)
                            or ("IF NOT EXISTS" in sql_upper and re.search(r"\bCREATE\s+(?:UNIQUE\s+)?(?:NONCLUSTERED|CLUSTERED)?\s*INDEX\b", sql_upper))
                            or "SP_RENAME" in sql_upper
                            or "CREATE SEQUENCE" in sql_upper
                            #or "DROP SEQUENCE" in sql_upper <-- FUTURE PLACEHOLDER
                        ):
                            if sql not in seen_sql_commands:
                                sql_commands.append(sql)
                                seen_sql_commands.add(sql)

                        # Dynamic DDL strings inside the batch (used for description later)
                        has_dynamic_ddl_literals = bool(re.search(
                            r"SET\s+@(?:DropSQL|AlterSQL|CreateSQL)\s*=\s*'[^']+(?:ALTER\s+TABLE|CREATE\s+(?:UNIQUE\s+)?(?:NONCLUSTERED|CLUSTERED)?\s*INDEX|DROP\s+INDEX)[^']*'",
                            sql,
                            re.IGNORECASE
                        ))

                        if (
                            sql_upper.startswith(('CREATE', 'ALTER', 'DROP')) or
                            ("IF NOT EXISTS" in sql_upper and "ALTER TABLE" in sql_upper) or
                            is_batch_ddl(sql)
                        ):
                            if sql not in seen_sql_commands:
                                sql_commands.append(sql)
                                seen_sql_commands.add(sql)


        # Log Matching SQL Commands ===
        if sql_commands:
            log("Extracted DDL Commands:", "Update", "Software1")
            for idx, cmd in enumerate(sql_commands, 1):
                log(f"{cmd}", "DDL", "Software1")
        else:
            log("No matching DDL command(s) found for that version.", "Error", "Software1")



        if sql_commands:
            log(f"Extracted {len(sql_commands)} DDL command(s) for version {target_version_label}.", "Update", "Software1")

            # BEGIN: Generate DDLDescription and DDLText
            descriptions = []
            recreated_tables = [] 

            # Only for current version
            for table, columns in column_corrections:
                for column in columns:
                    descriptions.append(f"{column} column conditional on {table} table")

            # Add fallback or normal description logic if needed
            if not descriptions:
                descriptions = [generate_standard_description(cmd) for cmd in sanitized_commands]

            command_count = 0  # Count only inserted commands

            expanded_sql_commands = []
            renamed_tables_pending_check = []

            for cmd in sql_commands:
                for split_cmd in split_multi_command_block(cmd):
                    cmd_upper = split_cmd.upper()

                    # Detect sp_rename for change tracking prep
                    if "SP_RENAME" in cmd_upper:
                        m = re.search(
                            r"sp_rename\s+N?'dbo\.Tmp_(\w+)'\s*,\s*N?'(\w+)'",
                            split_cmd, re.IGNORECASE
                        )
                        if m:
                            tmp_name, new_name = m.groups()
                            renamed_tables_pending_check.append(new_name)      # keep original casing
                            recreated_tables.append(new_name)                  # mark as recreate
                            log(f"[DEBUG] Detected recreate via sp_rename Tmp_{tmp_name} -> {new_name}", "Update", "Software1")

                expanded_sql_commands.append(split_cmd)

            sql_commands = expanded_sql_commands  # Replace original set

            expanded_sql_commands = []
            for cmd in sanitized_commands:
                expanded_sql_commands.extend(split_multi_command_block(cmd))
            sanitized_commands = expanded_sql_commands

            for cmd in sql_commands:
                cmd_upper = cmd.upper()

                # === Treat multi-line VB transaction blocks as isolated dynamic batches ===
                batch_wrapped = False
                if is_batch_ddl(cmd):
                    descriptions.append(summarize_batch_inner(cmd))
                    sanitized_commands.append(wrap_as_exec(cmd))
                    command_count += 1
                    batch_wrapped = True  # Don't skip post-processing like sp_rename

                
                    # Handle synthesized IF NOT EXISTS + ALTER TABLE hotfixes
                if cmd_upper.startswith("IF NOT EXISTS") and re.search(r"\bALTER TABLE\b", cmd_upper):
                    table_match = re.search(r"object_id\('(\w+)'\)", cmd, re.IGNORECASE) or re.search(r"TABLE_NAME\s*=\s*'(\w+)'", cmd, re.IGNORECASE)
                    column_match = re.search(r"name\s*=\s*'(\w+)'", cmd, re.IGNORECASE) or re.search(r"COLUMN_NAME\s*=\s*'(\w+)'", cmd, re.IGNORECASE)
                    table_name = table_match.group(1) if table_match else "UNKNOWN_TABLE"
                    column_name = column_match.group(1) if column_match else "UNKNOWN_COLUMN"


                    descriptions.append(f"{column_name} column conditional on {table_name} table")
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1
                    continue  # Skip further classification


                if cmd_upper.startswith("CREATE TABLE"):
                    match = re.search(r"CREATE TABLE\s+(?:\[?\w+\]?\.)?\[?(\w+)\]?", cmd, re.IGNORECASE)
                    if match:
                        table_name = match.group(1)

                        if table_name in already_handled_tables:
                            log(f"Duplicate CREATE TABLE for '{table_name}' skipped.", "Update", "Software1")
                            continue

                        already_handled_tables.add(table_name.upper())

                        descriptions.append(f"New {table_name} table")
                        sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                        command_count += 1

                        if table_name.upper().startswith("TMP_"):
                            log(f"Skipping sync/track logic for temporary table '{table_name}'", "Update", "Software1")
                            continue

                        # Generate change tracking DDL ; tables need this enabled for data syncing
                        change_tracking_sql = (
                            f"IF NOT EXISTS(SELECT A.NAME FROM Sys.tables A "
                            f"JOIN sys.internal_tables B ON A.object_id = B.parent_object_id "
                            f"AND B.internal_type_desc = 'CHANGE_TRACKING' "
                            f"AND A.NAME = '{table_name}') "
                            f"ALTER TABLE [dbo].[{table_name}] ENABLE CHANGE_TRACKING;"
                        )
                        log(f"Change Tracking DDL Generated:", "Update", "Software1")
                        log(f"{change_tracking_sql}", "DDL", "Software1")

                        # Generate table_sync DDL
                        table_sync_sql = (
                            f"IF NOT EXISTS (SELECT Column2 FROM dbo.Hosted_DB_Table_Containing_List_Of_Tables_To_Sync "
                            f"WHERE Column2='{table_name}') "
                            f"INSERT INTO Hosted_DB_Table_Containing_List_Of_Tables_To_Sync (Column1, Column2, Column3, Column4) "
                            f"VALUES (Value1, '{table_name}', Value3, Value4);"
                        )
                        log(f"Sync_Scope DDL Generated:", "Update", "Software1")
                        log(f"{table_sync_sql}", "DDL", "Software1")

                        deferred_tracking_sql.append((table_name.upper(), change_tracking_sql))
                        deferred_scope_sql.append((table_name, table_sync_sql))

                        # Insert into Master_Table_With_Sync_Tables (CHECK if already exists first)
                        cursor.execute("""
                            IF NOT EXISTS (
                                SELECT 1 FROM ControlDatabase.dbo.Master_Table_With_Sync_Tables
                                WHERE TableName = ? AND DBType = ?
                            )
                            INSERT INTO ControlDatabase.dbo.Master_Table_With_Sync_Tables
                            (TableName, MajorVersion, MinorVersion, Column4, DBType)
                            VALUES (?, ?, ?, ?, ?)
                        """, table_name, "Software1", table_name, next_major, next_minor, "Value", "Software1")
                        conn.commit()

                        log(f"Added new record to Master_Table_With_Sync_Tables for table '{table_name}' and version {next_major}.{next_minor}", "Update", "Software1")

                        if not batch_wrapped:
                            sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                            command_count += 1

                # Handle IF NOT EXISTS (...) CREATE TABLE ...
                if cmd_upper.startswith("IF NOT EXISTS") and "CREATE TABLE" in cmd_upper:
                    # Extract the table name from the CREATE TABLE part
                    m = re.search(
                        r"CREATE\s+TABLE\s+(?:\[?\w+\]?\.)?\[?(\w+)\]?",
                        cmd,
                        re.IGNORECASE
                    )
                    table_name = m.group(1) if m else "UNKNOWN_TABLE"

                    # Description
                    descriptions.append(f"New {table_name} table (conditional)")

                    # Append the command verbatim (normalized) to the output
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1

                    # Skip temp tables for sync/CT
                    if not table_name.upper().startswith("TMP_"):
                        # Defer CT + sync scope
                        change_tracking_sql = (
                            f"IF NOT EXISTS(SELECT A.NAME FROM Sys.tables A "
                            f"JOIN sys.internal_tables B ON A.object_id = B.parent_object_id "
                            f"AND B.internal_type_desc = 'CHANGE_TRACKING' "
                            f"AND A.NAME = '{table_name}') "
                            f"ALTER TABLE [dbo].[{table_name}] ENABLE CHANGE_TRACKING;"
                        )
                        log("Change Tracking DDL Generated:", "Update", "Software1")
                        log(change_tracking_sql, "DDL", "Software1")
                        deferred_tracking_sql.append((table_name, change_tracking_sql))

                        table_sync_sql = (
                            f"IF NOT EXISTS (SELECT Column2 FROM dbo.Hosted_DB_Table_Containing_List_Of_Tables_To_Sync "
                            f"WHERE Column2='{table_name}') "
                            f"INSERT INTO Hosted_DB_Table_Containing_List_Of_Tables_To_Sync (Column1, Column2, Column3, Column4) "
                            f"VALUES (Value1, '{table_name}', Value3, Value4);"
                        )
                        log("Sync_Scope DDL Generated:", "Update", "Software1")
                        log(table_sync_sql, "DDL", "Software1")
                        deferred_scope_sql.append((table_name, table_sync_sql))

                        # Master_Table_With_Sync_Tables insert (same as normal CREATE path)
                        cursor.execute("""
                            IF NOT EXISTS (
                                SELECT 1 FROM ControlDatabase.dbo.Master_Table_With_Sync_Tables
                                WHERE TableName = ? AND DBType = ?
                            )
                            INSERT INTO ControlDatabase.dbo.Master_Table_With_Sync_Tables
                            (TableName, MajorVersion, MinorVersion, DefaultScopeId, DBType)
                            VALUES (?, ?, ?, ?, ?)
                        """, table_name, "Software1", table_name, next_major, next_minor, "Value", "Software1")
                        conn.commit()

                        log(f"Added new record to Master_Table_With_Sync_Tables for table '{table_name}' and version {next_major}.{next_minor}", "Update", "Software1")


                elif cmd_upper.startswith("ALTER TABLE"):
                    # Extract table name first
                    table_match = re.search(r"ALTER TABLE\s+(?:\[?\w+\]?\.)?\[?(\w+)\]?", cmd, re.IGNORECASE)
                    table_name = table_match.group(1) if table_match else "UNKNOWN_TABLE"

                    # Always count ALTER TABLE as one command
                    command_count += 1
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")

                    if "DROP CONSTRAINT" in cmd_upper:
                        descriptions.append(f"Dropping CONSTRAINT on {table_name} table")

                    elif "ADD CONSTRAINT" in cmd_upper:
                        descriptions.append(f"New CONSTRAINT on {table_name} table")

                    elif "ADD" in cmd_upper:
                        # Extract the entire ADD clause
                        add_clause_match = re.search(r"ADD\s+(.*)", cmd, re.IGNORECASE | re.DOTALL)
                        if add_clause_match:
                            add_clause = add_clause_match.group(1).strip().rstrip(';')

                            # Remove wrapping parentheses if present
                            if add_clause.startswith("(") and add_clause.endswith(")"):
                                add_clause = add_clause[1:-1].strip()

                            # Split on commas but only outside of parentheses
                            columns = re.split(r',(?![^\(]*\))', add_clause)

                            for col_def in columns:
                                # Extract column name (first word optionally wrapped in brackets)
                                match = re.match(r"\[?(\w+)\]?", col_def.strip())
                                if match:
                                    column_name = match.group(1)
                                    descriptions.append(f"New {column_name} column")

                    elif "ALTER COLUMN" in cmd_upper:
                        match = re.search(r"ALTER COLUMN\s+\[?(\w+)\]?", cmd, re.IGNORECASE)
                        if match:
                            column_name = match.group(1)
                            descriptions.append(f"Altered {column_name} column")

                elif cmd_upper.startswith("DROP TABLE"):
                    match = re.search(r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:\[?\w+\]?\.)?\[?(\w+)\]?", cmd, re.IGNORECASE)
                    if match:
                        table_name = match.group(1)
                        if "IF EXISTS" in cmd_upper:
                            descriptions.append(f"Dropping {table_name} table (if exists)")
                            # Treat DROP ... IF EXISTS as a recreation indicator for summary description
                            recreated_tables.append(table_name)
                        else:
                            descriptions.append(f"Dropping {table_name} table")
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1

                elif "DROP COLUMN" in cmd_upper:
                    match = re.search(r"DROP COLUMN\s+\[?(\w+)\]?", cmd, re.IGNORECASE)
                    if match:
                        column_name = match.group(1)
                        descriptions.append(f"Dropping {column_name} column")
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1

                elif cmd_upper.startswith("IF NOT EXISTS") and re.search(r"\bCREATE\s+(?:UNIQUE\s+)?(?:NONCLUSTERED|CLUSTERED)?\s*INDEX\b", cmd_upper):
                    # Extract index name from inside the block (optional, for description)
                    m = re.search(
                        r"CREATE\s+(?:UNIQUE\s+)?(?:NONCLUSTERED|CLUSTERED)?\s*INDEX\s+\[?(\w+)\]?",
                        cmd,
                        re.IGNORECASE
                    )
                    if m:
                        descriptions.append(f"Creating index {m.group(1)} (conditional)")
                    else:
                        descriptions.append("Creating index (conditional)")

                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1


                elif "DROP INDEX" in cmd_upper:
                    match = re.search(r"DROP\s+INDEX\s+\[?(\w+)\]?\s+ON\s+(?:\[?dbo\]?\.)?\[?(\w+)\]?", cmd, re.IGNORECASE)
                    if match:
                        idx_name, table_name = match.groups()
                        descriptions.append(f"Dropped index {idx_name} on {table_name}")
                    else:
                        descriptions.append("Dropped index")
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1

                elif "sp_rename" in cmd_upper:
                    match = re.findall(r"sp_rename\s+N?'[^']+\.(\w+)',\s*N?'(\w+)'", cmd, re.IGNORECASE)
                    if match:
                        for old_name, new_name in match:
                            descriptions.append(f"Renamed table {old_name} → {new_name}")
                            renamed_tables_pending_check.append(new_name)
                            log(f"Captured renamed table for later PK check: {new_name}", "Debug", "Software1")
                        if old_name.upper().startswith("TMP_"):
                            recreated_tables.append(new_name)
                    else:
                        descriptions.append("Renamed object")

                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1
                    continue  # Ensure no double processing
                
                elif cmd_upper.startswith("CREATE SEQUENCE"):
                    match = re.search(r"CREATE\s+SEQUENCE\s+(?:\[?\w+\]?\.)?\[?(\w+)\]?", cmd, re.IGNORECASE)
                    if match:
                        sequence_name = match.group(1)
                        descriptions.append(f"New sequence: {sequence_name}")
                    sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    command_count += 1
                
                #PLACEHOLDER FOR DROP SEQUENCE HANDLING WHEN NEEDED
                #elif cmd_upper.startswith("DROP SEQUENCE"):
                    #match = re.search(r"DROP SEQUENCE\s+\[?\w+\]?\.)?\[?(\w+)\]?", cmd, re.IGNORECASE)
                    #if match:
                        #sequence_name = match.group(1)
                        #descriptions.append(f"Dropped sequence: {sequence_name}")
                    #sanitized_commands.append(cmd.strip().rstrip(";") + ";")
                    #command_count += 1

            # END: DDLDescription / DDLText

            # Apply deferred change tracking and scope SQLs
            for table_name, change_tracking_sql in deferred_tracking_sql:
                sanitized_commands.append(change_tracking_sql)
                #log(f"Deferred Change Tracking DDL Applied:", "Update", "Software1")
                #log(f"{change_tracking_sql}", "DDL", "Software1")

            for table_name, table_sync_sql in deferred_scope_sql:
                sanitized_commands.append(table_sync_sql)
                #log(f"Deferred Sync_Scope DDL Applied:", "Update", "Software1")
                #log(f"{table_sync_sql}", "DDL", "Software1")


            # Only insert and log if the number of valid commands equals the number of extracted commands
            # Check if any synthesized corrections collapsed multiple VB lines into one SQL command
            collapsed_commands = sum(
                1 for cmd in sql_commands
                if cmd.upper().startswith("IF NOT EXISTS") and (
                    "INFORMATION_SCHEMA.COLUMNS" in cmd.upper() or "SYSCOLUMNS" in cmd.upper()
                )
            )

            if command_count + collapsed_commands >= len(sql_commands):
                # Prefer a single, human-friendly description if detected a recreate
                if recreated_tables:
                    # unique, preserve order
                    seen = set()
                    recreated_tables = [t for t in recreated_tables if not (t in seen or seen.add(t))]

                    # Build a compact "Recreated tables: [A], [B], ..." prefix
                    rec_list = ", ".join(f"[{t}]" for t in recreated_tables)
                    rec_prefix = f"Recreated tables: {rec_list}"

                    # Keep other descriptions that are not duplicates of the recreated table entries
                    other_descs = [
                        d for d in descriptions
                        if not any(t.upper() in d.upper() for t in recreated_tables)
                    ]

                    combined = "; ".join([rec_prefix] + other_descs) if other_descs else rec_prefix

                    # Truncate to the DB column limit (500) to prevent "string or binary would be truncated"
                    MAX_DESC_LEN = 500
                    if len(combined) > MAX_DESC_LEN:
                        combined = combined[: MAX_DESC_LEN - 3].rstrip() + "..."

                    # Replace descriptions with the single combined (and truncated) entry
                    descriptions = [combined]

                # --- DEDUPE & NORMALIZE sanitized_commands BEFORE anything else ---
                def _norm(s: str) -> str:
                    # case/whitespace-insensitive key
                    return re.sub(r"\s+", " ", s.strip()).upper()

                seen = set()
                deduped = []
                for s in sanitized_commands:
                    key = _norm(s)
                    if key not in seen:
                        seen.add(key)
                        deduped.append(s.strip().rstrip(";") + ";")  # normalize semicolons
                sanitized_commands = deduped

                # --- FINAL PROCESSING: renamed tables -> require PK command, then CT append ---
                for table_name in renamed_tables_pending_check:
                    if not has_pk_creation_command(table_name, sanitized_commands):
                        raise Exception(
                            f"Renamed table '{table_name}' is missing a PRIMARY KEY creation command. Aborting version update."
                        )

                    ct_sql = (
                        f"IF NOT EXISTS(SELECT A.NAME FROM Sys.tables A "
                        f"JOIN sys.internal_tables B ON A.object_id = B.parent_object_id "
                        f"AND B.internal_type_desc = 'CHANGE_TRACKING' "
                        f"AND A.NAME = '{table_name}') "
                        f"ALTER TABLE [dbo].[{table_name}] ENABLE CHANGE_TRACKING;"
                    )

                    # Only append CT if a similar line for this table isn't already present
                    if not any("ENABLE CHANGE_TRACKING" in _norm(c) and table_name.upper() in _norm(c)
                            for c in sanitized_commands):
                        log(f"Change Tracking DDL for renamed table '{table_name}' generated.", "Update", "Software1", next_major, next_minor)
                        log(ct_sql, "DDL", "Software1", next_major, next_minor)
                        sanitized_commands.append(ct_sql)

                # Re-enable change tracking for recreated tables (DROP ... IF EXISTS or sp_rename tmp -> real)
                # Deduplicate preserved-order table list
                seen_rt = set()
                recreated_unique = []
                for t in recreated_tables:
                    key = t.upper()
                    if key not in seen_rt:
                        seen_rt.add(key)
                        recreated_unique.append(t)

                for table_name in recreated_unique:
                    ct_sql = (
                        f"IF NOT EXISTS(SELECT A.NAME FROM Sys.tables A "
                        f"JOIN sys.internal_tables B ON A.object_id = B.parent_object_id "
                        f"AND B.internal_type_desc = 'CHANGE_TRACKING' "
                        f"AND A.NAME = '{table_name}') "
                        f"ALTER TABLE [dbo].[{table_name}] ENABLE CHANGE_TRACKING;"
                    )

                    # Only append CT if a similar line for this table isn't already present
                    if not any("ENABLE CHANGE_TRACKING" in _norm(c) and table_name.upper() in _norm(c)
                            for c in sanitized_commands):
                        log(f"Change Tracking DDL for recreated table '{table_name}' generated.", "Update", "Software1", next_major, next_minor)
                        log(ct_sql, "DDL", "Software1", next_major, next_minor)
                        sanitized_commands.append(ct_sql)

                # --- Now build the final command_text from the updated sanitized_commands ---
                command_text = " ".join(sanitized_commands)

                # Build the final command_description (ensure defined and within DB length limits)
                MAX_DESC_LEN = 500
                if descriptions:
                    command_description = "; ".join(descriptions)
                else:
                    # Fallback: try to generate a short description from the command text
                    try:
                        command_description = generate_standard_description(command_text)
                    except Exception:
                        command_description = "DDL command"

                # Truncate to fit DB column (prevent "string or binary would be truncated")
                if len(command_description) > MAX_DESC_LEN:
                    command_description = command_description[: MAX_DESC_LEN - 3].rstrip() + "..."

                # Insert into Column_Containing_DDLs with the UPDATED command_text
                cursor.execute("""
                    INSERT INTO ControlDatabase.dbo.Column_Containing_DDLs
                        (DataBaseType, MajorVersion, MinorVersion, DDLDescription, DDLText)
                    VALUES (?, ?, ?, ?, ?)
                """, "Software1", next_major, next_minor, command_description, command_text)

                conn.commit()
                log(f"Inserted {command_count} DDL command(s) into Column_Containing_DDLs for version {major}.{next_minor}.", "Update", "Software1")

                # Update TableContainingVersionInfo
                cursor.execute("""
                    UPDATE ControlDatabase.dbo.TableContainingVersionInfo
                    SET MajorVersionColumn = ?, MinorVersionVersionColumn = ?, LastUpdated = ?
                    WHERE DBType = 'Software1'
                """, next_major, next_minor, datetime.now())

                conn.commit()
                log(f"Updated TableContainingVersionInfo: MajorVersionColumn = {major}, MinorVersionVersionColumn = {next_minor}.", "Update", "Software1", next_major, next_minor)
            else:
                error_msg = (
                    f"CRITICAL: Version {target_version_label} mismatch — "
                    f"{len(sql_commands)} command(s) extracted, but only {command_count} recognized and processed. Script halted."
                )
                log(error_msg, "Error", "Software1")
                raise Exception(error_msg)

        db_major = next_major
        db_minor = next_minor
        db_version = Version(f"{db_major}.{db_minor}")
    except Exception as e:
        conn.rollback()
        log(f"Rollback due to error in version {target_version_label}: {str(e)}", "Error", "Software1")
        raise    
log(f"All versions applied. Server is on version {db_version}.", "Hourly/Manual Check", "Software1")
log(f"Process complete. Server version: {db_version} equals File_Containing_Version_Info version: {file_version}", "Hourly/Manual Check", "Software1")
