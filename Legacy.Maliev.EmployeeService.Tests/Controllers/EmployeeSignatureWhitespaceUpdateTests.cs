using Legacy.Maliev.EmployeeService.Api.Controllers;
using Legacy.Maliev.EmployeeService.Application.Interfaces;
using Legacy.Maliev.EmployeeService.Application.Models;
using Legacy.Maliev.EmployeeService.Application.Services;
using Microsoft.AspNetCore.Mvc;
using Moq;

namespace Legacy.Maliev.EmployeeService.Tests.Controllers;

/// <summary>Checks the source-compatible literal signature PUT boundary.</summary>
public sealed class EmployeeSignatureWhitespaceUpdateTests
{
    /// <summary>Checks whitespace-only metadata remains literal through controller and service forwarding.</summary>
    /// <param name="bucket">The literal bucket value.</param>
    /// <param name="objectName">The literal object-name value.</param>
    /// <param name="exists">Whether the selected signature exists.</param>
    /// <returns>A task that completes after validating the status and repository call.</returns>
    [Theory]
    [InlineData(" ", "signature.png", true)]
    [InlineData("bucket", "\t", true)]
    [InlineData("\u00a0", "\u2003", true)]
    [InlineData("bucket", " ", false)]
    public async Task Update_NonemptyWhitespace_ForwardsLiteralValues(string bucket, string objectName, bool exists)
    {
        using var cancellation = new CancellationTokenSource();
        var request = new UpsertSignatureImageFileRequest(bucket, objectName, 27);
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        repository.Setup(item => item.UpdateSignatureAsync(17, request, cancellation.Token)).ReturnsAsync(exists);
        var controller = new SignaturesController(new EmployeeApplicationService(repository.Object, cache.Object));

        var result = await controller.UpdateSignatureImageFileAsync(17, request, cancellation.Token);

        if (exists) Assert.IsType<NoContentResult>(result);
        else Assert.IsType<NotFoundResult>(result);
        repository.Verify(item => item.UpdateSignatureAsync(17, request, cancellation.Token), Times.Once);
        repository.VerifyNoOtherCalls();
        cache.VerifyNoOtherCalls();
    }

    /// <summary>Checks empty metadata is rejected before reaching persistence.</summary>
    /// <param name="bucket">The submitted bucket.</param>
    /// <param name="objectName">The submitted object name.</param>
    /// <returns>A task that completes after checking the refusal.</returns>
    [Theory]
    [InlineData("", "signature.png")]
    [InlineData("bucket", "")]
    public async Task Update_EmptyMetadata_RejectsBeforeRepository(string bucket, string objectName)
    {
        var repository = new Mock<IEmployeeRepository>(MockBehavior.Strict);
        var cache = new Mock<IEmployeeCache>(MockBehavior.Strict);
        var controller = new SignaturesController(new EmployeeApplicationService(repository.Object, cache.Object));

        var result = await controller.UpdateSignatureImageFileAsync(17, new(bucket, objectName), CancellationToken.None);

        Assert.IsType<BadRequestResult>(result);
        repository.VerifyNoOtherCalls();
        cache.VerifyNoOtherCalls();
    }
}
