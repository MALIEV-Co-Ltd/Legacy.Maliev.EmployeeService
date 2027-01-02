using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Checks the legacy address list through the controller and application service.</summary>
public sealed class EmployeeAddressCollectionTests
{
    /// <summary>All three stored rows must survive, including two that differ only by identifier.</summary>
    /// <returns>A task that completes after checking the response and repository call.</returns>
    [Fact]
    public async Task GetAddressesAsync_ThreeStoredAddresses_ReturnsEveryRow()
    {
        using var request = new CancellationTokenSource();
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var shared = new AddressResponse(7, null, "Line A", null, null, null, null, 764, null, null);
        AddressResponse[] expected =
        [
            shared,
            shared with { Id = 9 },
            new(16, "B", "Line B", "ชั้น 2", "Bangkok", null, "10100", 764, null, null)
        ];
        repository.Setup(store => store.GetAddressesAsync(request.Token)).ReturnsAsync(expected.ToArray());
        var controller = new AddressesController(new EmployeeApplicationService(repository.Object, cache.Object));

        var response = await controller.GetAddressesAsync(request.Token);

        var ok = Assert.IsType<OkObjectResult>(response.Result);
        Assert.Equal(200, ok.StatusCode);
        var rows = Assert.IsAssignableFrom<IReadOnlyList<AddressResponse>>(ok.Value);
        Assert.Equal(expected, rows);
        repository.Verify(store => store.GetAddressesAsync(request.Token), Times.Once);
        repository.VerifyNoOtherCalls();
        cache.VerifyNoOtherCalls();
    }
}
