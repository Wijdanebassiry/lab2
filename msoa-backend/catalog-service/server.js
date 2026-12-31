try { require('dotenv').config(); } catch (_) { }
const express = require('express');
const cors = require('cors');
const helmet = require('helmet');
const sqlite3 = require('sqlite3').verbose();
const path = require('path');
const { requireProductWriter } = require('./auth');

// Config
const PORT = Number(process.env.PORT);
const HOST = process.env.HOST;
const ALLOWED_ORIGINS = process.env.FRONTEND_ORIGIN.split(',').map(s => s.trim()).filter(Boolean);

class HttpError extends Error {
    constructor(status, message) { super(message); this.status = status; }
}
const wrap = fn => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);

// App
const app = express();
app.use(helmet());
app.use(cors({ origin: ALLOWED_ORIGINS, methods: ['GET', 'POST', 'PUT'], allowedHeaders: ['Content-Type', 'Authorization'] }));
app.use(express.json({ limit: '10kb' }));

// Database
const PUBLIC_COLUMNS = 'id, name, category, price, image, description';
// catalog.db is not versioned (*.db is git-ignored): the table is created and seeded on first start.
const SEED_PRODUCTS = [
    [1, 'ThinkPad Laptop', 'Electronics', 8499.0, '', 'Business laptop'],
    [2, 'Wireless Mouse', 'Accessories', 199.0, '', 'Wireless optical mouse'],
    [3, 'Mechanical Keyboard', 'Accessories', 599.0, '', 'Mechanical keyboard'],
    [4, 'USB-C Hub', 'Accessories', 349.0, '', 'Multiport USB-C adapter'],
    [5, '27-inch Monitor', 'Electronics', 2299.0, '', 'Full HD display'],
    [6, 'Laptop Backpack', 'Accessories', 399.0, '', 'Protective laptop backpack']
];

let markReady;
const ready = new Promise((resolve) => { markReady = resolve; });

const dbPath = process.env.DB_PATH || path.resolve(__dirname, 'catalog.db');
const db = new sqlite3.Database(dbPath, async (err) => {
    if (err) {
        console.error(`[Catalog] Database error: ${err.message}`);
    } else {
        console.log('[Catalog] Connected to catalog.db');
        db.exec("PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000;");
        try { await initDatabase(); } catch (e) { console.error(`[Catalog] Init error: ${e.message}`); }
    }
    markReady();
});

const run = (sql, params = []) => new Promise((resolve, reject) => {
    db.run(sql, params, (err) => { if (err) reject(err); else resolve(); });
});

async function initDatabase() {
    await run(`CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        price REAL NOT NULL CHECK(price >= 0),
        image TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        supplier_id TEXT
    )`);
    // Base déjà existante : ajouter la colonne du propriétaire.
    const columns = await new Promise((resolve, reject) => {
        db.all("PRAGMA table_info(products)", (err, r) => { if (err) reject(err); else resolve(r); });
    });
    if (!columns.some(c => c.name === 'supplier_id')) await run("ALTER TABLE products ADD COLUMN supplier_id TEXT");
    const row = await new Promise((resolve, reject) => {
        db.get("SELECT COUNT(*) AS n FROM products", (err, r) => { if (err) reject(err); else resolve(r); });
    });
    if (row.n === 0) {
        for (const p of SEED_PRODUCTS) {
            await run("INSERT INTO products (id, name, category, price, image, description) VALUES (?, ?, ?, ?, ?, ?)", p);
        }
    }
}

const all = async (sql, params = []) => {
    await ready;
    return new Promise((resolve, reject) => {
        db.all(sql, params, (err, rows) => { if (err) reject(err); else resolve(rows); });
    });
};
const get = async (sql, params = []) => {
    await ready;
    return new Promise((resolve, reject) => {
        db.get(sql, params, (err, row) => { if (err) reject(err); else resolve(row); });
    });
};

// ---------------------------------------------------------------------------
// API versions
//   v1  /products, /products/:id        price = NUMBER in MAD. FROZEN: its shape never changes.
//   v2  /v2/products, /v2/products/:id  price = { amount, currency }, optional ?currency=
// Rates = how many MAD one unit of the currency is worth (1 EUR = 10.87 MAD). Override with RATE_EUR / RATE_USD.
// ---------------------------------------------------------------------------
const MAD_PER_UNIT = {
    MAD: 1,
    EUR: Number(process.env.RATE_EUR) || 10.87,
    USD: Number(process.env.RATE_USD) || 10.0,
};

