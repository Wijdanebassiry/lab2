try { require('dotenv').config(); } catch (_) { }
const express = require('express');
const cors = require('cors');
const helmet = require('helmet');
const sqlite3 = require('sqlite3').verbose();
const jwt = require('jsonwebtoken');
const path = require('path');

// Config
const PORT = Number(process.env.PORT);
const HOST = process.env.HOST;
const ALLOWED_ORIGINS = (process.env.FRONTEND_ORIGIN || 'http://localhost:5173')
  .split(',')
  .map(s => s.trim())
  .filter(Boolean);

const JWT_SECRET = process.env.JWT_SECRET || '';
const JWT_PUBLIC_KEY = process.env.JWT_PUBLIC_KEY ? process.env.JWT_PUBLIC_KEY.replace(/\\n/g, '\n') : '';
const EVENTS_URL = process.env.EVENTS_URL || '';

class HttpError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}
const wrap = fn => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);

// App
const app = express();
app.use(helmet());
app.use(cors({
  origin: ALLOWED_ORIGINS,
  methods: ['GET', 'POST', 'PUT', 'DELETE'],
  allowedHeaders: ['Content-Type', 'Authorization']
}));
app.use(express.json({ limit: '10kb' }));

// Database (SQLite local par defaut, configurable via DB_PATH / MONGODB_URI / DATABASE_URL)
const dbPath = process.env.DB_PATH || path.resolve(__dirname, 'catalog.db');
const db = new sqlite3.Database(dbPath, (err) => {
  if (err) console.error(`[Catalog] Database error: ${err.message}`);
  else {
    console.log('[Catalog] Connected to catalog.db');
    db.exec("PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000;");
  }
});

const all = (sql, params = []) => new Promise((resolve, reject) => {
  db.all(sql, params, (err, rows) => { if (err) reject(err); else resolve(rows); });
});
const get = (sql, params = []) => new Promise((resolve, reject) => {
  db.get(sql, params, (err, row) => { if (err) reject(err); else resolve(row); });
});
const run = (sql, params = []) => new Promise((resolve, reject) => {
  db.run(sql, params, function (err) {
    if (err) reject(err);
    else resolve({ id: this.lastID, changes: this.changes });
  });
});

// Events publisher (catalog.events)
const publishedEvents = [];
async function publishCatalogEvent(type, payload) {
  const event = {
    type,
    topic: 'catalog.events',
    service: 'catalog-service',
    timestamp: new Date().toISOString(),
    payload
  };
  publishedEvents.push(event);
  console.log('[Catalog][Event]', JSON.stringify(event));

  if (EVENTS_URL && typeof fetch === 'function') {
    try {
      await fetch(EVENTS_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(event)
      });
    } catch (err) {
      console.error(`[Catalog][Event] Publish failed: ${err.message}`);
    }
  }
  return event;
}

// JWT & Supplier OAuth authorization middleware
function requireSupplierAuth(req, res, next) {
  const authHeader = req.headers.authorization || '';
  if (!authHeader.startsWith('Bearer ')) {
    return next(new HttpError(401, 'Missing or invalid Authorization header.'));
  }
  const token = authHeader.slice(7).trim();
  const verifyKey = JWT_PUBLIC_KEY || JWT_SECRET;
  if (!verifyKey) {
    return next(new HttpError(500, 'JWT verification key is not configured.'));
  }
  try {
    const decoded = jwt.verify(token, verifyKey);
    const roles = Array.isArray(decoded.roles)
      ? decoded.roles
      : (decoded.role ? [decoded.role] : []);
    const scopes = typeof decoded.scope === 'string'
      ? decoded.scope.split(/\s+/).filter(Boolean)
      : (Array.isArray(decoded.scopes) ? decoded.scopes : []);

    const isAllowed =
      roles.some(r => ['supplier', 'admin'].includes(String(r).toLowerCase())) ||
      scopes.some(s => ['catalog:write', 'supplier'].includes(String(s).toLowerCase()));

    if (!isAllowed) {
      return next(new HttpError(403, 'Insufficient role or scope for catalog write.'));
    }
    req.user = decoded;
    return next();
  } catch (err) {
    return next(new HttpError(401, 'Invalid or expired JWT token.'));
  }
}

