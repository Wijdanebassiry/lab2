// Vérification locale des JWT RS256 émis par Auth (Lab 9, Q4-Q6 et Q11-Q12).
const fs = require('fs');
const jwt = require('jsonwebtoken');

let cachedKey;
function publicKey() {
    if (cachedKey) return cachedKey;
    const file = process.env.JWT_PUBLIC_KEY_FILE;
    if (!file) return null;
    try { cachedKey = fs.readFileSync(file, 'utf8'); } catch (_) { return null; }
    return cachedKey;
}

// ADMIN : tous les produits. Fournisseur (scope products:write) : seulement les siens.
function requireProductWriter(req, res, next) {
    const [scheme, token] = (req.headers.authorization || '').split(' ');
    if (scheme !== 'Bearer' || !token) return res.status(401).json({ message: 'Authentication required.' });
    const key = publicKey();
    if (!key) return res.status(503).json({ message: 'JWT public key is not configured.' });

    let claims;
    try {
        claims = jwt.verify(token, key, {
            algorithms: ['RS256'],
            issuer: process.env.AUTH_ISSUER || 'msoa-auth',
            audience: process.env.AUTH_AUDIENCE || 'msoa-api',
        });
    } catch (_) {
        return res.status(401).json({ message: 'Invalid or expired token.' });
    }
    if (!claims.exp || !claims.sub) return res.status(401).json({ message: 'Invalid or expired token.' });

    const isAdmin = claims.role === 'ADMIN';
    const scopes = String(claims.scope || '').split(' ');
    const isSupplier = scopes.includes('products:write') && Boolean(claims.supplier_id);
    if (!isAdmin && !isSupplier) return res.status(403).json({ message: 'Insufficient permissions.' });

    req.writer = { isAdmin, supplierId: isSupplier ? String(claims.supplier_id) : null };
    next();
}

module.exports = { requireProductWriter };
