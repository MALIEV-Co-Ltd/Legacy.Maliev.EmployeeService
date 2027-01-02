using System.Runtime.ExceptionServices;

namespace Legacy.Maliev.EmployeeService.Tests;

internal static class EmployeeFixtureCleanup
{
    // A failed release must not strand later resources or hide controlled transport assertions.
    internal static async Task DisposeAsync(
        IAsyncDisposable? host,
        IDisposable key,
        IDisposable alternateKey,
        IAsyncDisposable? redis,
        IAsyncDisposable postgres,
        Action? verifyTransport = null)
    {
        List<Exception>? failures = null;

        if (host is not null) await ReleaseAsync(host);
        Attempt(key.Dispose);
        Attempt(alternateKey.Dispose);
        if (redis is not null) await ReleaseAsync(redis);
        await ReleaseAsync(postgres);
        if (verifyTransport is not null) Attempt(verifyTransport);

        if (failures is [var single]) ExceptionDispatchInfo.Throw(single);
        if (failures is not null) throw new AggregateException(failures);

        void Attempt(Action action)
        {
            try
            {
                action();
            }
            catch (Exception error)
            {
                (failures ??= []).Add(error);
            }
        }

        async ValueTask ReleaseAsync(IAsyncDisposable resource)
        {
            try
            {
                await resource.DisposeAsync();
            }
            catch (Exception error)
            {
                (failures ??= []).Add(error);
            }
        }
    }
}
