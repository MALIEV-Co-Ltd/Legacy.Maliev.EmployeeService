using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Legacy.Maliev.EmployeeService.Data;
using Microsoft.Extensions.Caching.Distributed;
using Microsoft.Extensions.Logging.Abstractions;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Application;

/// <summary>Checks cache cleanup across the persistence boundary without a database or cache server.</summary>
public sealed class EmployeeMutationCacheTests
{
    private static readonly UpsertEmployeeRequest Employee = new(null, "Test", "Profile", null, "profile@example.test", null, null);
    private static readonly UpsertAddressRequest Address = new(null, "Road", null, null, null, null, 764);

    /// <summary>A disconnected caller cannot cancel eviction once the repository reports success.</summary>
    /// <param name="operation">The ordinary mutation under test.</param>
    /// <param name="shared">Whether the mutation affects both linked employees.</param>
    /// <returns>A task that completes after the mutation and all evictions.</returns>
    [Theory]
    [InlineData("employee", false)]
    [InlineData("profile", false)]
    [InlineData("delete-employee", false)]
    [InlineData("address", true)]
    [InlineData("delete-address", true)]
    [InlineData("role", true)]
    [InlineData("delete-role", true)]
    public async Task CommittedWrite_EvictsEveryAffectedEmployeeAfterCallerCancellation(string operation, bool shared)
    {
        using var caller = new CancellationTokenSource();
        var token = caller.Token;
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var service = new EmployeeApplicationService(repository.Object, cache.Object);
        cache.Setup(x => x.RemoveAsync(7, CancellationToken.None)).Returns(Task.CompletedTask);
        if (shared) cache.Setup(x => x.RemoveAsync(8, CancellationToken.None)).Returns(Task.CompletedTask);

        Task<bool> Commit()
        {
            caller.Cancel();
            return Task.FromResult(true);
        }

        if (operation is "address" or "delete-address")
            repository.Setup(x => x.GetEmployeeIdsForAddressAsync(13, token)).ReturnsAsync([7, 8]);
        if (operation is "role" or "delete-role")
            repository.Setup(x => x.GetEmployeeIdsForRoleAsync(13, token)).ReturnsAsync([7, 8]);

        Task<bool> result;
        switch (operation)
        {
            case "employee":
                repository.Setup(x => x.UpdateEmployeeAsync(7, Employee, token)).Returns(Commit);
                result = service.UpdateEmployeeAsync(7, Employee, token);
                break;
            case "profile":
                var profile = new UpdateEmployeeSelfProfileRequest("Test", "Profile", null, null);
                repository.Setup(x => x.UpdateSelfProfileAsync(7, profile, token)).Returns(Commit);
                result = service.UpdateSelfProfileAsync(7, profile, token);
                break;
            case "delete-employee":
                repository.Setup(x => x.DeleteEmployeeAsync(7, token)).Returns(Commit);
                result = service.DeleteEmployeeAsync(7, token);
                break;
            case "address":
                repository.Setup(x => x.UpdateAddressAsync(13, Address, token)).Returns(Commit);
                result = service.UpdateAddressAsync(13, Address, token);
                break;
            case "delete-address":
                repository.Setup(x => x.DeleteAddressAsync(13, token)).Returns(Commit);
                result = service.DeleteAddressAsync(13, token);
                break;
            case "role":
                var role = new UpsertRoleRequest("Editor", null);
                repository.Setup(x => x.UpdateRoleAsync(13, role, token)).Returns(Commit);
                result = service.UpdateRoleAsync(13, role, token);
                break;
            case "delete-role":
                repository.Setup(x => x.DeleteRoleAsync(13, token)).Returns(Commit);
                result = service.DeleteRoleAsync(13, token);
                break;
            default:
                throw new ArgumentOutOfRangeException(nameof(operation));
        }

        Assert.True(await result);
        Assert.True(caller.IsCancellationRequested);
        repository.VerifyAll();
        Assert.Equal(shared ? 2 : 1, repository.Invocations.Count);
        cache.Verify(x => x.RemoveAsync(7, CancellationToken.None), Times.Once);
        if (shared) cache.Verify(x => x.RemoveAsync(8, CancellationToken.None), Times.Once);
        cache.VerifyNoOtherCalls();
    }

