using System.Diagnostics.Metrics;
using System.Globalization;
using System.Net;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using OpenTelemetry.Metrics;

namespace Legacy.Maliev.EmployeeService.Tests.Diagnostics;

/// <summary>Keeps application startup and synthetic measurements separate from other HTTP tests.</summary>
[CollectionDefinition(nameof(EmployeeMetricsCollection), DisableParallelization = true)]
public sealed class EmployeeMetricsCollection { }

/// <summary>Exercises the Employee Prometheus endpoint with isolated, synthetic measurements.</summary>
[Collection(nameof(EmployeeMetricsCollection))]
public sealed class EmployeeMetricsHttpTests
{
    /// <summary>A successful scrape carries every measurement with its numeric value.</summary>
    [Fact]
    public async Task Employee_metrics_returns_numeric_counter_gauge_and_histogram_samples()
    {
        var prefix = $"employee_{Guid.NewGuid():N}";
        using var meter = new Meter(prefix);
        await using var factory = new WebApplicationFactory<Program>();
        await using var host = factory.WithWebHostBuilder(builder =>
        {
            builder.UseEnvironment("Testing");
            builder.UseSetting("ConnectionStrings:EmployeeDbContext", new Npgsql.NpgsqlConnectionStringBuilder
            {
                Host = "employee.invalid",
                Database = "metrics",
            }.ConnectionString);
            builder.UseSetting("Cache:RedisEnabled", "false");
            builder.UseSetting("CORS:AllowedOrigins:0", "https://employee.invalid");
            builder.UseSetting("OTEL_EXPORTER_OTLP_ENDPOINT", "");
            builder.UseSetting("Observability:TracingEnabled", "false");
            builder.UseSetting("Observability:RuntimeMetricsEnabled", "false");
            builder.ConfigureTestServices(services =>
                services.ConfigureOpenTelemetryMeterProvider(metrics => metrics.AddMeter(meter.Name)));
        });
        using var client = host.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(15));

        meter.CreateCounter<long>($"{prefix}_operations").Add(7);
        meter.CreateGauge<double>($"{prefix}_ratio").Record(2.75);
        meter.CreateHistogram<double>($"{prefix}_duration").Record(0.375);

        client.DefaultRequestHeaders.Accept.ParseAdd("text/plain; version=0.0.4");
        using var response = await client.GetAsync("/employee/metrics", deadline.Token);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var text = await response.Content.ReadAsStringAsync(deadline.Token);
        var lines = text.Split('\n', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        Assert.NotEmpty(lines);
        AssertSample($"{prefix}_operations_total", 7);
        AssertSample($"{prefix}_ratio", 2.75);
        AssertSample($"{prefix}_duration_count", 1);
        AssertSample($"{prefix}_duration_sum", 0.375);

        void AssertSample(string name, double expected)
        {
            var line = Assert.Single(lines, row => row.StartsWith(name + " ", StringComparison.Ordinal)
                || row.StartsWith(name + "{", StringComparison.Ordinal));
            // The optional scope labels precede the sample, and a timestamp may follow it.
            var start = line[name.Length] == '{' ? line.IndexOf('}') + 1 : name.Length;
            var value = line[start..].TrimStart().Split(' ', 2)[0];
            Assert.Equal(expected, double.Parse(value, CultureInfo.InvariantCulture));
        }
    }
}
