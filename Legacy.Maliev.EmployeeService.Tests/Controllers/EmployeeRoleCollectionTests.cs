using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Checks the employee profile role list through the controller and application service.</summary>
public sealed class EmployeeRoleCollectionTests
{
    /// <summary>All three roles must survive even when two of their display names are identical.</summary>
    /// <returns>A task that completes after checking the response and repository call.</returns>
    [Fact]
    public async Task GetRolesAsync_ThreeStoredRoles_ReturnsEveryRow()
    {
        using var request = new CancellationTokenSource();
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        RoleResponse[] expected =
        [
            new(3, "Planner", "Assembly", null, null),
            new(7, "Planner", "Finishing", null, null),
            new(12, "ตรวจสอบ", null, null, null)
        ];
        repository.Setup(store => store.GetRolesAsync(request.Token)).ReturnsAsync(expected.ToArray());
        var controller = new RolesController(new EmployeeApplicationService(repository.Object, cache.Object));

        var response = await controller.GetRolesAsync(request.Token);

        var ok = Assert.IsType<OkObjectResult>(response.Result);
        Assert.Equal(200, ok.StatusCode);
        var rows = Assert.IsAssignableFrom<IReadOnlyList<RoleResponse>>(ok.Value);
        Assert.Equal(expected, rows);
        repository.Verify(store => store.GetRolesAsync(request.Token), Times.Once);
        repository.VerifyNoOtherCalls();
        cache.VerifyNoOtherCalls();
    }
}
