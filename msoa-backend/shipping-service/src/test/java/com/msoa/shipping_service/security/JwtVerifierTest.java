package com.msoa.shipping_service.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ByteArrayResource;

import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.time.Instant;
import java.util.Base64;

import static org.junit.jupiter.api.Assertions.*;

class JwtVerifierTest {

    private static KeyPair keys;
    private static KeyPair otherKeys;
    private static JwtVerifier verifier;

    @BeforeAll
    static void setUp() throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        keys = generator.generateKeyPair();
        otherKeys = generator.generateKeyPair();

        String pem = "-----BEGIN PUBLIC KEY-----\n"
                + Base64.getMimeEncoder().encodeToString(keys.getPublic().getEncoded())
                + "\n-----END PUBLIC KEY-----\n";
        verifier = new JwtVerifier(new ByteArrayResource(pem.getBytes(StandardCharsets.US_ASCII)),
                "msoa-auth", "msoa-api", new ObjectMapper());
    }

    private static String encode(String json) {
        return Base64.getUrlEncoder().withoutPadding()
                .encodeToString(json.getBytes(StandardCharsets.UTF_8));
    }

    private static String token(String iss, String aud, long expiresIn, KeyPair signer)
            throws Exception {
        String content = encode("{\"alg\":\"RS256\",\"typ\":\"JWT\"}") + "."
                + encode("{\"iss\":\"" + iss + "\",\"aud\":\"" + aud + "\",\"sub\":\"user-1\","
                + "\"user_id\":\"user-1\",\"role\":\"CUSTOMER\",\"exp\":"
                + (Instant.now().getEpochSecond() + expiresIn) + "}");
        Signature signature = Signature.getInstance("SHA256withRSA");
        signature.initSign(signer.getPrivate());
        signature.update(content.getBytes(StandardCharsets.US_ASCII));
        return content + "."
                + Base64.getUrlEncoder().withoutPadding().encodeToString(signature.sign());
    }

    private static void assertRejected(String token) {
        assertThrows(InvalidTokenException.class, () -> verifier.verify(token));
    }

    @Test
    void acceptsValidToken() throws Exception {
        AuthenticatedUser user = verifier.verify(token("msoa-auth", "msoa-api", 600, keys));
        assertEquals("user-1", user.id());
        assertEquals("CUSTOMER", user.role());
    }

    @Test
    void rejectsExpiredToken() throws Exception {
        assertRejected(token("msoa-auth", "msoa-api", -600, keys));
    }

    @Test
    void rejectsWrongIssuerOrAudience() throws Exception {
        assertRejected(token("someone-else", "msoa-api", 600, keys));
        assertRejected(token("msoa-auth", "other-api", 600, keys));
    }

    @Test
    void rejectsSignatureFromAnotherKey() throws Exception {
        assertRejected(token("msoa-auth", "msoa-api", 600, otherKeys));
    }

    @Test
    void rejectsUnsignedAndMalformedTokens() {
        assertRejected(encode("{\"alg\":\"none\"}") + "." + encode("{\"role\":\"ADMIN\"}") + ".");
        assertRejected("not-a-jwt");
    }
}
