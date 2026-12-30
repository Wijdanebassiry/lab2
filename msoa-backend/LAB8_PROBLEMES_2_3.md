# Lab 8 : problèmes 2 et 3

## Q9. Passer une commande

**a. Services :** Orders, Inventory, Payments, Shipping. Auth (token) et Catalog (prix) ne font que des lectures.

**b, d. Transactions locales et compensations**

| Étape | Service | Transaction locale | Compensation |
|---|---|---|---|
| T1 | Inventory | réserver le stock | C1 : remettre le stock |
| T2 | Orders | créer la commande (`PENDING_PAYMENT`) | C2 : `CANCELLED` |
| T3 | Payments | débiter (`SUCCESS`) | C3 : rembourser (`REFUNDED`) |
| T4 | Orders | passer la commande à `PAID` | C2 : `CANCELLED` |
| T5 | Shipping | créer la livraison (`PREPARING`) | C5 : `CANCELLED` |

**c. En cas d'échec :** les transactions déjà validées ne peuvent pas être annulées par un rollback, car chaque service a sa propre base. Exemple : paiement refusé après T1 et T2. Sans compensation, le stock reste bloqué et la commande reste en attente.

## Q10. Chorégraphie (et non orchestration)

Chaque service réagit aux événements des autres, sans coordinateur central.

- Le flux est court et presque linéaire (quatre services).
- Kafka est déjà en place, et aucun service supplémentaire ne devient un point de défaillance.
- Faible couplage : Orders n'a pas besoin de connaître les API de compensation des autres.

Limites : le flux complet est plus difficile à suivre (on le trace avec `orderId`), les consommateurs doivent être idempotents, et la cohérence est seulement éventuelle. L'orchestration serait préférable si le processus gagnait beaucoup d'étapes ou de branches.

## Q11. Flux des compensations

```
Payments --PaymentFailed--> Orders : commande CANCELLED
Orders --OrderCancelled--> Inventory : remet le stock
                       --> Payments  : rembourse si un paiement SUCCESS existe
                       --> Shipping  : annule la livraison PREPARING
```

La réservation initiale reste un appel gRPC synchrone (réponse immédiate au client). La chorégraphie porte sur la suite et sur les compensations.

## Q12. Tableau de bord

**a.** Lire directement la base d'un autre service casse son indépendance : un changement de schéma casse le tableau de bord, les bases sont de types différents (pas de jointure possible), et la charge de lecture pèse sur le service.

**b.** CQRS sépare l'écriture de la lecture. Chaque service écrit dans sa base et publie un événement ; un consommateur maintient une base de lecture (read model) que le tableau de bord interroge seul. Contrepartie : un léger retard (cohérence éventuelle).

**c.** Commandes (créées, annulées, actives), paiements (réussis, refusés, remboursés), chiffre d'affaires, livraisons par statut, stock par produit et produits en stock faible.

## Q13. Opérations d'Inventory qui publient

`reserve` (REST et gRPC), `release` (REST, gRPC et saga), plus un instantané au démarrage après le seed. Inventory n'a pas d'opération de suppression. Événement : `StockChanged` sur `inventory.events`.

Limite connue : si le service s'arrête alors que Kafka est indisponible, les événements en attente sont perdus (un outbox transactionnel le corrigerait).
