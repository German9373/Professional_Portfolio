CREATE OR ALTER PROCEDURE dbo.Create_New_DB
    @NewDbName SYSNAME,
    @NABP INT,
    @NPI BIGINT
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @TargetDbName SYSNAME = N'Software_Prefix' + @NewDbName;

    -- Refuse to overwrite an existing DB
    IF DB_ID(@TargetDbName) IS NOT NULL
    BEGIN
        RAISERROR('Database "%s" already exists. This proc only creates NEW databases.', 16, 1, @TargetDbName);
        RETURN;
    END

    DECLARE 
        @BackupFile  NVARCHAR(4000) = N'Target_Backup_Directory',
        @FileNumber  INT            = 3,
        @DataPath    NVARCHAR(4000) = N'Target_Data_Path',
        @LogPath     NVARCHAR(4000) = N'Target_Log_Path';

    IF RIGHT(@DataPath,1) NOT IN ('\','/') SET @DataPath += N'\';
    IF RIGHT(@LogPath,1)  NOT IN ('\','/') SET @LogPath  += N'\';

    -- Physical file names that match new DB name
    DECLARE 
        @Mdf NVARCHAR(4000) = @DataPath + @TargetDbName + N'.mdf',
        @Ldf NVARCHAR(4000) = @LogPath  + @TargetDbName + N'_log.ldf';

    -- Logical names from the backup
    DECLARE 
        @DataLogical SYSNAME = N'Backup_Data_Logical',
        @LogLogical  SYSNAME = N'Backup_Log_Logical';

    -- Restore
    DECLARE @SQL NVARCHAR(MAX) =
        N'RESTORE DATABASE ' + QUOTENAME(@TargetDbName) + N'
          FROM DISK = ' + QUOTENAME(@BackupFile, '''') + N'
          WITH FILE = ' + CAST(@FileNumber AS NVARCHAR(10)) + N',
               MOVE ' + QUOTENAME(@DataLogical, '''') + N' TO ' + QUOTENAME(@Mdf, '''') + N',
               MOVE ' + QUOTENAME(@LogLogical,  '''') + N' TO ' + QUOTENAME(@Ldf, '''') + N',
               NOUNLOAD, STATS = 5;';
    BEGIN TRY
        EXEC (@SQL);

         -- rename data file logical name
        DECLARE @RenameDataSql nvarchar(max) =
            N'ALTER DATABASE ' + QUOTENAME(@TargetDbName) +
            N' MODIFY FILE (NAME = ' + QUOTENAME(@DataLogical, '''') +
            N', NEWNAME = ' + QUOTENAME(@TargetDbName, '''') + N');';
        EXEC sys.sp_executesql @RenameDataSql;

        -- rename log file logical name
        DECLARE @RenameLogSql nvarchar(max) =
            N'ALTER DATABASE ' + QUOTENAME(@TargetDbName) +
            N' MODIFY FILE (NAME = ' + QUOTENAME(@LogLogical, '''') +
            N', NEWNAME = ' + QUOTENAME(@TargetDbName + N'_log', '''') + N');';
        EXEC sys.sp_executesql @RenameLogSql;

    END TRY
    BEGIN CATCH
        DECLARE @msg NVARCHAR(2048) = ERROR_MESSAGE();
        RAISERROR('Restore failed: %s', 16, 1, @msg);
        RETURN;
    END CATCH
    -- Enable CHANGE TRACKING at the database level
    DECLARE @EnableCT nvarchar(max) =
    N'IF NOT EXISTS (
        SELECT 1
        FROM sys.change_tracking_databases
        WHERE database_id = DB_ID(N''' + N'SoftwarePrefix' + @NewDbName + N''')
    )
    BEGIN
        ALTER DATABASE ' + QUOTENAME(N'SoftwarePrefix' + @NewDbName) + N'
            SET CHANGE_TRACKING = ON
            (CHANGE_RETENTION = 14 DAYS, AUTO_CLEANUP = ON);
    END;';
    EXEC (@EnableCT);
END


--------------------------------------------------------------------------------------------------------Reset DB Logins

SET @SQL = N'
USE' + QUOTENAME(N'SoftwarePrefix' + @NewDBName) + N'
IF EXISTS (SELECT name FROM sys.database_principals WHERE name = ''SoftwareUser'')
BEGIN
    drop user SoftwareUser
END
create user SoftwareUser for login SoftwareUser
exec sp_addrolemember ''db_datareader'', ''SoftwareUser''
exec sp_addrolemember ''db_datawriter'', ''SoftwareUser''


IF EXISTS (SELECT name FROM sys.database_principals WHERE name = ''Software2User'')
BEGIN
    drop user Software2User
END
create user Software2User for login Software2User
exec sp_addrolemember ''db_datareader'', ''Software2User''
exec sp_addrolemember ''db_datawriter'', ''Software2User''


IF EXISTS (SELECT name FROM sys.database_principals WHERE name = ''BackupUser'')
BEGIN
    drop user BackupUser
END
create user BackupUser for login BackupUser
exec sp_addrolemember ''db_BackupUser'', ''BackupUser''
'
EXEC sys.sp_executesql @SQL
PRINT 'DB Logins reset'

------------------------------------------------------------------------------------------------------------------Reset software license expiration

SET @SQL = N'
USE' + QUOTENAME(N'SoftwarePrefix' + @NewDBName) + N'
update Table1 set setting= ''20991231'' where column 1 = ''ExpirationDateValue''
update Table1 set setting= ''N'' where column 1 = ''ExpirationValue''
'
EXEC sys.sp_executesql @SQL
PRINT 'License Expiration reset'

-----------------------------------------------------------------------------------------------------------------Reset software user password to master password

SET @SQL = N'
USE' + QUOTENAME(N'SoftwarePrefix' + @NewDBName) + N'

UPDATE Table2
SET Column2 = ''???''
WHERE Column1 = ''???''

UPDATE Table2
SET Column3 = ''???''
WHERE Column1 = ''???''

UPDATE Table2
SET Column4 = ''???''
WHERE Column1 = ''???''

UPDATE Table2
SET LastLoginDate = GETDATE()

UPDATE Table2
SET LockOutCount = 0
WHERE Column5 = ''???''

INSERT INTO Table2
VALUES (''???'', ???, ''???'', GETDATE())
'
EXEC sys.sp_executesql @SQL
PRINT 'Security enabled and ??? user reset'

-----------------------------------------------------------------------------------------------------------Set Store Settings

SET @SQL =
    N'USE ' + QUOTENAME(N'SoftwarePrefix' + @NewDbName) + N';
      UPDATE Table3
         SET Column1    = N''???'',
             Column2    = N''SoftarePrefix' + REPLACE(@NewDbName, '''', '''''') + N''',
             Column3    = @pNABP,
             Column4    = @pNPI;';

EXEC sys.sp_executesql
    @SQL,
    N'@pNABP int, @pNPI bigint',
    @pNABP = @NABP,
    @pNPI  = @NPI;

PRINT 'Store Settings set'

-----------------------------------------------------------------------------------------------------------Update the DB schema to latest DB version

--Note: This section uses the exact same script as seen here: https://github.com/German9373/Portfolio/blob/main/DB%20Administration/Database_Version_Auto_Upgrade_Framework/2.%20Local_DB_Version_Auto_Update/DB_Auto_Update_Sample.sql


-----------------------------------------------------------------------------------------------------------Change tacking on all eligible tables

SET @SQL = N'
USE' + QUOTENAME(N'SoftwarePrefix' + @NewDBName) + N'

DECLARE @schemaName NVARCHAR(256)
DECLARE @table NVARCHAR(256)
DECLARE @sqlCommand NVARCHAR(MAX)

DECLARE tableCursor CURSOR FOR
    SELECT 
        QUOTENAME(s.name) AS schemaName, 
        QUOTENAME(t.name) AS tableName
    FROM 
        sys.tables t
    INNER JOIN 
        sys.schemas s ON t.schema_id = s.schema_id

OPEN tableCursor

FETCH NEXT FROM tableCursor INTO @schemaName, @table

WHILE @@FETCH_STATUS = 0
BEGIN
    -- Check if the table has a primary key
    IF EXISTS (
        SELECT 1
        FROM sys.indexes i
        WHERE i.object_id = OBJECT_ID(@schemaName + ''.'' + @table)
        AND i.is_primary_key = 1
    )
    BEGIN
        -- Check if change tracking is already enabled for the table
        IF NOT EXISTS (
            SELECT 1
            FROM sys.change_tracking_tables ctt
            WHERE ctt.object_id = OBJECT_ID(@schemaName + ''.'' + @table)
        )
        BEGIN
            SET @sqlCommand = ''ALTER TABLE '' + @schemaName + ''.'' + @table + '' ENABLE CHANGE_TRACKING WITH (TRACK_COLUMNS_UPDATED = ON)''
            EXEC sp_executesql @sqlCommand
            PRINT ''Change tracking enabled for table '' + @schemaName + ''.'' + @table
        END
        ELSE
        BEGIN
            PRINT ''Change tracking already enabled for table '' + @schemaName + ''.'' + @table
        END
    END
    ELSE
    BEGIN
        PRINT ''Skipping table '' + @schemaName + ''.'' + @table + '' as it does not have a primary key''
    END

    FETCH NEXT FROM tableCursor INTO @schemaName, @table
END

CLOSE tableCursor
DEALLOCATE tableCursor
'
EXEC sys.sp_executesql @SQL
