package com.msoa.shipping_service.security;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.Resource;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.PublicKey;
import java.security.Signature;
import java.security.spec.X509EncodedKeySpec;
import java.time.Instant;
import java.util.Base64;

/** Vérifie localement un JWT RS256 émis par Auth, sans appeler Auth. */
@Component
public class JwtVerifier {

    private static final long CLOCK_SKEW_SECONDS = 30;

    private final PublicKey publicKey;
    private final String issuer;
    private final String audience;
    private final ObjectMapper objectMapper;

    public JwtVerifier(
            @Value("${jwt.public-key-location:classpath:jwt-public.pem}") Resource publicKeyResource,
            @Value("${jwt.issuer:msoa-auth}") String issuer,
            @Value("${jwt.audience:msoa-api}") String audience,
            ObjectMapper objectMapper
    ) throws IOException, GeneralSecurityException {
        this.publicKey = loadPublicKey(publicKeyResource);
        this.issuer = issuer;
        this.audience = audience;
        this.objectMapper = objectMapper;
    }

    public AuthenticatedUser verify(String token) {
        String[] parts = token.split("\\.", -1);
        if (parts.length != 3) {
            throw new InvalidTokenException("Malformed token");
        }

        // L'algorithme est imposé : "none" et HS256 sont refusés
        if (!"RS256".equals(decode(parts[0]).path("alg").asText())) {
            throw new InvalidTokenException("Unsupported algorithm");
        }

        // La signature est vérifiée avant de lire les claims
        verifySignature(parts[0] + "." + parts[1], parts[2]);
        JsonNode claims = decode(parts[1]);

        if (!issuer.equals(claims.path("iss").asText())) {
            throw new InvalidTokenException("Invalid issuer");
        }
        if (!hasAudience(claims.path("aud"))) {
            throw new InvalidTokenException("Invalid audience");
        }
        JsonNode exp = claims.path("exp");
        if (!exp.isNumber()
                || Instant.now().getEpochSecond() >= exp.asLong() + CLOCK_SKEW_SECONDS) {
            throw new InvalidTokenException("Token expired");
        }

        String userId = claims.path("user_id").asText();
        String role = claims.path("role").asText();
        if (userId.isBlank() || !("CUSTOMER".equals(role) || "ADMIN".equals(role))) {
            throw new InvalidTokenException("Missing or invalid user claims");
        }

        return new AuthenticatedUser(userId, role);
    }

    private boolean hasAudience(JsonNode aud) {
        if (aud.isTextual()) {
            return audience.equals(aud.asText());
        }
        for (JsonNode value : aud) {
            if (audience.equals(value.asText())) {
                return true;
            }
        }
        return false;
    }

    private void verifySignature(String signedPart, String signaturePart) {
        try {
            Signature signature = Signature.getInstance("SHA256withRSA");
            signature.initVerify(publicKey);
            signature.update(signedPart.getBytes(StandardCharsets.US_ASCII));
            if (!signature.verify(Base64.getUrlDecoder().decode(signaturePart))) {
                throw new InvalidTokenException("Invalid signature");
            }
        } catch (GeneralSecurityException | IllegalArgumentException error) {
            throw new InvalidTokenException("Invalid signature");
        }
    }

    private JsonNode decode(String part) {
        try {
            return objectMapper.readTree(Base64.getUrlDecoder().decode(part));
        } catch (IOException | IllegalArgumentException error) {
            throw new InvalidTokenException("Malformed token");
        }
    }

    private static PublicKey loadPublicKey(Resource resource)
            throws IOException, GeneralSecurityException {
        try (InputStream input = resource.getInputStream()) {
            String pem = new String(input.readAllBytes(), StandardCharsets.US_ASCII)
                    .replace("-----BEGIN PUBLIC KEY-----", "")
                    .replace("-----END PUBLIC KEY-----", "")
                    .replaceAll("\\s", "");
            return KeyFactory.getInstance("RSA")
                    .generatePublic(new X509EncodedKeySpec(Base64.getDecoder().decode(pem)));
        }
    }
}
