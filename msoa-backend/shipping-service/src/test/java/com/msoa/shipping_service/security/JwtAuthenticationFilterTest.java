package com.msoa.shipping_service.security;

import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class JwtAuthenticationFilterTest {

    private final JwtVerifier verifier = mock(JwtVerifier.class);
    private final JwtAuthenticationFilter filter = new JwtAuthenticationFilter(verifier);

    private MockHttpServletRequest request() {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/shipments");
        request.addHeader("Authorization", "Bearer abc.def.ghi");
        return request;
    }

    @Test
    void passesBareTokenToTheVerifier() throws Exception {
        AuthenticatedUser user = new AuthenticatedUser("user-1", "CUSTOMER");
        when(verifier.verify("abc.def.ghi")).thenReturn(user);
        MockHttpServletRequest request = request();
        MockFilterChain chain = new MockFilterChain();

        filter.doFilter(request, new MockHttpServletResponse(), chain);

        assertSame(user, request.getAttribute(JwtAuthenticationFilter.USER_ATTRIBUTE));
        assertNotNull(chain.getRequest());
    }

    @Test
    void invalidTokenReturns401() throws Exception {
        when(verifier.verify(anyString())).thenThrow(new InvalidTokenException("Token expired"));
        MockHttpServletResponse response = new MockHttpServletResponse();
        MockFilterChain chain = new MockFilterChain();

        filter.doFilter(request(), response, chain);

        assertEquals(401, response.getStatus());
        assertNull(chain.getRequest());
    }
}
