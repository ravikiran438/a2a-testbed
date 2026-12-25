// Copyright 2026 Ravi Kiran Kadaboina
// Licensed under the Apache License, Version 2.0.

using System.Text.Json;
using System.Text.Json.Serialization;

namespace A2ATestbed.Probes.MicrosoftA2AClient;

/// <summary>One probe: a card, how the client is created, and the expected outcome.</summary>
internal sealed record ProbeCase
{
    public required string Id { get; init; }

    public required string Group { get; init; }

    public required string Title { get; init; }

    /// <summary><c>AsAIAgent</c> (card in hand) or <c>GetAIAgentAsync</c> (card fetched by A2ACardResolver).</summary>
    public string Api { get; init; } = "AsAIAgent";

    /// <summary>Host the resolver fetches the card from (GetAIAgentAsync only).</summary>
    public string RegistryHost { get; init; } = "registry.example.test";

    public required List<CaseInterface> Interfaces { get; init; }

    /// <summary>Passed as-is: JSON null means "allow any host", [] means "allow none".</summary>
    public List<string>? AllowedHosts { get; init; }

    public bool InsecureHttp { get; init; }

    /// <summary>A2AClientOptions.PreferredBindings; null leaves the default.</summary>
    public List<string>? PreferredBindings { get; init; }

    /// <summary>Whether A2A.Grpc is registered when this case runs. Registration is process-wide and cannot be undone, so unregistered cases run first.</summary>
    public bool GrpcRegistered { get; init; } = true;

    /// <summary>Send one message after the agent is created.</summary>
    public bool Send { get; init; } = true;

    public required Expectation Expect { get; init; }

    /// <summary>What the brief this suite was written from expected, when the source says otherwise.</summary>
    public string? BriefExpectation { get; init; }

    /// <summary>Where the expected behavior comes from (file and symbol).</summary>
    public string? Source { get; init; }

    public string? Note { get; init; }
}

internal sealed record CaseInterface(string Binding, string Url);

internal sealed record Expectation
{
    /// <summary><c>created</c> (agent created; message round-trips when Send) or <c>throws</c>.</summary>
    public required string Outcome { get; init; }

    /// <summary>Short exception type name, for <c>throws</c>.</summary>
    public string? Exception { get; init; }

    /// <summary>Substring the exception message must contain.</summary>
    public string? MessageContains { get; init; }

    /// <summary>Binding the client selected: JSONRPC, HTTP+JSON or GRPC.</summary>
    public string? Binding { get; init; }

    /// <summary>Hosts the client may send requests to; [] means none. Null skips the check.</summary>
    public List<string>? EgressHosts { get; init; }

    /// <summary>The card passed in must be unchanged afterwards.</summary>
    public bool? CardUnchanged { get; init; }
}

internal sealed record CaseFile(string Description, List<ProbeCase> Cases);

internal sealed record Observed
{
    public required string Outcome { get; init; }

    public string? Stage { get; init; }

    public string? ExceptionType { get; init; }

    public string? ExceptionMessage { get; init; }

    public string? Binding { get; init; }

    public string? Reply { get; init; }

    public required List<string> EgressHosts { get; init; }

    public required List<string> Requests { get; init; }

    public required List<string> Connects { get; init; }

    public bool? CardUnchanged { get; init; }
}

internal sealed record CaseResult(ProbeCase Case, Observed Actual, bool Match, List<string> Mismatches);

internal static class Json
{
    public static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        WriteIndented = true,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        ReadCommentHandling = JsonCommentHandling.Skip,
        AllowTrailingCommas = true,
    };
}
