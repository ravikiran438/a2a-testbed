// Copyright 2026 Ravi Kiran Kadaboina
// Licensed under the Apache License, Version 2.0.

// Probe suite for the Microsoft.Agents.AI.A2A client (release candidate):
// allowedHosts, HTTPS-only addresses, and binding selection including gRPC.
// It runs the real package against in-process A2A .NET SDK agents and
// compares every case with the outcome recorded in cases.json.
//
//   dotnet run -- [--cases cases.json] [--out out]
//
// Writes out/results.json and out/results.md. Exit code: 0 when every case
// matches, 1 when any case differs, 2 when the harness itself failed.

using System.Text;
using System.Text.Json;
using A2ATestbed.Probes.MicrosoftA2AClient;

var casesPath = Arg("--cases") ?? Path.Combine(AppContext.BaseDirectory, "cases.json");
var outDir = Arg("--out") ?? "out";

try
{
    var file = JsonSerializer.Deserialize<CaseFile>(File.ReadAllText(casesPath), Json.Options)
        ?? throw new InvalidOperationException($"{casesPath} is empty");
    var duplicate = file.Cases.GroupBy(c => c.Id).FirstOrDefault(g => g.Count() > 1);
    if (duplicate is not null)
    {
        throw new InvalidOperationException($"duplicate case id {duplicate.Key}");
    }

    await using var server = await ProbeServer.StartAsync();
    var runner = new ProbeRunner(server);
    var results = new List<CaseResult>();

    // gRPC client registration is process-wide and permanent: run the
    // "not registered" cases first, then register, then the rest.
    foreach (var probe in file.Cases.Where(c => !c.GrpcRegistered))
    {
        results.Add(await runner.RunAsync(probe));
    }

    A2A.Grpc.A2AGrpcClientRegistration.Register();
    foreach (var probe in file.Cases.Where(c => c.GrpcRegistered))
    {
        results.Add(await runner.RunAsync(probe));
    }

    var order = file.Cases.Select((c, i) => (c.Id, i)).ToDictionary(x => x.Id, x => x.i);
    results.Sort((a, b) => order[a.Case.Id].CompareTo(order[b.Case.Id]));

    var versions = ProbeRunner.Versions();
    Directory.CreateDirectory(outDir);
    File.WriteAllText(Path.Combine(outDir, "results.json"), JsonSerializer.Serialize(new
    {
        generatedAt = DateTimeOffset.UtcNow,
        versions,
        passed = results.Count(r => r.Match),
        failed = results.Count(r => !r.Match),
        results = results.Select(r => new { id = r.Case.Id, match = r.Match, mismatches = r.Mismatches, @case = r.Case, actual = r.Actual }),
    }, Json.Options));
    var markdown = Report.Markdown(results, versions);
    File.WriteAllText(Path.Combine(outDir, "results.md"), markdown);
    Console.WriteLine(markdown);

    return results.All(r => r.Match) ? 0 : 1;
}
catch (Exception error)
{
    Console.Error.WriteLine($"probe harness failed: {error}");
    return 2;
}

string? Arg(string name)
{
    var index = Array.IndexOf(args, name);
    return index >= 0 && index + 1 < args.Length ? args[index + 1] : null;
}

internal static class Report
{
    public static string Markdown(List<CaseResult> results, Dictionary<string, string> versions)
    {
        var md = new StringBuilder();
        md.AppendLine("# Microsoft.Agents.AI.A2A client probes");
        md.AppendLine();
        md.AppendLine(string.Join(" · ", versions.Select(v => $"{v.Key} `{v.Value}`")));
        md.AppendLine();
        md.AppendLine($"**{results.Count(r => r.Match)} of {results.Count} cases match their expected outcome.**");
        md.AppendLine();
        md.AppendLine("| ID | Case | Expected | Actual | Exception | Egress | Match |");
        md.AppendLine("|---|---|---|---|---|---|---|");
        foreach (var r in results)
        {
            var e = r.Case.Expect;
            var expected = e.Outcome == "throws"
                ? $"throws {e.Exception}"
                : "created" + (e.Binding is null ? "" : $" ({e.Binding})");
            var actual = r.Actual.Outcome == "throws"
                ? $"throws ({r.Actual.Stage})"
                : "created" + (r.Actual.Binding is null ? "" : $" ({r.Actual.Binding})");
            var exception = r.Actual.ExceptionType is null ? "" : $"`{r.Actual.ExceptionType}`";
            var egress = r.Actual.EgressHosts.Count == 0 ? "none" : string.Join(", ", r.Actual.EgressHosts);
            md.AppendLine($"| {r.Case.Id} | {Cell(r.Case.Title)} | {expected} | {actual} | {exception} | {egress} | {(r.Match ? "✓" : "✗")} |");
        }

        var differing = results.Where(r => !r.Match).ToList();
        if (differing.Count > 0)
        {
            md.AppendLine();
            md.AppendLine("## Differences");
            foreach (var r in differing)
            {
                md.AppendLine();
                md.AppendLine($"**{r.Case.Id}** {Cell(r.Case.Title)}");
                foreach (var problem in r.Mismatches)
                {
                    md.AppendLine($"- {Cell(problem)}");
                }
            }
        }

        var exceptions = results.Where(r => r.Actual.ExceptionMessage is not null).ToList();
        if (exceptions.Count > 0)
        {
            md.AppendLine();
            md.AppendLine("## Exception messages");
            md.AppendLine();
            foreach (var r in exceptions)
            {
                md.AppendLine($"- **{r.Case.Id}** `{r.Actual.ExceptionType}`: {Cell(r.Actual.ExceptionMessage!)}");
            }
        }

        return md.ToString();
    }

    private static string Cell(string text) => text.Replace("|", "\\|").Replace("\n", " ");
}