    /// <summary>An uncommitted ordinary write preserves its outcome and leaves every cache key alone.</summary>
    /// <param name="canceled">Whether persistence is canceled or reports a missing row.</param>
    /// <returns>A task that completes after checking the uncommitted outcome.</returns>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task UncommittedWrite_PreservesOutcomeWithoutEviction(bool canceled)
    {
        using var caller = new CancellationTokenSource();
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var service = new EmployeeApplicationService(repository.Object, cache.Object);
        var write = repository.Setup(x => x.UpdateEmployeeAsync(7, Employee, caller.Token));
        if (canceled)
        {
            caller.Cancel();
            var original = new OperationCanceledException(caller.Token);
            write.ThrowsAsync(original);
            Assert.Same(original, await Assert.ThrowsAsync<OperationCanceledException>(
                () => service.UpdateEmployeeAsync(7, Employee, caller.Token)));
        }
        else
        {
            write.ReturnsAsync(false);
            Assert.False(await service.UpdateEmployeeAsync(7, Employee, caller.Token));
        }

        repository.Verify(x => x.UpdateEmployeeAsync(7, Employee, caller.Token), Times.Once);
        cache.VerifyNoOtherCalls();
    }

    /// <summary>A failed eviction cannot replace the repository exception or skip later linked keys.</summary>
    /// <param name="operation">The conditional mutation under test.</param>
    /// <param name="synchronous">Whether the first cache call throws before returning a task.</param>
    /// <returns>A task that completes after checking exception identity and every removal.</returns>
    [Theory]
    [InlineData("employee", false)]
    [InlineData("employee", true)]
    [InlineData("address", false)]
    [InlineData("address", true)]
    [InlineData("home", false)]
    [InlineData("home", true)]
    [InlineData("canceled-home", true)]
    public async Task CommitFailure_PreservesPrimaryExceptionAndAttemptsEveryEviction(string operation, bool synchronous)
    {
        using var caller = new CancellationTokenSource();
        var token = caller.Token;
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var service = new EmployeeApplicationService(repository.Object, cache.Object);
        var first = cache.Setup(x => x.RemoveAsync(7, CancellationToken.None));
        if (synchronous) first.Throws(new InvalidOperationException("Cache unavailable"));
        else first.Returns(Task.FromCanceled(new CancellationToken(canceled: true)));
        if (operation != "employee") cache.Setup(x => x.RemoveAsync(8, CancellationToken.None)).Returns(Task.CompletedTask);

        Exception original;
        Func<Task> write;
        if (operation == "employee")
        {
            original = new EmployeeEditUncertainException();
            repository.Setup(x => x.UpdateEmployeeIfMatchAsync(7, Employee, "v1", token)).ThrowsAsync(original);
            write = () => service.UpdateEmployeeIfMatchAsync(7, Employee, "v1", token);
        }
        else if (operation == "address")
        {
            original = new EmployeeEditUncertainException();
            repository.Setup(x => x.GetEmployeeIdsForAddressAsync(13, token)).ReturnsAsync([7, 8]);
            repository.Setup(x => x.UpdateAddressIfMatchAsync(13, Address, "v1", token)).ThrowsAsync(original);
            write = () => service.UpdateAddressIfMatchAsync(13, Address, "v1", token);
        }
        else
        {
            var request = new EmployeeHomeAddressEditRequest(13, null, "Road", null, null, null, null, 764);
            if (operation == "canceled-home") caller.Cancel();
            original = caller.IsCancellationRequested
                ? new EmployeeHomeAddressCanceledException([7, 8], token)
                : new EmployeeHomeAddressUncertainException([7, 8]);
            repository.Setup(x => x.UpdateHomeAddressIfMatchAsync(7, request, "v1", "v2", token)).ThrowsAsync(original);
            write = () => service.UpdateHomeAddressIfMatchAsync(7, request, "v1", "v2", token);
        }

        Assert.Same(original, await Record.ExceptionAsync(write));
        repository.VerifyAll();
        Assert.Equal(operation == "address" ? 2 : 1, repository.Invocations.Count);
        cache.Verify(x => x.RemoveAsync(7, CancellationToken.None), Times.Once);
        if (operation != "employee") cache.Verify(x => x.RemoveAsync(8, CancellationToken.None), Times.Once);
        cache.VerifyNoOtherCalls();
    }

