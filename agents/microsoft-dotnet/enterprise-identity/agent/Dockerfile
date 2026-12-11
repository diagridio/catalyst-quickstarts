FROM --platform=$BUILDPLATFORM mcr.microsoft.com/dotnet/sdk:10.0@sha256:aff8e56307cc2389d1b07d60a2d9512402361d445be6e24630e1edf89ae50bcd AS build-env
WORKDIR /app

# Copy everything
COPY . ./
# Restore as distinct layers
RUN dotnet restore
# Build and publish a release
#
# `-c Release` is required: the throwaway offline issuer is compiled out of Release builds, so a
# container derived from this image cannot run with it.
RUN dotnet publish -c Release -o out

# Build runtime image
FROM mcr.microsoft.com/dotnet/aspnet:10.0-resolute@sha256:f198eefd7be1ca040f297ebad00bd4b61537fb3e827971b0ae83e5be87bf99a6
WORKDIR /app
EXPOSE 8006
ENV ASPNETCORE_URLS=http://+:8006
COPY --from=build-env /app/out .
ENTRYPOINT ["dotnet", "agent.dll"]
