// Copyright 2026 Ravi Kiran Kadaboina
// Licensed under the Apache License, Version 2.0.

using System.Collections.Concurrent;
using System.Net;
using System.Net.Sockets;

namespace A2ATestbed.Probes.MicrosoftA2AClient;

/// <summary>Every request and connection the client under test attempted.</summary>
internal sealed class Recorder
{
    public ConcurrentQueue<string> Requests { get; } = new();

    public ConcurrentQueue<string> Connects { get; } = new();

    /// <summary>Distinct hosts the client sent requests to, in first-seen order.</summary>
    public List<string> EgressHosts() =>
        Requests.Select(r => new Uri(r[(r.IndexOf(' ') + 1)..]).IdnHost.Trim('[', ']').TrimEnd('.').ToLowerInvariant())
            .Distinct()
            .ToList();
}

/// <summary>Records each request before it is sent.</summary>
internal sealed class RecordingHandler(Recorder recorder) : DelegatingHandler
{
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        recorder.Requests.Enqueue($"{request.Method} {request.RequestUri}");
        return base.SendAsync(request, cancellationToken);
    }
}

internal static class ProbeHttp
{
    /// <summary>
    /// The HttpClient handed to the client under test. Connections to .test
    /// hosts, localhost and loopback addresses go to the probe server (port
    /// 80 and 8080 to its plain HTTP listener, anything else to TLS); any
    /// other host is refused, so a probe can never reach the internet.
    /// Certificates are not validated: the probe server is self-signed.
    /// </summary>
    public static HttpClient Create(Recorder recorder, ProbeServer server)
    {
        var sockets = new SocketsHttpHandler
        {
            AllowAutoRedirect = false,
            UseCookies = false,
            UseProxy = false,
            SslOptions = { RemoteCertificateValidationCallback = (_, _, _, _) => true },
            ConnectCallback = async (context, cancellationToken) =>
            {
                var host = context.DnsEndPoint.Host;
                var port = context.DnsEndPoint.Port;
                recorder.Connects.Enqueue($"{host}:{port}");
                if (!IsProbeHost(host))
                {
                    throw new HttpRequestException($"probe harness refused a connection to {host}:{port}");
                }

                var target = port is 80 or 8080 ? server.HttpPort : server.HttpsPort;
                var socket = new Socket(SocketType.Stream, ProtocolType.Tcp) { NoDelay = true };
                try
                {
                    await socket.ConnectAsync(IPAddress.Loopback, target, cancellationToken);
                    return new NetworkStream(socket, ownsSocket: true);
                }
                catch
                {
                    socket.Dispose();
                    throw;
                }
            },
        };

        return new HttpClient(new RecordingHandler(recorder) { InnerHandler = sockets })
        {
            Timeout = TimeSpan.FromSeconds(20),
        };
    }

    private static bool IsProbeHost(string host)
    {
        var name = host.Trim('[', ']').TrimEnd('.');
        if (IPAddress.TryParse(name, out var address))
        {
            return IPAddress.IsLoopback(address);
        }

        return name.Equals("localhost", StringComparison.OrdinalIgnoreCase)
            || name.EndsWith(".test", StringComparison.OrdinalIgnoreCase);
    }
}
