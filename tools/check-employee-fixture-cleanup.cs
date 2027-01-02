#!/usr/bin/env -S dotnet run --file
#:property PublishAot=false
#:property TreatWarningsAsErrors=true
#:include ../Legacy.Maliev.EmployeeService.Tests/EmployeeFixtureCleanup.cs

// dotnet run --file tools/check-employee-fixture-cleanup.cs
// Only synthetic resources are used. No Employee host or database starts.
using Legacy.Maliev.EmployeeService.Tests;

await CheckAsync(false);
await CheckAsync(true);
await CheckAsync(true, "host");
await CheckAsync(false, "key");
await CheckAsync(true, "redis", "postgres", "evidence");
await CheckAsync(true, "host", "key", "alternate", "redis", "postgres", "evidence");
await CheckMissingHostAsync(false);
await CheckMissingHostAsync(true);
Console.WriteLine("Eight Employee fixture cleanup scenarios passed.");

static async Task CheckAsync(bool complete, params string[] fail)
{
    var events = new List<string>();
    var errors = fail.ToDictionary(name => name, name => name is "host" or "redis"
        ? (Exception)new OperationCanceledException(name)
        : new InvalidOperationException(name));
    void Record(string name)
    {
        events.Add(name);
        if (errors.TryGetValue(name, out var error)) throw error;
    }

    Exception? observed = null;
    try
    {
        await EmployeeFixtureCleanup.DisposeAsync(
            complete ? new Resource(() => Record("host")) : null,
            new Resource(() => Record("key")),
            new Resource(() => Record("alternate")),
            complete ? new Resource(() => Record("redis")) : null,
            new Resource(() => Record("postgres")),
            complete ? () => Record("evidence") : null);
    }
    catch (Exception error)
    {
        observed = error;
    }

    string[] expected = complete
        ? ["host", "key", "alternate", "redis", "postgres", "evidence"]
        : ["key", "alternate", "postgres"];
    if (!events.SequenceEqual(expected))
        throw new InvalidOperationException("A release or final verification was skipped, reordered or repeated.");

    bool preserved = fail.Length switch
    {
        0 => observed is null,
        1 => ReferenceEquals(errors[fail[0]], observed),
        _ => observed is AggregateException aggregate && aggregate.InnerExceptions.SequenceEqual(fail.Select(name => errors[name]))
    };
    if (!preserved) throw new InvalidOperationException("Cleanup did not preserve the original failures in order.");
}

static async Task CheckMissingHostAsync(bool multipleFailures)
{
    var attempts = new List<string>();
    var entered = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
    var finish = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
    using var source = new CancellationTokenSource();
    source.Cancel();
    var cancellation = new OperationCanceledException(source.Token);
    var database = new AggregateException(new InvalidOperationException("database"));
    var verification = new InvalidOperationException("verification");

    ValueTask CancelImmediately()
    {
        attempts.Add("redis");
        throw cancellation;
    }

    async ValueTask ReleaseDatabaseAsync()
    {
        attempts.Add("postgres");
        entered.SetResult();
        await finish.Task;
        if (multipleFailures) throw database;
    }

    var cleanup = EmployeeFixtureCleanup.DisposeAsync(
        null, new Resource(() => attempts.Add("key")), new Resource(() => attempts.Add("alternate")),
        new AsyncResource(CancelImmediately), new AsyncResource(ReleaseDatabaseAsync), () =>
        {
            attempts.Add("evidence");
            if (multipleFailures) throw verification;
        });

    var limit = TimeSpan.FromSeconds(5);
    bool waiting;
    try
    {
        await Task.WhenAny(entered.Task, cleanup).WaitAsync(limit);
        waiting = entered.Task.IsCompletedSuccessfully && !cleanup.IsCompleted &&
            attempts.SequenceEqual(["key", "alternate", "redis", "postgres"]);
    }
    finally
    {
        finish.TrySetResult();
    }

    Exception? observed = null;
    try { await cleanup.WaitAsync(limit); }
    catch (Exception error) { observed = error; }

    if (!waiting || !attempts.SequenceEqual(["key", "alternate", "redis", "postgres", "evidence"]))
        throw new InvalidOperationException("An uninitialized host must not skip releases or allow early verification.");
    if (multipleFailures)
    {
        if (observed is not AggregateException combined ||
            !combined.InnerExceptions.SequenceEqual([cancellation, database, verification]))
            throw new InvalidOperationException("Cleanup must retain the original failure objects in order.");
    }
    else if (!ReferenceEquals(cancellation, observed) || !cleanup.IsCanceled)
        throw new InvalidOperationException("Cleanup must preserve the original cancellation.");
}

sealed class Resource(Action release) : IDisposable, IAsyncDisposable
{
    public void Dispose() => release();

    public async ValueTask DisposeAsync()
    {
        await Task.Yield();
        release();
    }
}

sealed class AsyncResource(Func<ValueTask> release) : IAsyncDisposable
{
    public ValueTask DisposeAsync() => release();
}
