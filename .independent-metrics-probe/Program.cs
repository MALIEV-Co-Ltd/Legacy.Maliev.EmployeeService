using System.Diagnostics.Metrics;
using System.Globalization;
using Microsoft.AspNetCore.TestHost;
var builder = WebApplication.CreateBuilder(new WebApplicationOptions { EnvironmentName = Environments.Development, ApplicationName = System.Reflection.Assembly.GetExecutingAssembly().GetName().Name });
builder.Configuration.Sources.Clear();
builder.Configuration.AddInMemoryCollection();
builder.Configuration["OTEL_EXPORTER_OTLP_ENDPOINT"] = null;
builder.Configuration["Observability:TracingEnabled"] = "false";
builder.Configuration["Observability:RuntimeMetricsEnabled"] = "false";
builder.WebHost.UseTestServer();
using var meter = new Meter("independent_employee_probe", "1.0.0");
builder.AddServiceDefaults();
builder.AddServiceMeters(meter.Name);
await using var app = builder.Build();
app.MapDefaultEndpoints("employee");
await app.StartAsync();
meter.CreateCounter<long>("independent_employee_operations").Add(7);
meter.CreateGauge<double>("independent_employee_fraction").Record(2.75);
meter.CreateHistogram<double>("independent_employee_duration").Record(0.375);
using var client = app.GetTestClient();
client.DefaultRequestHeaders.Accept.ParseAdd("text/plain; version=0.0.4");
using var response = await client.GetAsync("/employee/metrics");
var body = await response.Content.ReadAsStringAsync();
var lines = body.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
var expected = new Dictionary<string,double>{["independent_employee_operations_total"]=7,["independent_employee_fraction"]=2.75,["independent_employee_duration_count"]=1,["independent_employee_duration_sum"]=0.375};
var failures=0;
foreach(var (name, value) in expected) {
 var rows=lines.Where(row=>row.StartsWith(name+" ",StringComparison.Ordinal)||row.StartsWith(name+"{",StringComparison.Ordinal)).ToArray();
 double? actual=null;
 if(rows.Length==1) {var line=rows[0];var start=line[name.Length]=='{'?line.IndexOf('}',name.Length)+1:name.Length; if(double.TryParse(line[start..].TrimStart().Split(' ',2)[0],CultureInfo.InvariantCulture,out var parsed)) actual=parsed;}
 var pass=actual==value; if(!pass) failures++;
 Console.WriteLine($"{name}: expected={value}; actual={actual?.ToString(CultureInfo.InvariantCulture)??"missing"}; pass={pass}");
}
Console.WriteLine($"HTTP={(int)response.StatusCode}; metric_samples={4-failures}/4; body_bytes={System.Text.Encoding.UTF8.GetByteCount(body)}; runtime={System.Runtime.InteropServices.RuntimeInformation.FrameworkDescription}");
return failures==0 && response.IsSuccessStatusCode ? 0 : 1;
