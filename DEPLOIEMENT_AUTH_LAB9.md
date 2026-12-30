# Deploiement Auth Lab 9 apres validation Wijdane

Ne pas appliquer avant approbation/fusion PR #42.

## Ressources a creer dans le cluster de demo, sans secret dans Git
- Secret `auth-jwt-private` : cle privee RSA Auth, fichier `jwt-private.pem`.
- ConfigMap `jwt-public-key` : fichier `jwt-public.pem` correspondant.
- Secret `auth-db-secret` : cle `DB_PASSWORD`.
- Secret `auth-oauth-secrets` : cles `inventory-client-secret`, `accounting-client-secret`, `payments-client-secret`.
Verifier l'empreinte publique apres creation:
`d2f4d0caddcd6bfa04221b2366f6508c3520783dacadf64b682716da45af0eeb`

## Migration ancien deploiement
Le cluster k3d-msoa-lab7 contient encore `auth-deployment` 1/1.
Apres validation: appliquer PostgreSQL, ConfigMap, Deployment `auth-service`, Service et HPA,
verifier public-key/login/users/OAuth, basculer le trafic, puis supprimer l'ancien
`auth-deployment` seulement apres test bout en bout reussi.

## Tests
Les tests Auth generent une paire RSA temporaire; ils ne dependent plus des cles locales.
Resultat local: 17 tests passes.
