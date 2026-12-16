# Rapport — Lab 7 : Kubernetes et NGINX

**Service :** Shipping  
**Image :** `hajbentyuiop/shipping-service:1.0`  
**Port :** `8086`  
**Dépôt GitHub :** https://github.com/hajarbelaidi8-tech/shipping-service-lab7  
**Commit envoyé :** `f70532c`

---

## PART I – Analysis

### Question 1: Why does the original server fail, and why does its failure affect the entire application?

The recurring failures of the original server can be explained by resource exhaustion during periods of high demand. The server has limited CPU (4 cores), RAM (8 GB), and storage resources. When many users access the e-commerce application simultaneously, these resources may become insufficient, causing high latency, service crashes, or server unresponsiveness.

The failure of this single machine affects the entire application because all microservices are hosted on the same server. This creates a **Single Point of Failure (SPOF)**. If the server becomes unavailable, all microservices running on it stop responding, interrupting communication between services and making the entire e-commerce platform unavailable.

To solve this problem, the application should be distributed across multiple servers using Kubernetes. Replication, automatic recovery, and load balancing improve availability and fault tolerance by reducing dependence on a single machine.

## Q2g — Ressources CPU et mémoire

Le conteneur Shipping est configuré avec les ressources suivantes dans `k8s/shipping-service/deployment.yaml` :

| Ressource | Request | Limit |
|---|---:|---:|
| CPU | `250m` | `1` CPU |
| Mémoire | `512Mi` | `1Gi` |

Ces valeurs sont cohérentes avec les besoins d'une application Java/Spring Boot.

**Mesures Docker Compose :**

Lors d'une nouvelle exécution de l'environnement Docker Compose, la commande `docker stats --no-stream` a affiché les mesures suivantes pour le conteneur `deploy-shipping-service-1` (ID : `3ca153b6dd8a`) :

| Mesure | Valeur |
|---|---:|
| CPU | `0,19 %` |
| Mémoire utilisée | `234,7 MiB` |
| Limite mémoire affichée par Docker | `7,584 GiB` |
| Mémoire utilisée (%) | `3,02 %` |
| Net I/O | `61,1 kB / 41,3 kB` |
| Block I/O | `156 kB / 32,8 kB` |
| PIDs | `48` |

Ces mesures ont été relevées le **16/12/2026 à 13:26**, avant l'exécution de `docker compose stop`. La capture correspondante est conservée sous le nom `Q2g_Docker_Compose_Stats.png`.

**Remarque :** il s'agit d'une nouvelle mesure effectuée lors de la reprise de l'environnement Compose, et non d'une mesure récupérée de la première exécution du TP.

## Q3e — Type du Service Kubernetes

Le Service `shipping-service` utilise le type **`ClusterIP`**.

Ce type expose le service à l'intérieur du cluster Kubernetes et lui fournit un nom DNS stable. Les autres services du cluster peuvent donc communiquer avec Shipping sans connaître les adresses IP changeantes de ses Pods.

Le Service écoute sur le port `8086` et redirige vers le port `8086` des Pods portant le label `app: shipping-service`.

Le test avec `kubectl port-forward service/shipping-service 8086:8086` a permis d'accéder à l'application. La réponse HTTP `401 Unauthorized` (« Missing or invalid Authorization header ») confirme que l'application répond, mais que la requête nécessite un jeton d'authentification valide.

## Q5a-b — Stratégie NGINX et pondération

NGINX est déployé avec l'image `nginx:1.27`. Sa configuration est fournie par une ConfigMap et définit un groupe `upstream` contenant les trois adresses IP des Pods Shipping.

Les poids configurés sont :

| Pod IP | Poids |
|---|---:|
| `10.1.0.22:8086` | 1 |
| `10.1.0.23:8086` | 2 |
| `10.1.0.24:8086` | 3 |

La stratégie est une répartition pondérée des requêtes. Le poids total est de 6 : le premier Pod reçoit théoriquement 1/6 des requêtes, le deuxième 2/6 et le troisième 3/6.

Sur 60 requêtes, les journaux NGINX ont montré la répartition attendue :

- `10.1.0.22:8086` : environ 10 requêtes ;
- `10.1.0.23:8086` : environ 20 requêtes ;
- `10.1.0.24:8086` : environ 30 requêtes.

Cette distribution correspond aux poids 1, 2 et 3.

## Q7c — Récupération automatique après la suppression d'un Pod

Le Deployment Shipping est configuré avec `replicas: 3`. Lorsqu'un Pod a été supprimé, le contrôleur Deployment/ReplicaSet de Kubernetes a automatiquement créé un Pod de remplacement afin de retrouver le nombre souhaité de trois réplicas.

L'ancien Pod utilisait l'adresse IP `10.1.0.23`. Le nouveau Pod a reçu une nouvelle adresse IP, `10.1.0.27`. Le nom et l'adresse IP d'un Pod peuvent donc changer après son remplacement.

## Q7d — Problème rencontré par NGINX

La configuration NGINX utilisait directement les adresses IP des Pods. Après le remplacement du Pod, NGINX conservait l'ancienne adresse `10.1.0.23`, qui n'était plus valide.

Les journaux NGINX ont montré l'erreur :

`connect() failed (113: No route to host) while connecting to upstream`

NGINX essayait donc toujours de contacter l'ancienne adresse IP. Les requêtes pouvaient échouer lorsqu'elles étaient envoyées vers cette adresse.

## Q7e — Solution proposée

Il est préférable de faire communiquer NGINX avec le Service Kubernetes `shipping-service` en utilisant son nom DNS stable, par exemple :

`http://shipping-service:8086`

Le Service Kubernetes distribue les requêtes vers les Pods disponibles et actualise automatiquement ses endpoints lorsque les Pods sont remplacés. Cela évite de conserver manuellement des adresses IP de Pods dans la configuration NGINX.

**Remarque :** cette solution utilise la répartition du Service Kubernetes ; elle ne garantit pas de conserver les poids individuels 1, 2 et 3. Pour maintenir une pondération explicite par Pod, il faut une solution de découverte dynamique des endpoints compatible avec NGINX ou un contrôleur d'équilibrage adapté.

---

## Remarque sur le stockage des données

La consigne générale mentionne des fichiers SQLite propres à chaque Pod. Cependant, la configuration réelle de ce service Shipping utilise MySQL :

`jdbc:mysql://mysql:3306/shipping_db`

Il ne faut donc pas affirmer que chaque Pod Shipping possède son propre fichier SQLite. Les trois réplicas se connectent au même Service MySQL et à la base `shipping_db`. Le stockage dépend de la configuration et du volume du déploiement MySQL.

## Fichiers Kubernetes livrés

- `k8s/infra/infra.yaml`
- `k8s/shipping-service/deployment.yaml`
- `k8s/shipping-service/service.yaml`
- `k8s/nginx/nginx.conf`
- `k8s/nginx/nginx.yaml`

## État de préparation à la remise

1. **Q2g :** mesures Docker Compose relevées et capture conservée.
2. **Captures d'écran :** les captures des étapes réalisées sont conservées dans `LAB7 CAPTURES.pdf` et les images séparées.
3. **Question commune :** réponse ajoutée dans la partie I.
4. **ReadinessProbe :** configurée et vérifiée dans `k8s/shipping-service/deployment.yaml`. Elle utilise une vérification TCP sur le port `8086`, avec un délai initial de 60 secondes. Le Deployment affiche 3 réplicas disponibles sur 3.
5. **Pull Request :** les modifications ont été poussées directement sur la branche `main`. Si une Pull Request est obligatoire, vérifier avec l'enseignant la procédure attendue.