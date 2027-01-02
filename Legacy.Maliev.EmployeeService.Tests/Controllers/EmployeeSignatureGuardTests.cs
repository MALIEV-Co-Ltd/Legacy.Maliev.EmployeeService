using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Checks the original signature metadata guards before service access.</summary>
public sealed class EmployeeSignatureGuardTests
{
    /// <summary>Empty create arguments identify the missing field in the bad request.</summary>
    /// <param name="bucket">Synthetic bucket name supplied to the controller.</param>
    /// <param name="objectName">Synthetic object name supplied to the controller.</param>
    /// <param name="message">The original field-specific validation message.</param>
    /// <returns>A task that completes after verifying the bad request and absence of service calls.</returns>
    [Theory]
    [InlineData("", "sample.png", "bucket is required")]
    [InlineData("sample", "", "objectName is required")]
    public async Task Create_EmptyMetadata_ReturnsOriginalFieldError(string bucket, string objectName, string message)
    {
        var service = new Mock<IEmployeeService>(MockBehavior.Strict);
        var controller = new SignaturesController(service.Object);

        var result = await controller.CreateSignatureImageFileEntryAsync(17, bucket, objectName, CancellationToken.None);

        var badRequest = Assert.IsType<BadRequestObjectResult>(result);
        Assert.Equal(400, badRequest.StatusCode);
        Assert.Equal(message, Assert.IsType<string>(badRequest.Value));
        service.VerifyNoOtherCalls();
    }

    /// <summary>A null update must be rejected before the signature is read or changed.</summary>
    /// <returns>A task that completes after verifying the original validation response.</returns>
    [Fact]
    public async Task Update_NullItem_ReturnsOriginalItemError()
    {
        var service = new Mock<IEmployeeService>(MockBehavior.Strict);
        var controller = new SignaturesController(service.Object);

        var result = await controller.UpdateSignatureImageFileAsync(17, null!, CancellationToken.None);

        var badRequest = Assert.IsType<BadRequestObjectResult>(result);
        Assert.Equal(400, badRequest.StatusCode);
        Assert.Equal("item is required.", Assert.IsType<string>(badRequest.Value));
        service.VerifyNoOtherCalls();
    }
}
