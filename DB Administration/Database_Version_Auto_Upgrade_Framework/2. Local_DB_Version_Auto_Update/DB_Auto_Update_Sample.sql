
-- Required SETs packaged once
DECLARE @SetPreamble nvarchar(max) = N'
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET NUMERIC_ROUNDABORT OFF;
';

DECLARE 
    @DatabaseType NVARCHAR(50) = 'DBTypeValue',
    @TargetDB SYSNAME,
    @MajorVersion INT,
    @MinorVersion INT,
    @TargetMajorVersion INT,
    @TargetMinorVersion INT,
    @NextMinorVersion INT,
    @NextCommandText NVARCHAR(MAX),
    @DynamicSQL NVARCHAR(MAX),
    @MajorVersionStr NVARCHAR(10),
    @NextMinorVersionStr NVARCHAR(10);

-- Targets
DECLARE @TargetDatabases TABLE (DBName SYSNAME);
INSERT INTO @TargetDatabases (DBName)
VALUES
    ('DB1'),
    ('DB2'),
    ('DB3')

DECLARE db_cursor CURSOR FOR SELECT DBName FROM @TargetDatabases;
OPEN db_cursor;
FETCH NEXT FROM db_cursor INTO @TargetDB;

WHILE @@FETCH_STATUS = 0
BEGIN
    /* Get current version from target DB */
    SET @DynamicSQL = N'SELECT @MajorOut = MajorVersionColumn, @MinorOut = MinorVersionColumn FROM [' + @TargetDB + '].dbo.DB_Version_Table;';
    EXEC sp_executesql
        @DynamicSQL,
        N'@MajorOut INT OUTPUT, @MinorOut INT OUTPUT',
        @MajorOut = @MajorVersion OUTPUT, @MinorOut = @MinorVersion OUTPUT;

    /* Get max version from linked server */
    IF OBJECT_ID('tempdb..#MaxVersion') IS NOT NULL DROP TABLE #MaxVersion;
    CREATE TABLE #MaxVersion (MaxMajorVersion INT, MaxMinorVersion INT);
    INSERT INTO #MaxVersion
    EXEC ('SELECT TargetMajorVersionColumn, TargetMinorVersionColumn 
           FROM [ControlDatabase].[dbo].[ControlTable] 
           WHERE DBType = ''' + @DatabaseType + '''') AT [LinkedServer];

    SELECT TOP 1 @TargetMajorVersion = MaxMajorVersion, @TargetMinorVersion = MaxMinorVersion FROM #MaxVersion;

    /* Log current/target versions */
    INSERT INTO [LinkedServer].[DDLCommandsAutoInfoDB].[dbo].[DDLCommandsAutoLogs] (LogText, TimeStamp)
    VALUES (
        'INFO: [' + @TargetDB + '] current version: ' +
        CAST(@MajorVersion AS NVARCHAR) + '.' + CAST(@MinorVersion AS NVARCHAR) +
        ', target version: ' +
        CAST(@TargetMajorVersion AS NVARCHAR) + '.' + CAST(@TargetMinorVersion AS NVARCHAR),
        GETDATE()
    );

    /* Upgrade loop */
    WHILE @MajorVersion < @TargetMajorVersion OR 
         (@MajorVersion = @TargetMajorVersion AND @MinorVersion < @TargetMinorVersion)
    BEGIN
        SET @NextMinorVersion = @MinorVersion + 1;
        SET @MajorVersionStr = CONVERT(NVARCHAR(10), @MajorVersion);
        SET @NextMinorVersionStr = CONVERT(NVARCHAR(10), @NextMinorVersion);

        -- Clear old command & temp
        SET @NextCommandText = NULL;
        IF OBJECT_ID('tempdb..#RemoteDDL') IS NOT NULL DROP TABLE #RemoteDDL;
        CREATE TABLE #RemoteDDL (CommandText NVARCHAR(MAX));

        -- Pull DDL from central table (linked server)
        INSERT INTO #RemoteDDL (CommandText)
        EXEC (
            'SELECT CommandText 
             FROM [ControlDatabase].[dbo].[ColumnContainingDDLCommands]
             WHERE DatabaseType = ''' + @DatabaseType + ''' 
               AND MajorVersion = ' + @MajorVersionStr + '
               AND MinorVersion = ' + @NextMinorVersionStr
        ) AT [LinkedServer];

        SELECT TOP 1 @NextCommandText = CommandText FROM #RemoteDDL;

        IF @NextCommandText IS NOT NULL
        BEGIN
            BEGIN TRY
                /* Guardrails: remove batch splitters and rogue OFFs */
                SET @NextCommandText = REPLACE(@NextCommandText, CHAR(13)+CHAR(10)+'GO'+CHAR(13)+CHAR(10), CHAR(13)+CHAR(10));
                SET @NextCommandText = REPLACE(@NextCommandText, 'GO'+CHAR(13)+CHAR(10), '');
                SET @NextCommandText = REPLACE(@NextCommandText, CHAR(13)+CHAR(10)+'GO', '');
                SET @NextCommandText = REPLACE(@NextCommandText, 'SET QUOTED_IDENTIFIER OFF;', '');
                SET @NextCommandText = REPLACE(@NextCommandText, 'SET QUOTED_IDENTIFIER OFF', '');

                /* Execute DDL with preamble in SAME batch */
                SET @DynamicSQL = @SetPreamble + N'
                USE [' + @TargetDB + '];
                ' + @NextCommandText;

                EXEC sp_executesql @DynamicSQL;

                /* Update version */
                SET @DynamicSQL = @SetPreamble + N'
                USE [' + @TargetDB + '];
                UPDATE dbo.DB_Version_Table
                SET MajorVersion = ' + @MajorVersionStr + ',
                    MinorVersion = ' + @NextMinorVersionStr + ';
';
                EXEC sp_executesql @DynamicSQL;

                /* Insert any created tables into specified table with list of tables (needed for data syncing)*/
                DECLARE @CreatePos INT = 0;
                DECLARE @Cmd NVARCHAR(MAX) = @NextCommandText;
                DECLARE @TableName NVARCHAR(256);

                WHILE 1 = 1
                BEGIN
                    SET @CreatePos = CHARINDEX('CREATE TABLE', UPPER(@Cmd));
                    IF @CreatePos = 0 BREAK;

                    SET @Cmd = SUBSTRING(@Cmd, @CreatePos + 12, LEN(@Cmd));
                    SET @TableName = LTRIM(RTRIM(LEFT(@Cmd, CHARINDEX('(', @Cmd + ')') - 1)));
                    IF CHARINDEX('.', @TableName) > 0
                        SET @TableName = RIGHT(@TableName, LEN(@TableName) - CHARINDEX('.', @TableName));
                    SET @TableName = REPLACE(REPLACE(@TableName, '[', ''), ']', '');

                    SET @DynamicSQL = @SetPreamble + N'
                    USE [' + @TargetDB + '];
                    INSERT INTO dbo.SpecifiedTableWithListOfTables VALUES (''' + @TableName + ''');
                    ';
                    EXEC sp_executesql @DynamicSQL;

                    SET @Cmd = STUFF(@Cmd, 1, CHARINDEX(')', @Cmd) + 1, '');
                END

                /* Log success and advance minor */
                INSERT INTO [LinkedServer].[DDLCommandsAutoInfoDB].[dbo].[DDLCommandsAutoLogs] (LogText, TimeStamp)
                VALUES (
                    'SUCCESS: [' + @TargetDB + '] upgraded to version ' +
                    @MajorVersionStr + '.' + @NextMinorVersionStr + ' using DDL command.',
                    GETDATE()
                );

                SET @MinorVersion = @NextMinorVersion;
            END TRY
            BEGIN CATCH
                INSERT INTO [LinkedServer].[DDLCommandsAutoInfoDB].[dbo].[DDLCommandsAutoLogs] (LogText, TimeStamp)
                VALUES (
                    'FAILURE: [' + @TargetDB + '] failed to apply version ' +
                    @MajorVersionStr + '.' + @NextMinorVersionStr +
                    '. Err ' + CAST(ERROR_NUMBER() AS nvarchar(10)) +
                    ', Sev ' + CAST(ERROR_SEVERITY() AS nvarchar(10)) +
                    ', State ' + CAST(ERROR_STATE() AS nvarchar(10)) +
                    ', Line ' + CAST(ERROR_LINE() AS nvarchar(10)) +
                    ': ' + ERROR_MESSAGE(),
                    GETDATE()
                );
                BREAK;
            END CATCH
        END
        ELSE
        BEGIN
            INSERT INTO [LinkedServer].[DDLCommandsAutoInfoDB].[dbo].[DDLCommandsAutoLogs] (LogText, TimeStamp)
            VALUES (
                'WARNING: Missing DDL command for [' + @TargetDB + '] version ' +
                @MajorVersionStr + '.' + @NextMinorVersionStr,
                GETDATE()
            );
            BREAK;
        END
    END

    FETCH NEXT FROM db_cursor INTO @TargetDB;
END

CLOSE db_cursor;
DEALLOCATE db_cursor;