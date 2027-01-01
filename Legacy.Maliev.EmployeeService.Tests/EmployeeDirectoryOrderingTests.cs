using System.Data;
using System.Data.Common;
using System.Text.RegularExpressions;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Data;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Microsoft.Extensions.DependencyInjection;
using Npgsql;
using Xunit.Abstractions;

namespace Legacy.Maliev.EmployeeService.Tests;

/// <summary>Checks provider-translated directory ordering without opening a database connection.</summary>
/// <param name="output">Captures the generated directory SQL with synthetic paging parameters.</param>
public sealed class EmployeeDirectoryOrderingTests(ITestOutputHelper output)
{
    /// <summary>Adjacent pages need the same total order even when employees share an email.</summary>
    /// <param name="sort">The requested directory sort.</param>
    /// <param name="keys">Expected sort columns and directions, including a unique key.</param>
    /// <returns>A task that checks both adjacent page commands.</returns>
    [Theory]
    [InlineData(EmployeeSortType.EmployeeEmail_Ascending, "Email, ID")]
    [InlineData(EmployeeSortType.EmployeeEmail_Descending, "Email DESC, ID DESC")]
    [InlineData(EmployeeSortType.EmployeeId_Ascending, "ID")]
    [InlineData(EmployeeSortType.EmployeeId_Descending, "ID DESC")]
    public async Task AdjacentPages_HaveUniqueOrdering(EmployeeSortType sort, string keys)
    {
        await using var connection = new NpgsqlConnection();
        var commands = new DirectoryCommands();
        var options = new DbContextOptionsBuilder<EmployeeDbContext>()
            .UseNpgsql(connection)
            .AddInterceptors(new OfflineConnection(), commands)
            .Options;
        await using var context = new EmployeeDbContext(options);
        var repository = new EmployeeRepository(context, TimeProvider.System);

        await repository.GetEmployeesAsync(sort, null, 1, 2, CancellationToken.None);
        await repository.GetEmployeesAsync(sort, null, 2, 2, CancellationToken.None);

        Assert.Equal(ConnectionState.Closed, connection.State);
        Assert.Equal(2, commands.Pages.Count);
        foreach (var sql in commands.Pages) output.WriteLine(sql);
        for (var page = 0; page < commands.Pages.Count; page++)
        {
            var sql = Regex.Replace(commands.Pages[page], @"\s+", " ");
            var unqualified = Regex.Replace(sql, @"\b\w+\.""(\w+)""", "$1");
            // Npgsql pages the employees before joining their optional addresses.
            Assert.Contains($"ORDER BY {keys} LIMIT 2 OFFSET {page * 2} ", unqualified);
            Assert.EndsWith($"ORDER BY {keys}", unqualified);
        }
    }

    private sealed class OfflineConnection : DbConnectionInterceptor
    {
        public override ValueTask<InterceptionResult> ConnectionOpeningAsync(DbConnection connection,
            ConnectionEventData eventData, InterceptionResult result, CancellationToken cancellationToken = default) =>
            ValueTask.FromResult(InterceptionResult.Suppress());
    }

    private sealed class DirectoryCommands : DbCommandInterceptor
    {
        internal List<string> Pages { get; } = [];

        public override ValueTask<InterceptionResult<DbDataReader>> ReaderExecutingAsync(DbCommand command,
            CommandEventData eventData, InterceptionResult<DbDataReader> result, CancellationToken cancellationToken = default)
        {
            // Supply only a total so the repository reaches Skip/Take. Never execute SQL.
            var rows = new DataTable();
            if (command.CommandText.StartsWith("SELECT count(", StringComparison.OrdinalIgnoreCase))
            {
                rows.Columns.Add("Total", typeof(int));
                rows.Rows.Add(4);
            }
            else
            {
                Pages.Add(Regex.Replace(command.CommandText, @"@(\w+)", match =>
                    Assert.IsType<int>(command.Parameters[match.Groups[1].Value].Value).ToString()));
            }
            return ValueTask.FromResult(InterceptionResult<DbDataReader>.SuppressWithResult(rows.CreateDataReader()));
        }
    }
}

