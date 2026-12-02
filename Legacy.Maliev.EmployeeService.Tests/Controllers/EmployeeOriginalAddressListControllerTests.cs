using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Verifies original employee-address collection behavior.</summary>
public sealed class EmployeeOriginalAddressListControllerTests
{
    /// <summary>Checks that the controller and application service return all three repository addresses.</summary>
    /// <returns>A task that completes after verifying the collection response.</returns>
    [Fact]
    public async Task GetAddresses_ThreeRepositoryAddresses_ReturnsAllThree()
    {
        IReadOnlyList<AddressResponse> addresses =
        [
            new(1, "First", "Road 1", null, "Chiang Mai", null, null, 764, null, null),
            new(2, "Second", "Road 2", null, "Bangkok", null, null, 764, null, null),
            new(3, "Third", "Road 3", null, "London", null, null, 826, null, null),
        ];
        using var cancellation = new CancellationTokenSource();
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        repository.Setup(item => item.GetAddressesAsync(cancellation.Token)).ReturnsAsync(addresses);
        var controller = new AddressesController(new EmployeeApplicationService(repository.Object, cache.Object));

        var result = await controller.GetAddressesAsync(cancellation.Token);

        var ok = Assert.IsType<OkObjectResult>(result.Result);
        Assert.Equal(200, ok.StatusCode);
        var returned = Assert.IsAssignableFrom<IReadOnlyList<AddressResponse>>(ok.Value);
        Assert.Equal(3, returned.Count);
        Assert.Equal(addresses, returned);
        repository.Verify(item => item.GetAddressesAsync(cancellation.Token), Times.Once);
        repository.VerifyNoOtherCalls();
        cache.VerifyNoOtherCalls();
    }
}
