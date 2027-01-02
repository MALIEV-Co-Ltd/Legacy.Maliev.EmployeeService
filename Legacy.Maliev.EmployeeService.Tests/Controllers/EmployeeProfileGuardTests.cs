using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Checks the original employee profile guards before service access.</summary>
public sealed class EmployeeProfileGuardTests
{
    /// <summary>Creating a profile without an item returns the original validation message.</summary>
    /// <returns>A task that completes after verifying the error and absence of service calls.</returns>
    [Fact]
    public async Task Create_NullItem_ReturnsOriginalItemError()
    {
        var service = new Mock<IEmployeeService>(MockBehavior.Strict);
        var controller = new EmployeesController(service.Object);

        var result = await controller.CreateEmployeeAsync(null!, CancellationToken.None);

        var badRequest = Assert.IsType<BadRequestObjectResult>(result);
        Assert.Equal(400, badRequest.StatusCode);
        Assert.Equal("Employee data is required", Assert.IsType<string>(badRequest.Value));
        service.VerifyNoOtherCalls();
    }

    /// <summary>A missing profile must be rejected before attempting to look up an employee.</summary>
    /// <returns>A task that completes after verifying the original empty bad request.</returns>
    [Fact]
    public async Task Update_NullItem_ReturnsOriginalBadRequest()
    {
        var service = new Mock<IEmployeeService>(MockBehavior.Strict);
        var controller = new EmployeesController(service.Object);

        var result = await controller.UpdateEmployeeAsync(int.MaxValue, null!, CancellationToken.None);

        Assert.Equal(400, Assert.IsType<BadRequestResult>(result).StatusCode);
        service.VerifyNoOtherCalls();
    }
}