// 1. GET ALL PRODUCTS
app.get('/products', wrap(async (req, res) => {
  res.json(await all("SELECT * FROM products"));
}));

// 2. GET PRODUCT BY ID
app.get('/products/:id', wrap(async (req, res) => {
  const id = req.params.id;
  if (!id || id.length > 100) throw new HttpError(400, 'Invalid product id.');
  const product = await get("SELECT * FROM products WHERE id = ?", [id]);
  if (!product) throw new HttpError(404, 'Product not found.');
  res.json(product);
}));

// 3. CREATE PRODUCT (JWT + Supplier/Admin)
app.post('/products', requireSupplierAuth, wrap(async (req, res) => {
  const { name, category, price, image = '', description = '' } = req.body || {};
  if (!name || typeof name !== 'string') throw new HttpError(400, 'Product name is required.');
  if (!category || typeof category !== 'string') throw new HttpError(400, 'Product category is required.');
  if (typeof price !== 'number' || Number.isNaN(price) || price < 0) {
    throw new HttpError(400, 'Product price must be a positive number.');
  }
  const result = await run(
    "INSERT INTO products (name, category, price, image, description) VALUES (?, ?, ?, ?, ?)",
    [name.trim(), category.trim(), price, String(image), String(description)]
  );
  const created = await get("SELECT * FROM products WHERE id = ?", [result.id]);
  await publishCatalogEvent('CatalogItemCreated', created);
  res.status(201).json(created);
}));

// 4. UPDATE PRODUCT (JWT + Supplier/Admin)
app.put('/products/:id', requireSupplierAuth, wrap(async (req, res) => {
  const id = req.params.id;
  if (!id || id.length > 100) throw new HttpError(400, 'Invalid product id.');
  const existing = await get("SELECT * FROM products WHERE id = ?", [id]);
  if (!existing) throw new HttpError(404, 'Product not found.');

  const name = req.body?.name !== undefined ? String(req.body.name).trim() : existing.name;
  const category = req.body?.category !== undefined ? String(req.body.category).trim() : existing.category;
  const price = req.body?.price !== undefined ? req.body.price : existing.price;
  const image = req.body?.image !== undefined ? String(req.body.image) : existing.image;
  const description = req.body?.description !== undefined ? String(req.body.description) : existing.description;

  if (!name) throw new HttpError(400, 'Product name is required.');
  if (typeof price !== 'number' || Number.isNaN(price) || price < 0) {
    throw new HttpError(400, 'Product price must be a positive number.');
  }

  await run(
    "UPDATE products SET name = ?, category = ?, price = ?, image = ?, description = ? WHERE id = ?",
    [name, category, price, image, description, id]
  );
  const updated = await get("SELECT * FROM products WHERE id = ?", [id]);
  await publishCatalogEvent('CatalogItemUpdated', updated);
  res.json(updated);
}));

// 5. DELETE PRODUCT (JWT + Supplier/Admin)
app.delete('/products/:id', requireSupplierAuth, wrap(async (req, res) => {
  const id = req.params.id;
  if (!id || id.length > 100) throw new HttpError(400, 'Invalid product id.');
  const existing = await get("SELECT * FROM products WHERE id = ?", [id]);
  if (!existing) throw new HttpError(404, 'Product not found.');

  await run("DELETE FROM products WHERE id = ?", [id]);
  await publishCatalogEvent('CatalogItemDeleted', { id: existing.id, name: existing.name });
  res.json({ deleted: true, id: existing.id });
}));

// Error handling
app.use((req, res) => res.status(404).json({ message: 'Not found' }));
app.use((err, req, res, next) => {
  if (err instanceof HttpError) return res.status(err.status).json({ message: err.message });
  if (err.type === 'entity.parse.failed') return res.status(400).json({ message: 'Malformed JSON body.' });
  console.error('[Catalog] Unhandled error:', err);
  res.status(500).json({ message: 'Internal server error' });
});

if (require.main === module) {
  app.listen(PORT, HOST, () => console.log(`[Catalog] Independent Service listening on ${HOST}:${PORT}`));
}

module.exports = { app, db, publishedEvents };
