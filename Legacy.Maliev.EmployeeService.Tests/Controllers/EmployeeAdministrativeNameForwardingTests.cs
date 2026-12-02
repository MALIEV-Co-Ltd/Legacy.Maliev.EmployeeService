using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Checks administrative name boundaries and forwarding to the employee repository.</summary>
public sealed class EmployeeAdministrativeNameForwardingTests
{
    /// <summary>Checks literal names survive controller validation and application forwarding on update.</summary>
    /// <returns>A task that completes after validating the response and the repository and cache calls.</returns>
    [Fact]
    public async Task Update_LiteralNamesAndUtf16Boundary_ForwardWithoutNormalization()
    {
        var names = new[] { "  กานดา  ", "  Smith  ", string.Concat(Enumerable.Repeat("😀", 128)) };
        foreach (var name in names)
        {
            using var cancellation = new CancellationTokenSource();
            var request = new UpsertEmployeeRequest(null, name, name, null, "person@example.test", null, null);
            var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
            var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
            repository.Setup(value => value.UpdateEmployeeAsync(7, request, cancellation.Token)).ReturnsAsync(true);
            cache.Setup(value => value.RemoveAsync(7, cancellation.Token)).Returns(Task.CompletedTask);
            var controller = new EmployeesController(new EmployeeApplicationService(repository.Object, cache.Object));

            var result = await controller.UpdateEmployeeAsync(7, request, cancellation.Token);

            Assert.IsType<NoContentResult>(result);
            repository.Verify(value => value.UpdateEmployeeAsync(7, request, cancellation.Token), Times.Once);
            cache.Verify(value => value.RemoveAsync(7, cancellation.Token), Times.Once);
            repository.VerifyNoOtherCalls();
            cache.VerifyNoOtherCalls();
        }
    }

    /// <summary>Checks invalid administrative names are rejected before repository or cache access.</summary>
    /// <param name="invalid">A whitespace, NUL, unpaired surrogate, or over-capacity name.</param>
    /// <returns>A task that completes after checking both name fields.</returns>
    [Theory]
    [InlineData("  ")]
    [InlineData("A\0B")]
    public async Task Update_InvalidNames_RefuseBeforePersistence(string invalid)
    {
        await AssertRejected(invalid, "Valid");
        await AssertRejected("Valid", invalid);
    }

    /// <summary>Checks an unpaired surrogate is rejected as an invalid administrative name.</summary>
    /// <returns>A task that completes after checking both name fields.</returns>
    [Fact]
    public async Task Update_UnpairedSurrogate_RefusesBeforePersistence()
    {
        var invalid = "A" + '\ud800' + "B";
        Assert.True(char.IsHighSurrogate(invalid[1]));
        await AssertRejected(invalid, "Valid");
        await AssertRejected("Valid", invalid);
    }

    /// <summary>Checks that supplementary characters count as two UTF-16 code units at the source limit.</summary>
    /// <returns>A task that completes after checking both name fields.</returns>
    [Fact]
    public async Task Update_NameExceedingUtf16Capacity_RefusesBeforePersistence()
    {
        var invalid = string.Concat(Enumerable.Repeat("😀", 129));
        await AssertRejected(invalid, "Valid");
        await AssertRejected("Valid", invalid);
    }

    private static async Task AssertRejected(string firstName, string lastName)
    {
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var controller = new EmployeesController(new EmployeeApplicationService(repository.Object, cache.Object));
        var request = new UpsertEmployeeRequest(null, firstName, lastName, null, "person@example.test", null, null);

        var result = await controller.UpdateEmployeeAsync(7, request, CancellationToken.None);

        Assert.IsType<BadRequestResult>(result);
        repository.VerifyNoOtherCalls();
        cache.VerifyNoOtherCalls();
    }
}
