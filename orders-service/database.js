
const Database = require("better-sqlite3");
const path = require("path");

// Chemin vers la base de données Orders
const dbPath = path.join(
  __dirname,
  "..",
  "msoa_sqlite_databases",
  "orders",
  "orders.db"
);

// Connexion à SQLite
const db = new Database(dbPath);

// Activer les clés étrangères
db.pragma("foreign_keys = ON");

console.log("Orders database connected successfully!");

module.exports = db;
