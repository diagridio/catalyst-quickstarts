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
FROM mcr.microsoft.com/dotnet/aspnet:10.0@sha256:e4f02c02f087efd118ac2d279306df7ef2c686945dd9e42e53a5666564830cd7
WORKDIR /app
EXPOSE 8006
ENV ASPNETCORE_URLS=http://+:8006
COPY --from=build-env /app/out .
ENTRYPOINT ["dotnet", "agent.dll"]
