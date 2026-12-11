package io.diagrid.quickstart.springai.enterpriseidentity;

import io.diagrid.ai.identity.OAuthConfig;
import io.diagrid.springai.identity.OAuthFilter;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Set;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;

/**
 * The whole Diagrid identity integration is the one {@code @Bean} below: Spring Boot registers any
 * {@code Filter} bean, so every route is authenticated from here on. Note what is absent everywhere
 * else — no {@code io.diagrid} import in the controller, the tools or the agent configuration, and
 * nothing in this application reads the {@code X-Diagrid-User-Token} header.
 */
@SpringBootApplication
public class EnterpriseIdentityApplication {

  /** Only the offline issuer demands a scope. See "On scopes" in the README. */
  static final Set<String> LOCAL_REQUIRED_SCOPES = Set.of("agent.invoke");

  static final String IDENTITY_MODE_VARIABLE = "DIAGRID_QUICKSTART_IDENTITY";

  static final String OFFLINE_IDENTITY_MODE = "local";

  /**
   * The offline issuer, named rather than referenced: it is compiled only by the tests and by the
   * {@code offline} Maven profile, never into the jar the image ships.
   */
  static final String OFFLINE_ISSUER_CLASS =
      EnterpriseIdentityApplication.class.getPackageName() + ".LocalIdentityIssuer";

  static final String OFFLINE_ISSUER_NOT_BUILT = IDENTITY_MODE_VARIABLE + "=" + OFFLINE_IDENTITY_MODE
      + " needs a build with the offline issuer: "
      + "mvn -f identity-agent/pom.xml -Poffline spring-boot:run. "
      + "The offline issuer is deliberately not compiled into the jar the image ships.";

  static boolean offlineIdentity() {
    return OFFLINE_IDENTITY_MODE.equals(System.getenv(IDENTITY_MODE_VARIABLE));
  }

  public static void main(String[] args) {
    // Refuse before Spring starts, so the reason is one line rather than a bean-creation trace.
    if (offlineIdentity() && offlineIssuerClass() == null) {
      System.err.println(OFFLINE_ISSUER_NOT_BUILT);
      System.exit(1);
    }
    SpringApplication.run(EnterpriseIdentityApplication.class, args);
  }

  @Bean
  OAuthFilter diagridOAuthFilter() {
    return new OAuthFilter(buildOAuthConfig());
  }

  /**
   * The identity policy the filter enforces on every request. Against Diagrid this is one
   * no-argument constructor: issuer, audience and JWKS URI are all discovered.
   * {@code DIAGRID_QUICKSTART_IDENTITY=local} swaps in a throwaway offline issuer instead, and
   * fails closed when that issuer is not in the build.
   */
  static OAuthConfig buildOAuthConfig() {
    if (offlineIdentity()) {
      return startOfflineIssuer();
    }
    return new OAuthConfig();
  }

  private static Class<?> offlineIssuerClass() {
    try {
      return Class.forName(OFFLINE_ISSUER_CLASS);
    } catch (ClassNotFoundException e) {
      return null;
    }
  }

  private static OAuthConfig startOfflineIssuer() {
    Class<?> issuer = offlineIssuerClass();
    if (issuer == null) {
      throw new IllegalStateException(OFFLINE_ISSUER_NOT_BUILT);
    }
    try {
      Method start = issuer.getDeclaredMethod("startLocalIssuer", Set.class);
      return (OAuthConfig) start.invoke(null, LOCAL_REQUIRED_SCOPES);
    } catch (InvocationTargetException e) {
      if (e.getCause() instanceof RuntimeException cause) {
        throw cause;
      }
      throw new IllegalStateException("could not start the offline issuer", e.getCause());
    } catch (ReflectiveOperationException e) {
      throw new IllegalStateException("could not start the offline issuer", e);
    }
  }
}