/// <summary>Checks real directory pages on PostgreSQL, including a tie spanning many pages.</summary>
/// <param name="fixture">The migrated database owned by this directory fixture.</param>
public sealed class EmployeeStoredDirectoryOrderingTests(EmployeeDirectoryParityFixture fixture)
    : IClassFixture<EmployeeDirectoryParityFixture>
{
    /// <summary>Each employee appears once in the requested order on a stable directory.</summary>
    /// <param name="sort">One of the four public directory sort modes.</param>
    /// <returns>A task that reads all eight adjacent pages.</returns>
    [Theory]
    [InlineData(EmployeeSortType.EmployeeEmail_Ascending)]
    [InlineData(EmployeeSortType.EmployeeEmail_Descending)]
    [InlineData(EmployeeSortType.EmployeeId_Ascending)]
    [InlineData(EmployeeSortType.EmployeeId_Descending)]
    public async Task SharedEmail_AllPagesPreserveMembershipAndOrder(EmployeeSortType sort)
    {
        await fixture.SeedAsync(EmployeeDirectoryPageAssertions.Rows());
        await using var scope = fixture.Factory.Services.CreateAsyncScope();
        await EmployeeDirectoryPageAssertions.CheckAsync(scope.ServiceProvider.GetRequiredService<EmployeeDbContext>(), sort);
    }
}

/// <summary>Database assertions shared by the directory suite and isolated PostgreSQL checks.</summary>
public static class EmployeeDirectoryPageAssertions
{
    /// <summary>Places fourteen tied records between two distinct emails.</summary>
    /// <returns>The synthetic directory to seed on an isolated database.</returns>
    public static DirectoryRow[] Rows() => Enumerable.Range(21, 16).Select(id =>
        new DirectoryRow(id, "Synthetic", "Directory",
            id switch { 21 => "z@example.invalid", 36 => "a@example.invalid", _ => "m@example.invalid" })).ToArray();

    /// <summary>Checks every page of the seeded directory.</summary>
    /// <param name="db">The test context containing the synthetic rows.</param>
    /// <param name="sort">The directory ordering to check.</param>
    /// <returns>A task that completes after comparing the complete employee sequence.</returns>
    public static async Task CheckAsync(EmployeeDbContext db, EmployeeSortType sort)
    {
        var ids = Enumerable.Range(21, 16).ToArray();
        // The two outer emails deliberately sort in the opposite order from their IDs.
        int[] byEmail = [36, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 21];
        var expected = sort switch
        {
            EmployeeSortType.EmployeeEmail_Ascending => byEmail,
            EmployeeSortType.EmployeeEmail_Descending => byEmail.Reverse().ToArray(),
            EmployeeSortType.EmployeeId_Ascending => ids,
            EmployeeSortType.EmployeeId_Descending => ids.Reverse().ToArray(),
            _ => throw new ArgumentOutOfRangeException(nameof(sort)),
        };

        var repository = new EmployeeRepository(db, TimeProvider.System);
        var actual = new List<int>();
        for (var page = 1; page <= 8; page++)
        {
            var result = await repository.GetEmployeesAsync(sort, null, page, 2, CancellationToken.None);
            Assert.NotNull(result);
            Assert.Equal(ids.Length, result.TotalRecords);
            Assert.Equal(page, result.PageIndex);
            Assert.Equal(8, result.TotalPages);
            Assert.Equal(page < 8, result.HasNextPage);
            Assert.Equal(page > 1, result.HasPreviousPage);
            Assert.Equal(2, result.Items.Count);
            actual.AddRange(result.Items.Select(item => item.Id));
        }
        Assert.Equal(expected, actual);
    }
}
