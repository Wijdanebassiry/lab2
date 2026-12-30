package com.msoa.shipping_service.security;

/** Identité de l'appelant, indépendante du format du JWT. */
public record AuthenticatedUser(String id, String role) {

    public boolean isAdmin() {
        return "ADMIN".equals(role);
    }

    /** ADMIN, ou propriétaire. Sans propriétaire connu : ADMIN seulement. */
    public boolean canAccess(String ownerId) {
        return isAdmin() || (ownerId != null && ownerId.equals(id));
    }
}
