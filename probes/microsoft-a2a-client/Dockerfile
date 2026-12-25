# Probe suite for the Microsoft.Agents.AI.A2A client. Docker or Podman.
#
#   docker build -t a2a-testbed/microsoft-a2a-probe probes/microsoft-a2a-client
#   docker run --rm -v "$PWD/out:/out" a2a-testbed/microsoft-a2a-probe
#
# Podman on macOS shares only the home folder with its VM, so mount one
# there: podman run --rm -v ~/a2a-probe-out:/out a2a-testbed/microsoft-a2a-probe
#
# Pin or float the packages under test with build arguments; "*-*" takes
# the newest release, previews included:
#   --build-arg MAF_VERSION="*-*" --build-arg A2A_VERSION="*-*"

FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
ARG MAF_VERSION=1.29.0-rc1
ARG A2A_VERSION=1.0.0-preview4
WORKDIR /src
COPY MicrosoftA2AProbe.csproj ./
RUN dotnet restore -p:MafVersion="$MAF_VERSION" -p:A2AVersion="$A2A_VERSION"
COPY . ./
RUN dotnet publish -c Release -o /app --no-restore \
    -p:MafVersion="$MAF_VERSION" -p:A2AVersion="$A2A_VERSION"

FROM mcr.microsoft.com/dotnet/aspnet:10.0
WORKDIR /app
COPY --from=build /app ./
ENTRYPOINT ["dotnet", "MicrosoftA2AProbe.dll", "--out", "/out"]
