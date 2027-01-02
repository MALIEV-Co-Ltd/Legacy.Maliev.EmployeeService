namespace Legacy.Maliev.EmployeeService.Tests;

/// <summary>Checks container-build exclusions, delivery manifests, immutable dependencies, and publication guards.</summary>
public sealed class DeliveryContractTests
{
    /// <summary>Checks that Docker context rules exclude repository metadata, build output, test artifacts, and secret files.</summary>
    [Fact]
    public void DockerContext_ExcludesBuildRepositoryAndSecretArtifacts()
    {
        var dockerIgnore = File.ReadAllText(Path.Combine(FindRoot(), ".dockerignore"));

        Assert.Contains(".git", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains(".worktrees", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains(".dependencies", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains("**/bin", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains("**/obj", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains("TestResults", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains("*.pfx", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains("*.key", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains("*.pem", dockerIgnore, StringComparison.Ordinal);
        Assert.Contains(".env", dockerIgnore, StringComparison.Ordinal);
    }

    /// <summary>Checks that delivery manifests remain in the legacy namespace and provision no cluster or database infrastructure.</summary>
    [Fact]
    public void KubernetesResources_AreNamespaceConfinedAndProvisionNoInfrastructure()
    {
        var manifests = Directory.GetFiles(Path.Combine(FindRoot(), "deploy", "base"), "*.yaml");
        var combined = string.Join('\n', manifests.Select(File.ReadAllText));

        Assert.NotEmpty(manifests);
        Assert.DoesNotContain("kind: Cluster", combined, StringComparison.Ordinal);
        Assert.DoesNotContain("kind: NodePool", combined, StringComparison.Ordinal);
        Assert.DoesNotContain("CloudSQL", combined, StringComparison.OrdinalIgnoreCase);
        Assert.All(
            manifests.Where(path => !path.EndsWith("kustomization.yaml", StringComparison.Ordinal)),
            path => Assert.Contains("namespace: maliev-legacy", File.ReadAllText(path), StringComparison.Ordinal));
    }

    /// <summary>Checks the small non-root deployment, read-only filesystem, runtime secret projection, and health probes.</summary>
    [Fact]
    public void Deployment_IsSmallNonRootAndUsesRuntimeSecretProjection()
    {
        var deployment = File.ReadAllText(Path.Combine(FindRoot(), "deploy", "base", "deployment.yaml"));

        Assert.Contains("replicas: 1", deployment, StringComparison.Ordinal);
        Assert.Contains("runAsNonRoot: true", deployment, StringComparison.Ordinal);
        Assert.Contains("readOnlyRootFilesystem: true", deployment, StringComparison.Ordinal);
        Assert.Contains("drop: [\"ALL\"]", deployment, StringComparison.Ordinal);
        Assert.Contains("name: legacy-maliev-employee-runtime", deployment, StringComparison.Ordinal);
        Assert.Contains("path: /employee/readiness", deployment, StringComparison.Ordinal);
        Assert.Contains("path: /employee/liveness", deployment, StringComparison.Ordinal);
        Assert.Contains("cpu: 50m", deployment, StringComparison.Ordinal);
        Assert.DoesNotContain("AuthService__LegacyEmployeeIdentityBaseUrl", deployment, StringComparison.Ordinal);
    }

    /// <summary>Checks the explicit deployment gate, pinned reusable publish workflow, scoped permissions, and absence of manifest application.</summary>
    [Fact]
    public void PublishWorkflow_IsExplicitlyGatedAndNeverAppliesManifests()
    {
        var workflow = File.ReadAllText(Path.Combine(FindRoot(), ".github", "workflows", "publish-image.yml"));

        Assert.Contains("vars.LEGACY_DEPLOY_ENABLED == 'true'", workflow, StringComparison.Ordinal);
        Assert.Contains("Legacy.Maliev.Workflows/.github/workflows/publish-image.yml@503e8846390a597c267d2889b33a9c26863389b3", workflow, StringComparison.Ordinal);
        var normalizedWorkflow = workflow.Replace("\r\n", "\n", StringComparison.Ordinal);
        Assert.Contains("\npermissions:\n  contents: read\n", normalizedWorkflow, StringComparison.Ordinal);
        Assert.Contains("  publish:\n    permissions:\n      contents: read\n      actions: read\n      id-token: write\n", normalizedWorkflow, StringComparison.Ordinal);
        Assert.Contains("legacy-maliev-employee-service", workflow, StringComparison.Ordinal);
        Assert.Contains("legacy-production", workflow, StringComparison.Ordinal);
        Assert.DoesNotContain("kubectl apply", workflow, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>Checks .NET 11 non-root image stages and immutable public dependency pins without copying local dependencies.</summary>
    [Fact]
    public void Dockerfile_IsDotNet11NonRootAndPinsPublicLegacyDependencies()
    {
        var dockerfile = File.ReadAllText(Path.Combine(FindRoot(), "Legacy.Maliev.EmployeeService.Api", "Dockerfile"));

        var stages = dockerfile.Split('\n').Select(line => line.TrimEnd('\r'))
            .Where(line => line.StartsWith("FROM ", StringComparison.Ordinal)).ToArray();
        Assert.Equal(new[]
        {
            "FROM mcr.microsoft.com/dotnet/sdk:11.0.101-alpine3.24@sha256:92a0af16d2c12d44bcbac29e985153764654e7242a42f3627cb5e03aa0a71a73 AS build",
            "FROM mcr.microsoft.com/dotnet/aspnet:11.0.1-alpine3.24@sha256:2ed709f1f77e0d3fd033bbf28d8b183ad636e0fe7aae11eb6a58c78b5d5ea11c AS runtime",
        }, stages);
        Assert.Contains("RUN test \"$(dotnet --version)\" = 11.0.101", dockerfile, StringComparison.Ordinal);
        Assert.Contains("USER $APP_UID", dockerfile, StringComparison.Ordinal);
        Assert.Contains("Legacy.Maliev.ServiceDefaults.git", dockerfile, StringComparison.Ordinal);
        Assert.Contains("git -C /dependencies/Legacy.Maliev.ServiceDefaults checkout e5f3079bd609f2c81dc7befb0ee64f364636a75a", dockerfile, StringComparison.Ordinal);
        Assert.Contains("Legacy.Maliev.CompatibilityContracts.git", dockerfile, StringComparison.Ordinal);
        Assert.Contains("git -C /dependencies/Legacy.Maliev.CompatibilityContracts checkout e06d311efb97d25500aeda7a40c1bc488f6f968d", dockerfile, StringComparison.Ordinal);
        Assert.DoesNotContain("COPY .dependencies/", dockerfile, StringComparison.Ordinal);
        Assert.DoesNotContain("MALIEV-Co-Ltd/Maliev.Aspire", dockerfile, StringComparison.Ordinal);
        Assert.DoesNotContain("MALIEV-Co-Ltd/Maliev.MessagingContracts", dockerfile, StringComparison.Ordinal);
    }

    /// <summary>Checks documented runtime secret names and immutable-image rollback prerequisites without requiring signing secrets.</summary>
    [Fact]
    public void DeploymentContract_ListsExactRuntimeSecretAndRollbackPrerequisites()
    {
        var contract = File.ReadAllText(Path.Combine(FindRoot(), "deploy", "README.md"));

        Assert.Contains("ConnectionStrings__EmployeeDbContext", contract, StringComparison.Ordinal);
        Assert.Contains("ConnectionStrings__redis", contract, StringComparison.Ordinal);
        Assert.Contains("Jwt__PublicKey", contract, StringComparison.Ordinal);
        Assert.Contains("Jwt__Issuer", contract, StringComparison.Ordinal);
        Assert.Contains("Jwt__Audience", contract, StringComparison.Ordinal);
        Assert.Contains("previous immutable image digest", contract, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("source legacy database", contract, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("rollback", contract, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("Jwt__PrivateKey", contract, StringComparison.Ordinal);
        Assert.DoesNotContain("AuthService__LegacyEmployeeIdentityBaseUrl", contract, StringComparison.Ordinal);
    }

    private static string FindRoot()
    {
        var directory = new DirectoryInfo(AppContext.BaseDirectory);
        while (directory is not null && !File.Exists(Path.Combine(directory.FullName, "Legacy.Maliev.EmployeeService.slnx")))
        {
            directory = directory.Parent;
        }

        return directory?.FullName ?? throw new DirectoryNotFoundException("Repository root was not found.");
    }
}
