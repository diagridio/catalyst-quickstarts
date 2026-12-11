FROM amazoncorretto:11-alpine@sha256:ca6b9a32b478542cd3a46fee34ce04ff7b12137f2e665bba2af59a780c83f737
EXPOSE 5001
ENV PORT=5001
VOLUME /tmp
COPY target/*.jar app.jar
ENTRYPOINT ["java","-jar","/app.jar"]