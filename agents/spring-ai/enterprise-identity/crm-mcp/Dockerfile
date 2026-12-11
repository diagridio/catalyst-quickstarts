# Same shape as every other Java image in this repository: the jar is built by Maven first and the
# image only carries it.
FROM amazoncorretto:25-alpine@sha256:1124f698f69d2185828dbd1a1ebeb9aee21884ac64bed7af3deeafd20b21a9dc
EXPOSE 8007
ENV APP_PORT=8007
VOLUME /tmp
COPY target/*.jar app.jar
ENTRYPOINT ["java","-jar","/app.jar"]
