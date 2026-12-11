# Same shape as every other Java image in this repository: the jar is built by Maven first and the
# image only carries it. 21, not 11, because Spring Boot 4 requires it.
FROM amazoncorretto:27-alpine@sha256:2a1963f0f2748128ca5ca81cc9ea69f26f1af4be481997afb04e8fb32f19aa4f
EXPOSE 8006
ENV APP_PORT=8006
VOLUME /tmp
COPY target/*.jar app.jar
ENTRYPOINT ["java","-jar","/app.jar"]