    /// <summary>Successful conditional cleanup attempts every key before returning the committed version.</summary>
    /// <returns>A task that completes after the second removal finishes.</returns>
    [Fact]
    public async Task CommittedConditionalWrite_KeepsResultAndAwaitsLinkedEvictionsAfterSynchronousFailure()
    {
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var service = new EmployeeApplicationService(repository.Object, cache.Object);
        var result = new EmployeeEditResult(EmployeeEditOutcome.Updated, "v2");
        repository.Setup(x => x.GetEmployeeIdsForAddressAsync(13, CancellationToken.None)).ReturnsAsync([7, 8]);
        repository.Setup(x => x.UpdateAddressIfMatchAsync(13, Address, "v1", CancellationToken.None)).ReturnsAsync(result);
        cache.Setup(x => x.RemoveAsync(7, CancellationToken.None)).Throws(new OperationCanceledException());
        var pending = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        cache.Setup(x => x.RemoveAsync(8, CancellationToken.None)).Returns(pending.Task);

        var write = service.UpdateAddressIfMatchAsync(13, Address, "v1", CancellationToken.None);
        var completedEarly = write.IsCompleted;
        pending.SetResult();

        Assert.Same(result, await write);
        Assert.False(completedEarly);
        repository.VerifyAll();
        cache.Verify(x => x.RemoveAsync(7, CancellationToken.None), Times.Once);
        cache.Verify(x => x.RemoveAsync(8, CancellationToken.None), Times.Once);
        cache.VerifyNoOtherCalls();
    }

    /// <summary>Cancellation inside the cache provider follows the outage fallback for an active caller.</summary>
    /// <param name="operation">The cache operation under test.</param>
    /// <returns>A task that completes after verifying the fallback and caller token.</returns>
    [Theory]
    [InlineData("read")]
    [InlineData("write")]
    [InlineData("remove")]
    public async Task CacheProviderCancellation_FailsOpenForActiveCaller(string operation)
    {
        using var caller = new CancellationTokenSource();
        var token = caller.Token;
        var provider = new CancellationToken(canceled: true);
        var distributed = new Mock<IDistributedCache>(MockBehavior.Strict);
        var cache = new DistributedEmployeeCache(distributed.Object, NullLogger<DistributedEmployeeCache>.Instance);
        if (operation == "read")
        {
            distributed.Setup(x => x.GetAsync("employee:7", token)).Returns(Task.FromCanceled<byte[]?>(provider));
            Assert.Null(await cache.GetAsync(7, token));
        }
        else if (operation == "write")
        {
            distributed.Setup(x => x.SetAsync("employee:7", It.IsAny<byte[]>(), It.IsAny<DistributedCacheEntryOptions>(), token))
                .Returns(Task.FromCanceled(provider));
            await cache.SetAsync(new EmployeeResponse(7, null, "Test", "Profile", "Test Profile", null,
                "profile@example.test", null, null, null, null, null, null), token);
        }
        else
        {
            distributed.Setup(x => x.RemoveAsync("employee:7", token)).Returns(Task.FromCanceled(provider));
            await cache.RemoveAsync(7, token);
        }

        Assert.False(caller.IsCancellationRequested);
        distributed.VerifyAll();
        Assert.Single(distributed.Invocations);
    }
}
