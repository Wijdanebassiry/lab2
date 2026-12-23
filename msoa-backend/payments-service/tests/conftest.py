import os

# Les tests ne dependent ni d'un vrai Kafka ni d'une vraie base :
#  - KAFKA_ENABLED=false : le producteur et le consommateur sont desactives ;
#  - DATABASE_URL force une base SQLite de test separee (tests/test_payments.db)
#    pour ne jamais toucher PostgreSQL ni data/payments.db.
os.environ["KAFKA_ENABLED"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///./tests/test_payments.db"
