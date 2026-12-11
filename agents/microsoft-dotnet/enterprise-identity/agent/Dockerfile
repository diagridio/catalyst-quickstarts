FROM --platform=$BUILDPLATFORM mcr.microsoft.com/dotnet/sdk:11.0@sha256:6a14ece77c00a311b43289dd63ba7ae5aec70242374648fb9c32e629a1434f7d AS build-env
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
FROM mcr.microsoft.com/dotnet/aspnet:11.0-resolute@sha256:ec42ae2b180bd5ac1bb71d9aa746edacde13428a75ebc4d859917742a63edc30
WORKDIR /app
EXPOSE 8006
ENV ASPNETCORE_URLS=http://+:8006
COPY --from=build-env /app/out .
ENTRYPOINT ["dotnet", "agent.dll"]
