using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Application;

/// <summary>Checks failed shared entity mutations leave employee cache entries intact.</summary>
public sealed class EmployeeSharedMutationFalseTests
{
    /// <summary>Checks an unsuccessful mutation returns false without invalidating linked employees.</summary>
    /// <param name="operation">The shared entity mutation.</param>
    [Theory]
    [InlineData("update-address")]
    [InlineData("delete-address")]
    [InlineData("update-role")]
    [InlineData("delete-role")]
    public async Task UnsuccessfulMutationReturnsFalseAndPreservesLinkedEmployeeCache(string operation)
    {
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var token = CancellationToken.None;
        var address = new UpsertAddressRequest(null, "Road", null, null, null, null, 764);
        var role = new UpsertRoleRequest("Role", "Description");
        if (operation.Contains("address", StringComparison.Ordinal))
            repository.Setup(x => x.GetEmployeeIdsForAddressAsync(13, token)).ReturnsAsync([7, 8]);
        else
            repository.Setup(x => x.GetEmployeeIdsForRoleAsync(13, token)).ReturnsAsync([7, 8]);
        switch (operation)
        {
            case "update-address": repository.Setup(x => x.UpdateAddressAsync(13, address, token)).ReturnsAsync(false); break;
            case "delete-address": repository.Setup(x => x.DeleteAddressAsync(13, token)).ReturnsAsync(false); break;
            case "update-role": repository.Setup(x => x.UpdateRoleAsync(13, role, token)).ReturnsAsync(false); break;
            case "delete-role": repository.Setup(x => x.DeleteRoleAsync(13, token)).ReturnsAsync(false); break;
        }
        var service = new EmployeeApplicationService(repository.Object, cache.Object);
        var result = operation switch
        {
            "update-address" => await service.UpdateAddressAsync(13, address, token),
            "delete-address" => await service.DeleteAddressAsync(13, token),
            "update-role" => await service.UpdateRoleAsync(13, role, token),
            "delete-role" => await service.DeleteRoleAsync(13, token),
            _ => throw new InvalidOperationException(),
        };
        Assert.False(result);
        repository.VerifyAll();
        cache.VerifyNoOtherCalls();
    }
}
