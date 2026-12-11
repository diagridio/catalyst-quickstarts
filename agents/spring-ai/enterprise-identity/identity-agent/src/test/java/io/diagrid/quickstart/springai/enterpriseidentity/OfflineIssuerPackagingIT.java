package io.diagrid.quickstart.springai.enterpriseidentity;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.jar.JarFile;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Checks the jar the Dockerfile ships, after {@code package}: the offline issuer is not in it, and
 * asking that jar for local identity mode stops it at startup instead of starting an issuer.
 *
 * <p>Run by failsafe in {@code mvn verify}, against the real artifact and in a separate JVM, because
 * the unit tests always have the issuer on their classpath and so cannot see either property. The
 * {@code offline} profile skips it: that build puts the issuer in the jar on purpose.
 */
class OfflineIssuerPackagingIT {

  private static final String ISSUER_ENTRY =
      "BOOT-INF/classes/io/diagrid/quickstart/springai/enterpriseidentity/LocalIdentityIssuer";

  private static final long STARTUP_TIMEOUT_SECONDS = 60;

  private static Path jar;

  @BeforeAll
  static void findJar() {
    String location = System.getProperty("agent.jar");
    assertThat(location).as("failsafe passes the packaged jar as -Dagent.jar").isNotBlank();
    jar = Paths.get(location);
    assertThat(jar).as("the packaged jar").isRegularFile();
  }

  @Test
  void packagedJarHasNoOfflineIssuer() throws IOException {
    try (JarFile file = new JarFile(jar.toFile())) {
      List<String> issuerEntries = file.stream()
          .map(entry -> entry.getName())
          .filter(name -> name.startsWith(ISSUER_ENTRY))
          .toList();
      assertThat(issuerEntries).as("issuer classes in %s", jar.getFileName()).isEmpty();
    }
  }

  @Test
  void localModeOnPackagedJarExitsWithOfflineMessage() throws Exception {
    Path java = Paths.get(System.getProperty("java.home"), "bin", "java");
    Path output = Files.createTempFile("identity-agent-local-mode", ".log");
    try {
      ProcessBuilder builder = new ProcessBuilder(java.toString(), "-jar", jar.toString())
          .redirectErrorStream(true)
          .redirectOutput(output.toFile());
      builder.environment().put(
          EnterpriseIdentityApplication.IDENTITY_MODE_VARIABLE,
          EnterpriseIdentityApplication.OFFLINE_IDENTITY_MODE);

      Process process = builder.start();
      boolean exited = process.waitFor(STARTUP_TIMEOUT_SECONDS, TimeUnit.SECONDS);
      if (!exited) {
        process.destroyForcibly();
      }
      String log = Files.readString(output, StandardCharsets.UTF_8);

      assertThat(exited).as("the jar should stop at startup, but kept running:%n%s", log).isTrue();
      assertThat(process.exitValue()).as("exit code; output:%n%s", log).isEqualTo(1);
      assertThat(log.strip()).isEqualTo(EnterpriseIdentityApplication.OFFLINE_ISSUER_NOT_BUILT);
    } finally {
      Files.deleteIfExists(output);
    }
  }
}
