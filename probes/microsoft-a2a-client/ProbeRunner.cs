// Copyright 2026 Ravi Kiran Kadaboina
// Licensed under the Apache License, Version 2.0.

using System.Reflection;
using System.Text.Json;
using A2A;
using Microsoft.Agents.AI.A2A;

namespace A2ATestbed.Probes.MicrosoftA2AClient;

internal sealed class ProbeRunner(ProbeServer server)
{
    public async Task<CaseResult> RunAsync(ProbeCase probe)
    {
        var recorder = new Recorder();
        using var http = ProbeHttp.Create(recorder, server);
        var card = BuildCard(probe);
        var before = Serialize(card);
        var text = $"probe {probe.Id}";

        string stage = "create";
        string? binding = null;
        string? reply = null;
        Exception? failure = null;
        try
        {
            var agentOptions = new A2AAgentOptions { AllowAgentCardHostsInsecureHttp = probe.InsecureHttp };
            var clientOptions = probe.PreferredBindings is null
                ? null
                : new A2AClientOptions { PreferredBindings = [.. probe.PreferredBindings] };

            A2AAgent agent;
            if (probe.Api == "GetAIAgentAsync")
            {
                server.PublishCard(probe.Id, card);
                var resolver = new A2ACardResolver(
                    new Uri($"https://{probe.RegistryHost}/cards/{probe.Id}/"), http, "agent-card.json");
                agent = await resolver.GetAIAgentAsync(probe.AllowedHosts, agentOptions, http, clientOptions);
            }
            else
            {
                agent = card.AsAIAgent(probe.AllowedHosts, agentOptions, http, clientOptions);
            }

            binding = BindingOf(agent.GetService(typeof(IA2AClient)));
            if (probe.Send)
            {
                stage = "send";
                var response = await agent.RunAsync(text);
                reply = response.Text;
            }
        }
        catch (Exception error)
        {
            failure = Unwrap(error);
        }

        var actual = new Observed
        {
            Outcome = failure is null ? "created" : "throws",
            Stage = failure is null ? null : stage,
            ExceptionType = failure?.GetType().Name,
            ExceptionMessage = failure?.Message,
            Binding = binding,
            Reply = reply,
            EgressHosts = recorder.EgressHosts(),
            Requests = [.. recorder.Requests],
            Connects = [.. recorder.Connects],
            CardUnchanged = before == Serialize(card),
        };

        var mismatches = Compare(probe, actual, expectedReply: $"Echo: {text}");
        return new CaseResult(probe, actual, mismatches.Count == 0, mismatches);
    }

    private static List<string> Compare(ProbeCase probe, Observed actual, string expectedReply)
    {
        var expect = probe.Expect;
        var problems = new List<string>();
        if (expect.Outcome != actual.Outcome)
        {
            problems.Add($"outcome: expected {expect.Outcome}, got {actual.Outcome}" +
                (actual.ExceptionType is null ? "" : $" ({actual.Stage}: {actual.ExceptionType}: {actual.ExceptionMessage})"));
        }

        if (expect.Outcome == "throws" && actual.Outcome == "throws")
        {
            if (expect.Exception is not null && expect.Exception != actual.ExceptionType)
            {
                problems.Add($"exception: expected {expect.Exception}, got {actual.ExceptionType}");
            }

            if (expect.MessageContains is not null &&
                actual.ExceptionMessage?.Contains(expect.MessageContains, StringComparison.OrdinalIgnoreCase) != true)
            {
                problems.Add($"exception message does not contain '{expect.MessageContains}'");
            }
        }

        if (expect.Outcome == "created" && actual.Outcome == "created" && probe.Send && actual.Reply != expectedReply)
        {
            problems.Add($"reply: expected '{expectedReply}', got '{actual.Reply}'");
        }

        if (expect.Binding is not null && !string.Equals(expect.Binding, actual.Binding, StringComparison.OrdinalIgnoreCase))
        {
            problems.Add($"binding: expected {expect.Binding}, got {actual.Binding ?? "none"}");
        }

        if (expect.EgressHosts is not null)
        {
            var wanted = expect.EgressHosts.Select(h => h.ToLowerInvariant()).ToHashSet();
            if (!wanted.SetEquals(actual.EgressHosts))
            {
                problems.Add($"egress: expected [{string.Join(", ", wanted)}], got [{string.Join(", ", actual.EgressHosts)}]");
            }
        }

        if (expect.CardUnchanged is bool unchanged && unchanged != actual.CardUnchanged)
        {
            problems.Add($"card unchanged: expected {unchanged}, got {actual.CardUnchanged}");
        }

        return problems;
    }

    private static AgentCard BuildCard(ProbeCase probe)
    {
        var card = EchoHandler.Card("https://unused.example.test");
        card.Name = $"probe {probe.Id}";
        card.SupportedInterfaces = probe.Interfaces
            .Select(i => new AgentInterface { Url = i.Url, ProtocolBinding = i.Binding, ProtocolVersion = "1.0" })
            .ToList();
        return card;
    }

    private static string Serialize(AgentCard card) =>
        JsonSerializer.Serialize(card, A2AJsonUtilities.DefaultOptions.GetTypeInfo(typeof(AgentCard)));

    private static string? BindingOf(object? client) => client?.GetType().Name switch
    {
        null => null,
        "A2AClient" => "JSONRPC",
        "A2AHttpJsonClient" => "HTTP+JSON",
        "A2AGrpcClient" => "GRPC",
        var other => other,
    };

    private static Exception Unwrap(Exception error)
    {
        while (true)
        {
            switch (error)
            {
                case AggregateException { InnerExceptions.Count: 1 } aggregate:
                    error = aggregate.InnerExceptions[0];
                    continue;
                case TargetInvocationException { InnerException: { } inner }:
                    error = inner;
                    continue;
                default:
                    return error;
            }
        }
    }

    /// <summary>
    /// Package versions as NuGet resolved them, read from the app's deps.json
    /// (assembly versions drop prerelease labels such as -rc1).
    /// </summary>
    public static Dictionary<string, string> Versions()
    {
        var versions = new Dictionary<string, string>
        {
            ["Microsoft.Agents.AI.A2A"] = VersionOf(typeof(A2AAgentOptions)),
            ["A2A"] = VersionOf(typeof(A2AClientFactory)),
            ["A2A.Grpc"] = VersionOf(typeof(A2A.Grpc.A2AGrpcClientRegistration)),
        };
        var deps = Path.Combine(AppContext.BaseDirectory, $"{Assembly.GetEntryAssembly()?.GetName().Name}.deps.json");
        if (File.Exists(deps))
        {
            using var document = JsonDocument.Parse(File.ReadAllText(deps));
            if (document.RootElement.TryGetProperty("libraries", out var libraries))
            {
                foreach (var library in libraries.EnumerateObject())
                {
                    var slash = library.Name.IndexOf('/');
                    if (slash > 0 && versions.ContainsKey(library.Name[..slash]))
                    {
                        versions[library.Name[..slash]] = library.Name[(slash + 1)..];
                    }
                }
            }
        }

        versions["runtime"] = System.Runtime.InteropServices.RuntimeInformation.FrameworkDescription;
        return versions;
    }

    private static string VersionOf(Type type) =>
        type.Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion.Split('+')[0]
        ?? type.Assembly.GetName().Version?.ToString()
        ?? "unknown";
}
