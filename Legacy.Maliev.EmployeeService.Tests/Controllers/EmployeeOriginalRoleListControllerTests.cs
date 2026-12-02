using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Verifies original employee profile-role list controller behavior.</summary>
public sealed class EmployeeOriginalRoleListControllerTests
{
    /// <summary>Checks that three returned profile roles appear in the successful list response.</summary>
    /// <returns>A task that completes after verifying the controller response.</returns>
    [Fact]
    public async Task GetRoles_ThreeProfileRoles_ReturnsAllThree()
    {
        IReadOnlyList<RoleResponse> roles =
        [
            new(1, "First", null, null, null),
            new(2, "Second", null, null, null),
            new(3, "Third", null, null, null),
        ];
        using var cancellation = new CancellationTokenSource();
        var service = new Mock<IEmployeeService>(MockBehavior.Strict);
        service.Setup(item => item.GetRolesAsync(cancellation.Token)).ReturnsAsync(roles);
        var controller = new RolesController(service.Object);

        var result = await controller.GetRolesAsync(cancellation.Token);

        var ok = Assert.IsType<OkObjectResult>(result.Result);
        Assert.Equal(200, ok.StatusCode);
        var returned = Assert.IsAssignableFrom<IReadOnlyList<RoleResponse>>(ok.Value);
        Assert.Equal(3, returned.Count);
        Assert.Equal(roles, returned);
        service.Verify(item => item.GetRolesAsync(cancellation.Token), Times.Once);
        service.VerifyNoOtherCalls();
    }
}