function readCurrency(req) {
    const currency = String(req.query.currency || 'MAD').toUpperCase();
    if (!Object.hasOwn(MAD_PER_UNIT, currency)) {
        throw new HttpError(400, `Unsupported currency. Supported: ${Object.keys(MAD_PER_UNIT).join(', ')}.`);
    }
    return currency;
}

// v1 row -> v2 representation (only the price changes)
function toV2(product, currency) {
    const amount = Math.round((product.price / MAD_PER_UNIT[currency]) * 100) / 100;
    return { ...product, price: { amount, currency } };
}

// Tell v1 consumers where the successor lives (adds a header, changes no body)
app.use('/products', (req, res, next) => {
    res.set('Link', '</v2/products>; rel="successor-version"');
    next();
});

// 1. GET ALL PRODUCTS
app.get('/products', wrap(async (req, res) => {
    res.json(await all(`SELECT ${PUBLIC_COLUMNS} FROM products`));
}));

// 2. GET PRODUCT BY ID
app.get('/products/:id', wrap(async (req, res) => {
    const id = req.params.id;
    if (!id || id.length > 100) throw new HttpError(400, 'Invalid product id.');
    const product = await get(`SELECT ${PUBLIC_COLUMNS} FROM products WHERE id = ?`, [id]);
    if (!product) throw new HttpError(404, 'Product not found.');
    res.json(product);
}));

// 3. V2 - GET ALL PRODUCTS (price = { amount, currency })
app.get('/v2/products', wrap(async (req, res) => {
    const currency = readCurrency(req);
    const rows = await all(`SELECT ${PUBLIC_COLUMNS} FROM products`);
    res.json(rows.map(p => toV2(p, currency)));
}));

// 4. V2 - GET PRODUCT BY ID
app.get('/v2/products/:id', wrap(async (req, res) => {
    const currency = readCurrency(req);
    const id = req.params.id;
    if (!id || id.length > 100) throw new HttpError(400, 'Invalid product id.');
    const product = await get(`SELECT ${PUBLIC_COLUMNS} FROM products WHERE id = ?`, [id]);
    if (!product) throw new HttpError(404, 'Product not found.');
    res.json(toV2(product, currency));
}));

// 5. ÉCRITURE : ADMIN ou fournisseur (OAuth 2.0 client credentials)
const FIELDS = ['name', 'category', 'price', 'image', 'description'];

function readProduct(body, partial) {
    const data = {};
    for (const field of FIELDS) {
        const value = body?.[field];
        if (value === undefined) continue;
        const valid = field === 'price'
            ? Number.isFinite(value) && value >= 0
            : typeof value === 'string' && value.length <= 500;
        if (!valid) throw new HttpError(400, `Invalid ${field}.`);
        data[field] = value;
    }
    if (!partial && (!data.name?.trim() || !data.category?.trim() || data.price === undefined)) {
        throw new HttpError(400, 'name, category and price are required.');
    }
    if (Object.keys(data).length === 0) throw new HttpError(400, 'Nothing to update.');
    return data;
}

app.post('/products', requireProductWriter, wrap(async (req, res) => {
    const data = readProduct(req.body, false);
    await ready;
    const names = [...Object.keys(data), 'supplier_id'];
    const values = [...Object.values(data), req.writer.supplierId];
    const id = await new Promise((resolve, reject) => {
        db.run(`INSERT INTO products (${names.join(', ')}) VALUES (${names.map(() => '?').join(', ')})`,
            values, function (err) { if (err) reject(err); else resolve(this.lastID); });
    });
    res.status(201).json(await get(`SELECT ${PUBLIC_COLUMNS} FROM products WHERE id = ?`, [id]));
}));

app.put('/products/:id', requireProductWriter, wrap(async (req, res) => {
    const data = readProduct(req.body, true);
    const product = await get('SELECT supplier_id FROM products WHERE id = ?', [req.params.id]);
    if (!product) throw new HttpError(404, 'Product not found.');
    if (!req.writer.isAdmin && product.supplier_id !== req.writer.supplierId) {
        throw new HttpError(403, 'You can only update your own products.');
    }
    const sets = Object.keys(data).map(name => `${name} = ?`).join(', ');
    await run(`UPDATE products SET ${sets} WHERE id = ?`, [...Object.values(data), req.params.id]);
    res.json(await get(`SELECT ${PUBLIC_COLUMNS} FROM products WHERE id = ?`, [req.params.id]));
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

module.exports = { app, db };