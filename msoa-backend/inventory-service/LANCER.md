# Inventory : commandes (PowerShell, depuis msoa-backend\inventory-service)

## Tests
    python -m venv venv
    .\venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    python -m pytest -q

## Lab 8 : saga (captures)
    docker compose -f ..\infra\docker-compose.yml up -d kafka
    $env:KAFKA_BOOTSTRAP="localhost:9092"
    python -m uvicorn app.main:app --port 8083
Dans un autre terminal :
    '{"eventType":"OrderCreated","data":{"orderId":"test-1","items":[{"productId":"1","quantity":2}]}}' | docker exec -i kafka /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server localhost:9092 --topic orders.events
    '{"eventType":"OrderCancelled","data":{"orderId":"test-1"}}' | docker exec -i kafka /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server localhost:9092 --topic orders.events
    Invoke-RestMethod http://localhost:8083/api/inventory/1
(Sans reservation prealable, le stock du produit 1 augmente de 2.)

## Lab 9 : JWT et OAuth (Q7, Q12)
Terminal 1 :
    python scripts\demo_keys.py
    $env:JWT_PUBLIC_KEY_FILE="demo-keys\public.pem"
    $env:INVENTORY_OAUTH_SIGNING_SECRET="remplacez-par-32-caracteres-au-moins"
    $env:OAUTH_INVENTORY_SECRET="secret-partenaire"
    python -m uvicorn app.main:app --port 8083
Terminal 2 (venv active) :
    $env:OAUTH_INVENTORY_SECRET="secret-partenaire"
    python scripts\verify_security.py

## Lab 9 : mTLS (Q10)
    python scripts\mtls_check.py

## Lab 9 : HPA (Minikube, depuis la racine du projet)
    minikube start
    minikube addons enable metrics-server
    docker build -t wijdanebassiry/inventory-service:3.0 msoa-backend\inventory-service
    minikube image load wijdanebassiry/inventory-service:3.0
    kubectl create configmap auth-public-key --from-file=public.pem=k8s\payments-service\public-auth.pem
    kubectl create secret generic inventory-secrets --from-literal=signing-secret=remplacez-par-32-caracteres-au-moins --from-literal=client-secret=secret-partenaire
    kubectl apply -f k8s\inventory-service\postgres.yaml -f k8s\inventory-service\service.yaml -f k8s\inventory-service\deployment.yaml -f k8s\inventory-service\hpa.yaml -f k8s\inventory-service\load-generator.yaml
Surveiller (captures) :
    kubectl get hpa inventory-service --watch
    kubectl top pods -l app=inventory-service
    kubectl get pods -l app=inventory-service
Passer en flash sale, puis revenir :
    kubectl set env deployment/inventory-load THREADS=20 PAUSE=0
    kubectl set env deployment/inventory-load THREADS=1 PAUSE=0.1
Si le configmap auth-public-key existe deja, ignorez sa creation.
