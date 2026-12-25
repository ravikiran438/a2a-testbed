// Copyright 2026 Ravi Kiran Kadaboina
// Licensed under the Apache License, Version 2.0.

using System.Collections.Concurrent;
using System.Net;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using A2A;
using A2A.AspNetCore;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using Microsoft.AspNetCore.Server.Kestrel.Core;

namespace A2ATestbed.Probes.MicrosoftA2AClient;

/// <summary>
/// In-process test agents for the probes, built on the A2A .NET SDK.
///
/// One Kestrel host serves an echo agent over every binding:
///   - JSON-RPC  at /jsonrpc   (TLS and plain HTTP listeners)
///   - HTTP+JSON at /rest      (TLS listener)
///   - gRPC      A2AService    (TLS listener, HTTP/2)
///   - a card registry at /cards/{id}/agent-card.json for the resolver path
///
/// Probe cards name hosts under the reserved .test TLD; the probe client's
/// connect callback sends every such connection here (see ProbeHttp), so
/// nothing leaves the machine.
/// </summary>
internal sealed class ProbeServer : IAsyncDisposable
{
    private readonly WebApplication _app;
    private readonly ConcurrentDictionary<string, string> _registry = new(StringComparer.Ordinal);

    private ProbeServer(WebApplication app) => _app = app;

    public int HttpsPort { get; private set; }

    public int HttpPort { get; private set; }

    /// <summary>Publishes a card for the resolver path at /cards/{id}/agent-card.json.</summary>
    public void PublishCard(string id, AgentCard card) =>
        _registry[id] = JsonSerializer.Serialize(card, A2AJsonUtilities.DefaultOptions.GetTypeInfo(typeof(AgentCard)));

    public static async Task<ProbeServer> StartAsync()
    {
        var builder = WebApplication.CreateBuilder(new WebApplicationOptions { Args = [] });
        builder.Logging.ClearProviders();
        var certificate = CreateCertificate();
        builder.WebHost.ConfigureKestrel(kestrel =>
        {
            kestrel.Listen(IPAddress.Loopback, 0, listen =>
            {
                listen.Protocols = HttpProtocols.Http1AndHttp2;
                listen.UseHttps(certificate);
            });
            kestrel.Listen(IPAddress.Loopback, 0, listen => listen.Protocols = HttpProtocols.Http1);
        });

        builder.Services.AddA2AAgent<EchoHandler>(EchoHandler.Card("https://agent.example.test/jsonrpc"));
        builder.Services.AddA2AGrpc();

        var app = builder.Build();
        var server = new ProbeServer(app);
        var handler = app.Services.GetRequiredService<IA2ARequestHandler>();

        app.MapA2A("/jsonrpc");
        app.MapHttpA2A(handler, "/rest");
        app.MapGrpcA2A();
        app.MapGet("/cards/{id}/agent-card.json", (string id) =>
            server._registry.TryGetValue(id, out var json)
                ? Results.Text(json, "application/json")
                : Results.NotFound());

        await app.StartAsync();

        var addresses = app.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()!.Addresses;
        foreach (var address in addresses)
        {
            var uri = new Uri(address);
            if (uri.Scheme == Uri.UriSchemeHttps)
            {
                server.HttpsPort = uri.Port;
            }
            else
            {
                server.HttpPort = uri.Port;
            }
        }

        if (server.HttpsPort == 0 || server.HttpPort == 0)
        {
            throw new InvalidOperationException($"probe server did not bind both listeners: {string.Join(", ", addresses)}");
        }

        return server;
    }

    public async ValueTask DisposeAsync()
    {
        await _app.StopAsync();
        await _app.DisposeAsync();
    }

    /// <summary>Self-signed certificate; the probe client accepts it (test-only).</summary>
    private static X509Certificate2 CreateCertificate()
    {
        using var rsa = RSA.Create(2048);
        var request = new CertificateRequest("CN=a2a-testbed-probe.test", rsa, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
        var names = new SubjectAlternativeNameBuilder();
        names.AddDnsName("localhost");
        names.AddDnsName("*.test");
        names.AddDnsName("*.example.test");
        names.AddIpAddress(IPAddress.Loopback);
        names.AddIpAddress(IPAddress.IPv6Loopback);
        request.CertificateExtensions.Add(names.Build());
        request.CertificateExtensions.Add(new X509EnhancedKeyUsageExtension(new OidCollection { new Oid("1.3.6.1.5.5.7.3.1") }, critical: false));
        using var created = request.CreateSelfSigned(DateTimeOffset.UtcNow.AddDays(-1), DateTimeOffset.UtcNow.AddDays(7));
        return X509CertificateLoader.LoadPkcs12(created.Export(X509ContentType.Pfx), password: null);
    }
}

/// <summary>Replies to every message with "Echo: {text}" as a direct Message.</summary>
internal sealed class EchoHandler : IAgentHandler
{
    public async Task ExecuteAsync(RequestContext context, AgentEventQueue eventQueue, CancellationToken cancellationToken)
    {
        var responder = new MessageResponder(eventQueue, context.ContextId);
        await responder.ReplyAsync($"Echo: {context.UserText}", cancellationToken: cancellationToken);
    }

    public static AgentCard Card(string url) => new()
    {
        Name = "a2a-testbed probe echo agent",
        Description = "Echoes every message; used to probe A2A client behavior.",
        Version = "1.0.0",
        SupportedInterfaces = [new AgentInterface { Url = url, ProtocolBinding = "JSONRPC", ProtocolVersion = "1.0" }],
        DefaultInputModes = ["text/plain"],
        DefaultOutputModes = ["text/plain"],
        Capabilities = new AgentCapabilities { Streaming = false, PushNotifications = false },
        Skills = [new AgentSkill { Id = "echo", Name = "Echo", Description = "Echoes the message.", Tags = ["echo"] }],
    };
}
