# Lab 9 : service Inventory

## Problème 1 : autoscaling

**Q1a. HPA.** La charge varie fortement et à heure fixe (20 h à 22 h) et le service est sans état (la base est séparée) : on ajoute des Pods. VPA modifie les ressources d'un Pod, souvent avec un redémarrage, ce qui est risqué pendant la vente flash. HPA et VPA sur la même métrique CPU se contrediraient.

**Q1b.** Utilisation = consommation / request : normal 40/200 = **20 %** ; flash 180/200 = **90 %**.

**Q1c.** `désiré = ceil(répliques × utilisation / cible)`
- Normal : ceil(3 × 20 / 70) = ceil(0,86) = **1**
- Flash : ceil(3 × 90 / 70) = ceil(3,86) = **4**

Remarque : avec 1 seul Pod il n'y a plus de redondance ; `minReplicas: 2` serait préférable en production. La baisse du nombre de Pods prend environ 5 minutes (fenêtre de stabilisation).

**Q2 et Q3.** Manifestes dans `k8s/inventory-service/`. Résultats observés (à remplir avec vos captures) :

| Scénario | CPU observé par Pod | Répliques observées | Théorie |
|---|---|---|---|
| Normal | 7 % (environ 14m) | 1 | 1 |
| Flash sale | environ 106m (53 %) | 3 (pic à 91 % pendant la montée) | 4 |

La théorie suppose 180m par Pod avec 3 répliques, soit 540m au total. Notre test a généré environ 317m au total : ceil(317 / (200 × 0,70)) = 3 répliques. Le HPA a donc appliqué la formule correctement ; l'écart vient de la charge simulée.

## Problème 2 : JWT

**Q4a.** Public : lecture d'un produit, `check`, `health`. Protégé : liste complète (`ADMIN` ou `inventory:read`), `reserve` et `release` (`ADMIN` ou `inventory:reserve`), `PUT /api/inventory/{id}` (`ADMIN` ou `inventory:write`). Orders réserve par gRPC, protégé par mTLS.

**Q4b.** Claims `sub`, `role`, `token_type` (`access`), `iss` (`msoa-auth`), `aud` (`msoa-api`), `iat`, `exp`. Durée proposée : 15 minutes. Vérifications : signature RS256 avec la clé publique, algorithme imposé, `iss`, `aud`, `exp`, puis le rôle.

**Q4c.** Validation et autorisation dans chaque microservice. La Gateway se contente de transmettre `Authorization` : un appel qui la contourne est donc aussi refusé.

**Q5, Q6** : côté Auth, frontend et Gateway (autres membres). Auth doit émettre du RS256 avec ces claims.

**Q7.** (`scripts/verify_security.py`)

| Cas | Résultat | Explication |
|---|---|---|
| a. sans JWT | 401 | identité inconnue |
| b. invalide ou expiré | 401 | signature ou date refusée |
| c. CUSTOMER | 403 | identité valide, droit insuffisant |
| d. ADMIN | 200 | autorisé |

## Problème 3 : mTLS

**Q8a.** Orders vers Inventory (gRPC, port 50051) : ces appels modifient le stock. À protéger aussi : Inventory vers PostgreSQL et Kafka.

**Q8b.** Une CA interne (`msoa-ca`), un certificat serveur pour Inventory (avec SAN) et un certificat client pour Orders. Chaque côté fait confiance à la CA. Inventory vérifie en plus le CN `orders-service`.

**Q9.** `app/grpc_server.py` et `orders-service/inventoryGrpc.js`, activés par variables d'environnement. Le REST reste en HTTP (il faudrait un proxy TLS ou un service mesh).

**Q10.** (`scripts/mtls_check.py`)

| Cas | Résultat | Explication |
|---|---|---|
| certificat Orders | OK | signé par la CA, CN autorisé |
| aucun certificat | UNAVAILABLE | handshake refusé |
| CA non fiable | UNAVAILABLE | handshake refusé |
| certificat Shipping | PERMISSION_DENIED | authentifié mais non autorisé |

## Problème 4 : OAuth 2.0

**Q11.**

| Scénario | Client | Propriétaire | Ressources | Scopes et limites |
|---|---|---|---|---|
| Comptabilité | logiciel du comptable | l'entreprise | paiements, transactions | `payments:read`, lecture seule |
| Stock | système d'inventaire tiers | l'entreprise | quantités en stock | `inventory:read`, `inventory:write` ; pas de réservation ni de suppression |
| Fournisseurs | portail du fournisseur | l'entreprise (catalogue), le fournisseur pour ses fiches | ses produits | `products:write`, limité à son `supplierId` |

**Q12.** Flux **client credentials** : communication de machine à machine, sans utilisateur à rediriger. Jeton de 15 minutes, secrets fournis par variables d'environnement. En production : HTTPS obligatoire et serveur d'autorisation central.
