# Same shape as every other Java image in this repository: the jar is built by Maven first and the
# image only carries it. 21, not 11, because Spring Boot 4 requires it.
FROM amazoncorretto:21-alpine@sha256:600e99e39da14b6a909027a924136c423e9334cb7347a8a77d5908bdaa3011b7
EXPOSE 8006
ENV APP_PORT=8006
VOLUME /tmp
COPY target/*.jar app.jar
ENTRYPOINT ["java","-jar","/app.jar"]
