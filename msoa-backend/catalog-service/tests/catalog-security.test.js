const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const jwt = require('jsonwebtoken');
const request = require('supertest');

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cat-'));
const { publicKey, privateKey } = crypto.generateKeyPairSync('rsa', {
    modulusLength: 2048,
    publicKeyEncoding: { type: 'spki', format: 'pem' },
    privateKeyEncoding: { type: 'pkcs8', format: 'pem' },
});
fs.writeFileSync(path.join(dir, 'pub.pem'), publicKey);
process.env.JWT_PUBLIC_KEY_FILE = path.join(dir, 'pub.pem');
process.env.DB_PATH = path.join(dir, 'catalog.db');
process.env.FRONTEND_ORIGIN = 'http://localhost:5173';
const { app, db } = require('../server');

const token = (claims, expiresIn = 900) => 'Bearer ' + jwt.sign(claims, privateKey,
    { algorithm: 'RS256', issuer: 'msoa-auth', audience: 'msoa-api', expiresIn });
const supplier = id => token({ sub: id, scope: 'products:write', supplier_id: id });
const admin = token({ sub: 'admin-1', role: 'ADMIN' });
const customer = token({ sub: 'user-1', role: 'CUSTOMER' });
const product = { name: 'Webcam', category: 'Accessories', price: 250 };
const post = auth => { const r = request(app).post('/products'); return (auth ? r.set('Authorization', auth) : r).send(product); };
const put = (id, auth) => request(app).put(`/products/${id}`).set('Authorization', auth).send({ price: 1 });

test.after(() => db.close());

test('écriture : 401, 403 et autorisations', async () => {
    assert.equal((await post()).status, 401);
    assert.equal((await post('Bearer abc')).status, 401);
    assert.equal((await post(token({ sub: 'x', role: 'ADMIN' }, -10))).status, 401);
    assert.equal((await post(customer)).status, 403);

    const created = await post(supplier('supplier-1'));
    assert.equal(created.status, 201);
    assert.equal(created.body.supplier_id, undefined);
    const id = created.body.id;

    assert.equal((await put(id, supplier('supplier-1'))).status, 200);
    assert.equal((await put(id, supplier('supplier-2'))).status, 403);
    assert.equal((await put(1, supplier('supplier-1'))).status, 403);
    assert.equal((await put(1, admin)).status, 200);
    assert.equal((await request(app).get('/products')).status, 200);
});
